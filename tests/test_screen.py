import io

import pytest
from PIL import Image

from app import memory, providers
from tests.test_app import auth, client


def msgs(*items):
    return [{"from": "them", "text": t} for t in items]


@pytest.fixture(autouse=True)
def setup(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_USERNAME", "me")
    monkeypatch.setenv("APP_PASSCODE", "secret")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "m.db"))


def shoot(monkeypatch, contact, texts, **form):
    seen_earlier = []

    async def read(data, mime):
        return {"app": "sms", "contact": contact, "messages": msgs(*texts)}

    async def reply(message, style, earlier=None):
        seen_earlier.extend(m["text"] for m in earlier or [])
        return "ok!"

    monkeypatch.setattr(providers, "read_screen", read)
    monkeypatch.setattr(providers, "generate_reply", reply)
    png = io.BytesIO()
    Image.new("RGB", (10, 10)).save(png, "PNG")
    r = client.post("/api/screen", files={"file": ("s.png", png.getvalue())}, data=form, headers=auth())
    return r.json(), seen_earlier


def test_memory_is_per_contact(monkeypatch):
    assert shoot(monkeypatch, "Jack", ["jack secret"])[0]["status"] == "confirm_contact"
    assert memory.contacts() == []
    shoot(monkeypatch, "Jack", ["jack secret"], confirm_new="true")
    _, earlier = shoot(monkeypatch, "Sam", ["sam hello"], confirm_new="true")
    assert earlier == []
    result, earlier = shoot(monkeypatch, "  jack ", ["something new"])
    assert result["status"] == "ok" and earlier == ["jack secret"]


def test_unreadable_name(monkeypatch):
    assert shoot(monkeypatch, "", ["hi"])[0] == {"status": "need_name"}


def test_merge():
    old = msgs("first message here", "second", "third")
    assert memory.merge(old, msgs("second", "third", "fourth")) == old + msgs("fourth")
    assert memory.merge(old, msgs("zero", "first message here", "second")) == msgs("zero") + old
    assert memory.merge(old, msgs("second", "third")) == old
    assert memory.merge(old, old) == old


def test_forget(monkeypatch):
    shoot(monkeypatch, "Jack", ["hi"], confirm_new="true")
    cid = memory.contacts()[0]["id"]
    assert client.delete(f"/api/contacts/{cid}", headers=auth()).status_code == 200
    assert memory.history(cid) == []
