"""Which version is running, whether GitHub has a newer one, and asking the server to update.

The app can't run the update itself (it isn't root). It creates a flag file, and a systemd
path unit installed by deploy/auto-update.sh starts the updater.
"""
import httpx

from .config import BASE_DIR

LATEST_URL = "https://api.github.com/repos/keezoe200-del/reply-helper/commits/main"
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


async def latest() -> str:
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(LATEST_URL, headers={"Accept": "application/vnd.github.sha"})
        response.raise_for_status()
        return response.text.strip()
    except httpx.HTTPError:
        return ""


def request() -> None:
    FLAG.parent.mkdir(parents=True, exist_ok=True)
    FLAG.touch()
