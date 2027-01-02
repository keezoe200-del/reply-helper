"""Locked description of you for consistent image/video generation."""
import json
from pathlib import Path

from .config import BASE_DIR

DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)
PROFILE_FILE = DATA_DIR / "generator_profile.json"


def load() -> dict:
    if PROFILE_FILE.exists():
        try:
            return json.loads(PROFILE_FILE.read_text())
        except Exception:
            pass
    return {"description": ""}


def save(description: str) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    PROFILE_FILE.write_text(json.dumps({"description": description.strip()}, indent=2))
