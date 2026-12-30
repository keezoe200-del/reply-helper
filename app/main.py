import base64
import binascii
import io
import secrets

import pytesseract
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from . import providers
from .config import BASE_DIR, env

MAX_UPLOAD = 10 * 1024 * 1024
# Icons and manifest hold nothing private, and phones fetch them without the password.
PUBLIC_PATHS = ("/manifest.webmanifest", "/icons/", "/health")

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
    # Stops other websites from making her logged-in browser call the API.
    if request.method == "POST" and request.headers.get("sec-fetch-site") == "cross-site":
        return Response("Cross-site request blocked", 403)
    response = await call_next(request)
    if path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(providers.ProviderError)
async def provider_error(_: Request, exc: providers.ProviderError):
    return JSONResponse({"detail": str(exc)}, status_code=exc.status)


class ReplyRequest(BaseModel):
    message: str = Field(min_length=1, max_length=5000)
    style: str


class ImageRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/api/config")
def config():
    # The Giphy key is intentionally sent to the (password-protected) browser:
    # Giphy requires search requests to come from the client.
    return {"giphyKey": env("GIPHY_API_KEY"), "giphyRating": env("GIPHY_RATING", "pg-13")}


@app.post("/api/reply")
async def reply(body: ReplyRequest):
    style = body.style.lower()
    if style not in providers.STYLES:
        raise HTTPException(400, "Unknown style.")
    if not body.message.strip():
        raise HTTPException(400, "Paste a message first.")
    return {"reply": await providers.generate_reply(body.message.strip(), style)}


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
    # Dark-mode chat screenshots read much better inverted.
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


# Keep last so it doesn't swallow the routes above.
app.mount("/", StaticFiles(directory=BASE_DIR / "static", html=True), name="static")
