"""Personal profile (likes, dislikes, notes) used when generating replies."""
import json
from pathlib import Path

from .config import BASE_DIR, env

PROFILE_PATH = Path(env("PROFILE_PATH") or BASE_DIR / "data" / "profile.json")


def load() -> dict:
    if not PROFILE_PATH.exists():
        return {"likes": "", "dislikes": "", "notes": ""}
    try:
        data = json.loads(PROFILE_PATH.read_text())
        return {
            "likes": str(data.get("likes") or ""),
            "dislikes": str(data.get("dislikes") or ""),
            "notes": str(data.get("notes") or ""),
        }
    except (OSError, json.JSONDecodeError):
        return {"likes": "", "dislikes": "", "notes": ""}


def save(likes: str, dislikes: str, notes: str) -> None:
    PROFILE_PATH.parent.mkdir(parents=True, exist_ok=True)
    PROFILE_PATH.write_text(json.dumps({
        "likes": likes.strip(),
        "dislikes": dislikes.strip(),
        "notes": notes.strip(),
    }, indent=2))


def as_context() -> str:
    """Return a short block to inject into reply prompts, or empty string."""
    p = load()
    parts = []
    if p["likes"]:
        parts.append(f"Things I like: {p['likes']}")
    if p["dislikes"]:
        parts.append(f"Things I don't like: {p['dislikes']}")
    if p["notes"]:
        parts.append(f"About me: {p['notes']}")
    if not parts:
        return ""
    return "About me (use this to stay consistent):\n" + "\n".join(parts) + "\n\n"
