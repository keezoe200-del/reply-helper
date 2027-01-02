import io
import subprocess

from fastapi.testclient import TestClient

from app import video
from app.main import app


def clip(tmp_path, name, size, sound):
    path = tmp_path / name
    args = [video.ffmpeg(), "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc=s={size}:d=2"]
    if sound:
        args += ["-f", "lavfi", "-i", "sine=d=2", "-c:a", "aac"]
    subprocess.run([*args, "-pix_fmt", "yuv420p", str(path)], check=True)
    return path.read_bytes()


def send(files, **data):
    upload = [("files", (f"{i}.mp4", io.BytesIO(body), "video/mp4")) for i, body in enumerate(files)]
    return TestClient(app).post("/api/video/edit", files=upload, data=data)


def test_join_resize_caption(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_PASSCODE", "")
    one = clip(tmp_path, "a.mp4", "320x240", True)
    two = clip(tmp_path, "b.mp4", "240x320", False)
    response = send([one, two], shape="tall", text="hello there")
    assert response.status_code == 200, response.text
    out = tmp_path / "out.mp4"
    out.write_bytes(response.content)
    assert video._info(out) == (720, 1280, True)


def test_trim_and_bad_input(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_PASSCODE", "")
    one = clip(tmp_path, "a.mp4", "320x240", False)
    assert send([one], start=0.5, end=1.5).status_code == 200
    assert send([one, one], end=1).status_code == 422
    assert send([b"#EXTM3U\nfile:///etc/passwd\n"]).status_code == 400
    assert not video.busy.locked()
