"""Per-contact conversation memory (SQLite). Every query is scoped to ONE contact.

Inactive contacts are soft-archived after ARCHIVE_DAYS. Permanent delete removes them forever.
"""
import sqlite3
import unicodedata
from contextlib import closing
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path

from .config import BASE_DIR, env

ARCHIVE_DAYS = int(env("ARCHIVE_DAYS", "45"))  # default 45 days of inactivity


def _connect() -> sqlite3.Connection:
    path = Path(env("DB_PATH") or BASE_DIR / "data" / "memory.db")
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10, isolation_level=None)
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS contacts(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            app TEXT NOT NULL, key TEXT NOT NULL, name TEXT NOT NULL,
            last_seen TEXT,
            archived INTEGER NOT NULL DEFAULT 0,
            UNIQUE(app, key));
        CREATE TABLE IF NOT EXISTS messages(
            contact_id INTEGER NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
            position INTEGER NOT NULL, sender TEXT NOT NULL, text TEXT NOT NULL);
    """)
    try:
        db.execute("ALTER TABLE contacts ADD COLUMN last_seen TEXT")
    except sqlite3.OperationalError:
        pass
    try:
        db.execute("ALTER TABLE contacts ADD COLUMN archived INTEGER NOT NULL DEFAULT 0")
    except sqlite3.OperationalError:
        pass
    return db


def normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).split()).casefold()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def find(app: str, name: str) -> int | None:
    with closing(_connect()) as db:
        row = db.execute("SELECT id FROM contacts WHERE app=? AND key=?",
                         (normalize(app), normalize(name))).fetchone()
    return row[0] if row else None


def create(app: str, name: str) -> int:
    with closing(_connect()) as db:
        db.execute(
            "INSERT OR IGNORE INTO contacts(app, key, name, last_seen) VALUES(?,?,?,?)",
            (normalize(app), normalize(name), name.strip(), _now()),
        )
        db.execute(
            "UPDATE contacts SET last_seen=?, archived=0 WHERE app=? AND key=?",
            (_now(), normalize(app), normalize(name)),
        )
    return find(app, name)


def touch(contact_id: int) -> None:
    with closing(_connect()) as db:
        db.execute("UPDATE contacts SET last_seen=?, archived=0 WHERE id=?", (_now(), contact_id))


def history(contact_id: int) -> list[dict]:
    with closing(_connect()) as db:
        rows = db.execute("SELECT sender, text FROM messages WHERE contact_id=? ORDER BY position",
                          (contact_id,)).fetchall()
    return [{"from": sender, "text": text} for sender, text in rows]


def merge(old: list[dict], new: list[dict]) -> list[dict]:
    a = [(m["from"], normalize(m["text"])) for m in old]
    b = [(m["from"], normalize(m["text"])) for m in new]
    i, j, n = SequenceMatcher(None, a, b, autojunk=False).find_longest_match()
    solid = n >= 2 or (n == 1 and (len(a[i][1]) >= 15 or len(b) == 1))
    if not solid:
        return old + new
    head = old[:i] if i >= j else new[:j]
    old_tail, new_tail = old[i + n:], new[j + n:]
    tail = new_tail if len(new_tail) > len(old_tail) else old_tail
    return head + old[i:i + n] + tail


def remember(contact_id: int, screen: list[dict]) -> None:
    with closing(_connect()) as db:
        db.execute("BEGIN IMMEDIATE")
        rows = db.execute("SELECT sender, text FROM messages WHERE contact_id=? ORDER BY position",
                          (contact_id,)).fetchall()
        merged = merge([{"from": s, "text": t} for s, t in rows], screen)
        db.execute("DELETE FROM messages WHERE contact_id=?", (contact_id,))
        db.executemany("INSERT INTO messages VALUES(?,?,?,?)",
                       [(contact_id, p, m["from"], m["text"]) for p, m in enumerate(merged)])
        db.execute("UPDATE contacts SET last_seen=?, archived=0 WHERE id=?", (_now(), contact_id))
        db.execute("COMMIT")


def append(contact_id: int, messages: list[dict]) -> None:
    """Append messages to the end of a contact's history (for manual entry)."""
    if not messages:
        return
    with closing(_connect()) as db:
        db.execute("BEGIN IMMEDIATE")
        last = db.execute("SELECT MAX(position) FROM messages WHERE contact_id=?", (contact_id,)).fetchone()[0]
        start = (last + 1) if last is not None else 0
        db.executemany("INSERT INTO messages VALUES(?,?,?,?)",
                       [(contact_id, start + i, m["from"], m["text"]) for i, m in enumerate(messages)])
        db.execute("UPDATE contacts SET last_seen=?, archived=0 WHERE id=?", (_now(), contact_id))
        db.execute("COMMIT")


def contacts(include_archived: bool = False) -> list[dict]:
    with closing(_connect()) as db:
        if include_archived:
            rows = db.execute(
                "SELECT id, app, name, last_seen, archived FROM contacts ORDER BY name"
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT id, app, name, last_seen, archived FROM contacts WHERE archived=0 ORDER BY name"
            ).fetchall()
    return [
        {"id": i, "app": a, "name": n, "last_seen": ls, "archived": bool(arch)}
        for i, a, n, ls, arch in rows
    ]


def archive_inactive() -> int:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=ARCHIVE_DAYS)).isoformat(timespec="seconds")
    with closing(_connect()) as db:
        cur = db.execute(
            "UPDATE contacts SET archived=1 WHERE archived=0 AND (last_seen IS NULL OR last_seen < ?)",
            (cutoff,),
        )
        return cur.rowcount


def forget(contact_id: int) -> bool:
    with closing(_connect()) as db:
        return db.execute("DELETE FROM contacts WHERE id=?", (contact_id,)).rowcount > 0


def restore(contact_id: int) -> bool:
    with closing(_connect()) as db:
        return db.execute("UPDATE contacts SET archived=0 WHERE id=?", (contact_id,)).rowcount > 0
