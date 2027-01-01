"""Which version is running, whether GitHub has a newer one, and asking the server to update.

The app can't run the update itself (it isn't root). It creates a flag file, and a systemd
path unit installed by deploy/auto-update.sh starts the updater.
"""
import time

import httpx

from .config import BASE_DIR

COMMITS_URL = "https://api.github.com/repos/keezoe200-del/reply-helper/commits?sha=main&per_page=15"
FLAG = BASE_DIR / "data" / "update-requested"


def current() -> str:
    git = BASE_DIR / ".git"
    try:
        head = (git / "HEAD").read_text().strip()
        if not head.startswith("ref: "):
            return head
        ref = head[5:]
        if (git / ref).exists():
            return (git / ref).read_text().strip()
        for line in (git / "packed-refs").read_text().splitlines():
            if line.endswith(" " + ref):
                return line.split()[0]
    except OSError:
        pass
    return ""


_cache: tuple[float, list] = (0.0, [])


async def recent() -> list[dict]:
    """The newest changes on GitHub, newest first. Cached: GitHub limits anonymous requests."""
    global _cache
    when, changes = _cache
    if changes and time.monotonic() - when < 60:
        return changes
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(COMMITS_URL)
        response.raise_for_status()
        changes = [
            {"id": c["sha"], "title": c["commit"]["message"].splitlines()[0]} for c in response.json()
        ]
    except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError):
        return []
    _cache = (time.monotonic(), changes)
    return changes


def request() -> None:
    FLAG.parent.mkdir(parents=True, exist_ok=True)
    FLAG.touch()
