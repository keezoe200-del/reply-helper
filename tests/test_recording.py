import shutil
import subprocess

import pytest

from app import recording


def screen(contact, text):
    return {"app": "sms", "contact": contact, "messages": [{"from": "them", "text": text}]}


def test_only_one_chat_is_kept():
    screens = [screen("Jack", "a"), screen("Sam", "private"), screen("jack", "b"), screen("", "c")]
    _, name, batches = recording.pick_chat(screens)
    assert name == "Jack"
    assert [b[0]["text"] for b in batches] == ["a", "b"]


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_extract_frames(tmp_path):
    video = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                    "testsrc=duration=6:size=360x640:rate=10", str(video)], check=True)
    assert len(recording.extract_frames(video)) >= 2
