import base64
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app.main import app

client = TestClient(app)


def auth(password="secret"):
    return {"Authorization": "Basic " + base64.b64encode(f"me:{password}".encode()).decode()}


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setenv("APP_USERNAME", "me")
    monkeypatch.setenv("APP_PASSCODE", "secret")
    for name in ("AI_API_URL", "IMAGE_API_URL", "GIPHY_API_KEY"):
        monkeypatch.setenv(name, "")


def test_password_gate():
    assert client.get("/").status_code == 401
    assert client.get("/api/config").status_code == 401
    assert client.get("/api/config", headers=auth("wrong")).status_code == 401
    assert client.get("/", headers=auth()).status_code == 200
    assert client.get("/manifest.webmanifest").status_code == 200
    assert client.get("/icons/../app.js").status_code in (401, 404)


def test_unconfigured_providers_say_so():
    r = client.post("/api/reply", json={"message": "hi", "style": "sweet"}, headers=auth())
    assert r.status_code == 503
    r = client.post("/api/image", json={"prompt": "cat"}, headers=auth())
    assert r.status_code == 503


def test_bad_input():
    r = client.post("/api/reply", json={"message": "hi", "style": "nope"}, headers=auth())
    assert r.status_code == 400
    r = client.post("/api/ocr", files={"file": ("x.png", b"not an image")}, headers=auth())
    assert r.status_code == 400
    headers = {**auth(), "Sec-Fetch-Site": "cross-site"}
    assert client.post("/api/image", json={"prompt": "cat"}, headers=headers).status_code == 403


@pytest.mark.parametrize("background,ink", [("white", "black"), ("black", "white")])
def test_ocr(background, ink):
    picture = Image.new("RGB", (600, 120), background)
    ImageDraw.Draw(picture).text((20, 30), "Are we still on for dinner?", fill=ink,
                                 font=ImageFont.load_default(size=36))
    buffer = io.BytesIO()
    picture.save(buffer, "PNG")
    r = client.post("/api/ocr", files={"file": ("s.png", buffer.getvalue())}, headers=auth())
    assert r.status_code == 200
    assert "dinner" in r.json()["text"].lower()
