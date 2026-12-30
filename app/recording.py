"""Turns a screen recording of one chat into saved memory."""
import io
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

from . import memory

MAX_FRAMES = 30  # each frame is one AI call


def extract_frames(video: Path) -> list[bytes]:
    """One frame every 1.5 seconds, skipping frames where nothing moved."""
    with tempfile.TemporaryDirectory() as folder:
        try:
            subprocess.run(
                ["ffmpeg", "-loglevel", "error", "-protocol_whitelist", "file", "-i", str(video),
                 "-vf", "fps=2/3,scale='min(1080,iw)':-2", "-frames:v", str(MAX_FRAMES),
                 f"{folder}/%03d.jpg"],
                check=True, timeout=120, capture_output=True)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            raise ValueError("Couldn't read that recording.")
        frames, previous = [], None
        for path in sorted(Path(folder).glob("*.jpg")):
            data = path.read_bytes()
            small = Image.open(io.BytesIO(data)).convert("L").resize((64, 128))
            if previous is None or ImageStat.Stat(ImageChops.difference(small, previous)).mean[0] > 2:
                frames.append(data)
                previous = small
    return frames


def pick_chat(screens: list[dict], wanted: str = "") -> tuple[str, str, list[list[dict]]]:
    """Choose ONE contact and return only the screens showing that name."""
    named = [s for s in screens if s["contact"] and s["messages"]]
    if wanted:
        named = [s for s in named if memory.normalize(s["contact"]) == memory.normalize(wanted)]
    if not named:
        return "", "", []
    key = Counter((memory.normalize(s["app"]), memory.normalize(s["contact"])) for s in named).most_common(1)[0][0]
    mine = [s for s in named if (memory.normalize(s["app"]), memory.normalize(s["contact"])) == key]
    return mine[0]["app"], mine[0]["contact"], [s["messages"] for s in mine]
