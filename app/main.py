import base64
import binascii
import io
import secrets
import subprocess
import tempfile
from pathlib import Path
import time
import random
import json
from datetime import date

import httpx
import pytesseract
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from . import memory, profile, providers, recording, updates, video, recipes, runpod_client, generator
from .config import BASE_DIR, env

MAX_UPLOAD = 10 * 1024 * 1024
video_limit = 100 * 1024 * 1024
PUBLIC_PATHS = ("/manifest.webmanifest", "/icons/", "/health")
MEDIA_DIR = BASE_DIR / "media"
MEDIA_DIR.mkdir(exist_ok=True)
ME_DIR = BASE_DIR / "me"
ME_DIR.mkdir(exist_ok=True)
OUTFIT_COUNT_FILE = BASE_DIR / "outfit_count.json"
DAILY_OUTFIT_LIMIT = 20

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


def _authorized(header: str) -> bool:
    passcode = env("APP_PASSCODE")
    if not passcode:
        return True
    scheme, _, encoded = header.partition(" ")
    if scheme.lower() != "basic":
        return False
    try:
        given = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        return False
    expected = f"{env('APP_USERNAME', 'me')}:{passcode}".encode()
    return secrets.compare_digest(given, expected)


@app.middleware("http")
async def password_gate(request: Request, call_next):
    path = request.url.path
    if not path.startswith(PUBLIC_PATHS) and not _authorized(request.headers.get("authorization", "")):
        return Response("Password required", 401, {"WWW-Authenticate": 'Basic realm="Reply Helper"'})
    if request.method in ("POST", "DELETE") and request.headers.get("sec-fetch-site") == "cross-site":
        return Response("Cross-site request blocked", 403)
    response = await call_next(request)
    if path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    else:
        response.headers.setdefault("Cache-Control", "no-cache")
    return response


@app.exception_handler(providers.ProviderError)
async def provider_error(_: Request, exc: providers.ProviderError):
    return JSONResponse({"detail": str(exc)}, status_code=exc.status)


class ReplyRequest(BaseModel):
    message: str = Field(min_length=1, max_length=5000)
    style: str


class ImageRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)


class MemoryAddRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    app: str = Field(default="chat", max_length=40)
    they_said: str = Field(default="", max_length=5000)
    i_said: str = Field(default="", max_length=5000)


class ProfileRequest(BaseModel):
    likes: str = Field(default="", max_length=2000)
    dislikes: str = Field(default="", max_length=2000)
    notes: str = Field(default="", max_length=2000)


class GeneratorProfile(BaseModel):
    description: str = Field(default="", max_length=10000)


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/api/config")
def config():
    return {"giphyKey": env("GIPHY_API_KEY"), "giphyRating": env("GIPHY_RATING", "pg-13")}


@app.get("/api/balance")
async def balance():
    return await providers.get_balance()


@app.get("/api/do-balance")
async def do_balance():
    token = env("DO_API_TOKEN")
    if not token:
        raise HTTPException(503, "DigitalOcean token not set. Add DO_API_TOKEN to .env.")
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.get(
                "https://api.digitalocean.com/v2/customers/my/balance",
                headers={"Authorization": f"Bearer {token}"},
            )
        response.raise_for_status()
        data = response.json()
        return {
            "account_balance": float(data.get("account_balance", 0)),
            "month_to_date_usage": float(data.get("month_to_date_usage", 0)),
            "month_to_date_balance": float(data.get("month_to_date_balance", 0)),
        }
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise HTTPException(502, "Couldn't check the DigitalOcean balance.")


@app.get("/api/runpod-balance")
async def runpod_balance():
    key = env("RUNPOD_API_KEY")
    if not key:
        raise HTTPException(503, "RunPod API key not set. Add RUNPOD_API_KEY to .env.")
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.get(
                "https://api.runpod.io/graphql",
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={"query": "{ myself { clientBalance } }"},
            )
        response.raise_for_status()
        data = response.json()
        balance = (data.get("data") or {}).get("myself", {}).get("clientBalance")
        if balance is None:
            raise ValueError("no balance")
        return {"balance": float(balance)}
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise HTTPException(502, "Couldn't check the RunPod balance.")


@app.get("/api/profile")
def get_profile():
    return profile.load()


@app.post("/api/profile")
def save_profile(body: ProfileRequest):
    profile.save(body.likes, body.dislikes, body.notes)
    return {"ok": True}


@app.get("/api/admin/version")
async def version():
    changes = await updates.recent()
    return {"current": updates.current(), "latest": changes[0]["id"] if changes else "", "changes": changes}


@app.post("/api/admin/update")
def update_now():
    updates.request()
    return {"ok": True}


@app.post("/api/admin/restart")
async def admin_restart():
    try:
        subprocess.Popen(["systemctl", "restart", "reply-helper"], start_new_session=True)
        return {"ok": True, "message": "Restart requested"}
    except Exception as exc:
        raise HTTPException(500, f"Could not restart: {exc}")


@app.post("/api/reply")
async def reply(body: ReplyRequest):
    style = body.style.lower()
    if style not in providers.STYLES:
        raise HTTPException(400, "Unknown style.")
    if not body.message.strip():
        raise HTTPException(400, "Paste a message first.")
    options = await providers.generate_reply(body.message.strip(), style)
    return {"options": options}


@app.post("/api/image")
async def image(body: ImageRequest):
    if not body.prompt.strip():
        raise HTTPException(400, "Describe the image first.")
    return {"image": await providers.generate_image(body.prompt.strip())}


def _extract_text(data: bytes) -> str:
    with Image.open(io.BytesIO(data)) as source:
        if source.width * source.height > 25_000_000:
            raise ValueError("too large")
        picture = ImageOps.exif_transpose(source).convert("L")
    histogram = picture.histogram()
    if sum(i * n for i, n in enumerate(histogram)) / sum(histogram) < 128:
        picture = ImageOps.invert(picture)
    if picture.width < 1000:
        picture = picture.resize((picture.width * 2, picture.height * 2))
    return pytesseract.image_to_string(picture, timeout=30).strip()


@app.post("/api/ocr")
async def ocr(file: UploadFile = File(...)):
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "That image is over 10 MB.")
    try:
        text = await run_in_threadpool(_extract_text, data)
    except pytesseract.TesseractNotFoundError:
        raise HTTPException(503, "Tesseract isn't installed on the server.")
    except (OSError, ValueError, RuntimeError, Image.DecompressionBombError):
        raise HTTPException(400, "Couldn't read that image. Try a PNG or JPG screenshot.")
    return {"text": text}


@app.post("/api/screen")
async def screen(
    file: UploadFile = File(...),
    style: str = Form("sweet"),
    contact_name: str = Form("", max_length=80),
    confirm_new: bool = Form(False),
):
    style = style.lower()
    if style not in providers.STYLES:
        raise HTTPException(400, "Unknown style.")
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "That image is over 10 MB.")
    try:
        with Image.open(io.BytesIO(data)) as picture:
            mime = Image.MIME[picture.format]
    except (OSError, KeyError, Image.DecompressionBombError):
        raise HTTPException(400, "Couldn't read that image.")

    seen = await providers.read_screen(data, mime)
    name = contact_name.strip() or seen["contact"]
    if not name:
        return {"status": "need_name"}
    if not seen["messages"]:
        raise HTTPException(422, "No messages found on that screen.")

    contact_id = memory.find(seen["app"], name) or memory.create(seen["app"] or "chat", name)

    saved = memory.history(contact_id)
    visible = seen["messages"]
    on_screen = {(m["from"], memory.normalize(m["text"])) for m in visible}
    earlier = [m for m in saved if (m["from"], memory.normalize(m["text"])) not in on_screen]
    latest = "\n".join(f"{m['from']}: {m['text']}" for m in visible)
    options = await providers.generate_reply(latest, style, earlier)

    memory.remember(contact_id, visible)
    return {"status": "ok", "contact": name, "options": options}


MAX_VIDEO = 100 * 1024 * 1024


@app.post("/api/recording")
async def learn_recording(
    file: UploadFile = File(...),
    contact_name: str = Form("", max_length=80),
):
    content_type = (file.content_type or "").lower()
    is_image = content_type.startswith("image/")
    provided_name = contact_name.strip()

    if is_image:
        data = await file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "That image is over 10 MB.")
        try:
            with Image.open(io.BytesIO(data)) as picture:
                mime = Image.MIME[picture.format]
        except (OSError, KeyError, Image.DecompressionBombError):
            raise HTTPException(400, "Couldn't read that image.")
        seen = await providers.read_screen(data, mime)
        name = provided_name or seen["contact"]
        if not name:
            raise HTTPException(422, "Enter the person's name in the Name box first, then upload.")
        messages = seen["messages"] or []
        contact_id = memory.create(seen["app"] or "chat", name)
        if messages:
            memory.remember(contact_id, messages)
        return {"contact": name, "saved": len(messages), "skipped_screens": 0}

    with tempfile.TemporaryDirectory() as folder:
        video = Path(folder) / "upload"
        size = 0
        with video.open("wb") as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_VIDEO:
                    raise HTTPException(413, "That recording is over 100 MB. Record a shorter one.")
                out.write(chunk)
        try:
            frames = await run_in_threadpool(recording.extract_frames, video)
        except FileNotFoundError:
            raise HTTPException(503, "ffmpeg isn't installed on the server.")
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    screens = [await providers.read_screen(frame, "image/jpeg") for frame in frames]
    app_name, name, batches = recording.pick_chat(screens, provided_name)
    name = name or provided_name
    if not name:
        raise HTTPException(422, "Enter the person's name in the Name box first, then upload.")
    contact_id = memory.create(app_name or "chat", name)
    saved_count = 0
    for batch in batches:
        memory.remember(contact_id, batch)
        saved_count += len(batch)
    return {"contact": name, "saved": saved_count, "skipped_screens": len(screens) - len(batches)}


@app.post("/api/memory/add")
def add_memory(body: MemoryAddRequest):
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "Need a name.")
    messages = []
    if body.they_said.strip():
        messages.append({"from": name, "text": body.they_said.strip()})
    if body.i_said.strip():
        messages.append({"from": "me", "text": body.i_said.strip()})
    if not messages:
        raise HTTPException(400, "Add at least one message.")
    contact_id = memory.create(body.app.strip() or "chat", name)
    memory.append(contact_id, messages)
    return {"ok": True, "contact": name, "saved": len(messages)}


@app.get("/api/contacts")
def list_contacts(archived: bool = False):
    memory.archive_inactive()
    return memory.contacts(include_archived=archived)


@app.get("/api/contacts/{contact_id}/history")
def contact_history(contact_id: int):
    history = memory.history(contact_id)
    if history is None:
        raise HTTPException(404, "No such contact.")
    return {"messages": history}


@app.delete("/api/contacts/{contact_id}")
def delete_contact(contact_id: int):
    if not memory.forget(contact_id):
        raise HTTPException(404, "No such contact.")
    return {"ok": True}


@app.post("/api/contacts/{contact_id}/restore")
def restore_contact(contact_id: int):
    if not memory.restore(contact_id):
        raise HTTPException(404, "No such contact.")
    return {"ok": True}


@app.post("/api/video/edit")
def edit_video(
    files: list[UploadFile] = File(...),
    shape: str = Form("same"),
    start: float = Form(0, ge=0, le=36000),
    end: float = Form(0, ge=0, le=36000),
    text: str = Form("", max_length=120),
    position: str = Form("bottom"),
):
    if not 1 <= len(files) <= 5:
        raise HTTPException(400, "Pick 1 to 5 videos.")
    if not video.busy.acquire(blocking=False):
        raise HTTPException(429, "Another video is still being made. Try again in a minute.")
    folder = tempfile.TemporaryDirectory()
    try:
        clips, total = [], 0
        for number, upload in enumerate(files):
            clip = Path(folder.name) / f"in{number}.bin"
            with open(clip, "wb") as handle:
                while chunk := upload.file.read(1024 * 1024):
                    total += len(chunk)
                    if total > video_limit:
                        raise HTTPException(413, "Those videos are over 100 MB together.")
                    handle.write(chunk)
            if not video.looks_like_video(clip):
                raise HTTPException(400, "Use MP4, MOV or WebM videos.")
            clips.append(clip)
        result = video.edit(clips, Path(folder.name), shape, start, end, text, position)
    except ValueError as exc:
        folder.cleanup()
        raise HTTPException(422, str(exc))
    except BaseException:
        folder.cleanup()
        raise
    finally:
        video.busy.release()
    return FileResponse(result, media_type="video/mp4", filename="video.mp4",
                        background=BackgroundTask(folder.cleanup))


def _check_outfit_limit() -> None:
    today = date.today().isoformat()
    data = {"date": today, "count": 0}
    if OUTFIT_COUNT_FILE.exists():
        try:
            data = json.loads(OUTFIT_COUNT_FILE.read_text())
        except Exception:
            pass
    if data.get("date") != today:
        data = {"date": today, "count": 0}
    if data["count"] >= DAILY_OUTFIT_LIMIT:
        raise HTTPException(429, f"Daily limit of {DAILY_OUTFIT_LIMIT} Outfit swaps reached. Try again tomorrow.")
    data["count"] += 1
    OUTFIT_COUNT_FILE.write_text(json.dumps(data))


def _to_jpg_1mp(data: bytes) -> bytes:
    with Image.open(io.BytesIO(data)) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        area = img.width * img.height
        if area > 1_000_000:
            scale = (1_000_000 / area) ** 0.5
            new_w = max(32, int(img.width * scale))
            new_h = max(32, int(img.height * scale))
            img = img.resize((new_w, new_h), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=90)
        return buf.getvalue()


# ---- Generator profile ----
@app.get("/api/generator/profile")
def get_generator_profile():
    return generator.load()


@app.post("/api/generator/profile")
def save_generator_profile(body: GeneratorProfile):
    generator.save(body.description)
    return {"ok": True}


# ---- Me library (permanent reference photos + videos) ----
@app.get("/api/me")
def list_me():
    items = []
    for f in sorted(ME_DIR.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if f.is_file() and f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".mp4", ".webm", ".mov"):
            items.append({
                "name": f.name,
                "url": f"/me/{f.name}",
                "size": f.stat().st_size,
                "time": int(f.stat().st_mtime),
                "type": "video" if f.suffix.lower() in (".mp4", ".webm", ".mov") else "image",
            })
    return {"items": items}


@app.post("/api/me")
async def add_me(file: UploadFile = File(...)):
    data = await file.read(100 * 1024 * 1024)
    if len(data) > 100 * 1024 * 1024:
        raise HTTPException(413, "File too large (max 100 MB).")
    ext = Path(file.filename or "file.bin").suffix.lower() or ".bin"
    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".mp4", ".webm", ".mov"):
        raise HTTPException(400, "Only images and videos can be added to the me library.")
    name = f"{int(time.time())}_{secrets.token_hex(4)}{ext}"
    path = ME_DIR / name
    path.write_bytes(data)
    return {"ok": True, "name": name, "url": f"/me/{name}"}


@app.delete("/api/me/{name}")
def delete_me(name: str):
    path = ME_DIR / name
    if not path.is_file() or ".." in name:
        raise HTTPException(404, "Not found.")
    path.unlink()
    return {"ok": True}


# ---- Media storage for generated images/videos ----
@app.get("/api/media")
def list_media():
    items = []
    for f in sorted(MEDIA_DIR.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if f.is_file() and f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".mp4", ".webm"):
            items.append({
                "name": f.name,
                "url": f"/media/{f.name}",
                "size": f.stat().st_size,
                "time": int(f.stat().st_mtime),
            })
    return {"items": items[:50]}


@app.post("/api/media/save")
async def save_media(file: UploadFile = File(...)):
    data = await file.read(200 * 1024 * 1024)
    if len(data) > 200 * 1024 * 1024:
        raise HTTPException(413, "File too large.")
    ext = Path(file.filename or "file.bin").suffix.lower() or ".bin"
    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".mp4", ".webm"):
        raise HTTPException(400, "Only images and videos can be saved.")
    name = f"{int(time.time())}_{secrets.token_hex(4)}{ext}"
    path = MEDIA_DIR / name
    path.write_bytes(data)
    return {"ok": True, "name": name, "url": f"/media/{name}"}


@app.delete("/api/media/{name}")
def delete_media(name: str):
    path = MEDIA_DIR / name
    if not path.is_file() or ".." in name:
        raise HTTPException(404, "Not found.")
    path.unlink()
    return {"ok": True}



@app.post("/api/generate")
async def generate(
    prompt: str = Form(...),
    mode: str = Form("cheapest"),
    model: str = Form("outfit"),
    files: list[UploadFile] = File(default=[]),
):
    endpoint = env("RUNPOD_OUTFIT_ENDPOINT") or env("RUNPOD_GENERATE_ENDPOINT")
    if not endpoint or not env("RUNPOD_API_KEY"):
        raise HTTPException(503, "RunPod endpoint or API key not set.")
    ref_data = None
    for f in files:
        data = await f.read(MAX_UPLOAD)
        if data and f.content_type and f.content_type.startswith("image/"):
            ref_data = data
            break
    if ref_data is None:
        for fp in sorted(ME_DIR.glob("*"), key=lambda x: x.stat().st_mtime, reverse=True):
            if fp.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                ref_data = fp.read_bytes()
                break
    if ref_data is None:
        raise HTTPException(400, "No reference image found. Add one in Library or attach an image.")
    try:
        ref_jpg = await run_in_threadpool(_to_jpg_1mp, ref_data)
    except Exception as exc:
        raise HTTPException(400, f"Couldn't process reference: {exc}")
    seed = random.randint(0, 2**32 - 1)
    if model == "outfit" or model not in ("edit", "animate"):
        # Use the workflow that is already loaded
        job = recipes.outfit_workflow("ref.jpg", "ref.jpg", prompt, seed)
    else:
        job = recipes.edit_workflow("ref.jpg", prompt, seed)
    images = [runpod_client.picture("ref.jpg", ref_jpg)]
    payload = {"workflow": job, "images": images}
    try:
        job_id = await run_in_threadpool(runpod_client.start, endpoint, payload)
        result = await run_in_threadpool(runpod_client.wait, endpoint, job_id)
    except Exception as exc:
        raise HTTPException(502, str(exc))
    files_out = result.get("files") or []
    if not files_out:
        raise HTTPException(502, "No result from the worker.")
    img_b64 = files_out[0].get("data")
    if not img_b64:
        raise HTTPException(502, "Empty result data.")
    try:
        img_bytes = base64.b64decode(img_b64)
    except Exception as exc:
        raise HTTPException(502, f"Decode failed: {exc}")
    name = f"gen_{int(time.time())}_{secrets.token_hex(4)}.jpg"
    path = MEDIA_DIR / name
    path.write_bytes(img_bytes)
    return {"ok": True, "url": f"/media/{name}", "name": name}


app.mount("/me", StaticFiles(directory=ME_DIR), name="me")
app.mount("/media", StaticFiles(directory=MEDIA_DIR), name="media")
app.mount("/", StaticFiles(directory=BASE_DIR / "static", html=True), name="static")

@app.post("/api/generate")
async def generate(
    prompt: str = Form(...),
    mode: str = Form("cheapest"),
    files: list[UploadFile] = File(default=[]),
):
    endpoint = env("RUNPOD_OUTFIT_ENDPOINT") or env("RUNPOD_GENERATE_ENDPOINT")
    if not endpoint or not env("RUNPOD_API_KEY"):
        raise HTTPException(503, "RunPod endpoint or API key not set.")
    # Pick a reference image: first uploaded file, or first image from me library
    ref_data = None
    ref_name = "ref.jpg"
    for f in files:
        data = await f.read(MAX_UPLOAD)
        if data and f.content_type and f.content_type.startswith("image/"):
            ref_data = data
            ref_name = f.filename or "ref.jpg"
            break
    if ref_data is None:
        for p in sorted(ME_DIR.glob("*"), key=lambda x: x.stat().st_mtime, reverse=True):
            if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                ref_data = p.read_bytes()
                ref_name = p.name
                break
    if ref_data is None:
        raise HTTPException(400, "No reference image found. Add one in Library or attach an image.")
    try:
        ref_jpg = await run_in_threadpool(_to_jpg_1mp, ref_data)
    except Exception as exc:
        raise HTTPException(400, f"Couldn't process reference: {exc}")
    seed = random.randint(0, 2**32 - 1)
    steps = 4 if mode == "cheapest" else 12 if mode == "standard" else 25
    job = recipes.edit_workflow("ref.jpg", prompt, seed)
    # adjust steps if the workflow supports it (angles/edit uses 4 by default)
    images = [runpod_client.picture("ref.jpg", ref_jpg)]
    payload = {"workflow": job, "images": images}
    try:
        job_id = await run_in_threadpool(runpod_client.start, endpoint, payload)
        result = await run_in_threadpool(runpod_client.wait, endpoint, job_id)
    except Exception as exc:
        raise HTTPException(502, str(exc))
    files_out = result.get("files") or []
    if not files_out:
        raise HTTPException(502, "No result from the worker.")
    img_b64 = files_out[0].get("data")
    if not img_b64:
        raise HTTPException(502, "Empty result data.")
    try:
        img_bytes = base64.b64decode(img_b64)
    except Exception as exc:
        raise HTTPException(502, f"Decode failed: {exc}")
    name = f"gen_{int(time.time())}_{secrets.token_hex(4)}.jpg"
    path = MEDIA_DIR / name
    path.write_bytes(img_bytes)
    return {"ok": True, "url": f"/media/{name}", "name": name}

app.mount("/me", StaticFiles(directory=ME_DIR), name="me")
app.mount("/media", StaticFiles(directory=MEDIA_DIR), name="media")
app.mount("/", StaticFiles(directory=BASE_DIR / "static", html=True), name="static")
