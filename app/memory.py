"""Per-contact conversation memory (SQLite). Every query is scoped to ONE contact."""
import sqlite3
import unicodedata
from contextlib import closing
from difflib import SequenceMatcher
from pathlib import Path

from .config import BASE_DIR, env


def _connect() -> sqlite3.Connection:
    path = Path(env("DB_PATH") or BASE_DIR / "data" / "memory.db")
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10, isolation_level=None)
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS contacts(
            id INTEGER PRIMARY KEY AUTOINCREMENT,  -- ids are never reused after deletion
            app TEXT NOT NULL, key TEXT NOT NULL, name TEXT NOT NULL,
            UNIQUE(app, key));
        CREATE TABLE IF NOT EXISTS messages(
            contact_id INTEGER NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
            position INTEGER NOT NULL, sender TEXT NOT NULL, text TEXT NOT NULL);
    """)
    return db


def normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).split()).casefold()


def find(app: str, name: str) -> int | None:
    with closing(_connect()) as db:
        row = db.execute("SELECT id FROM contacts WHERE app=? AND key=?",
                         (normalize(app), normalize(name))).fetchone()
    return row[0] if row else None


def create(app: str, name: str) -> int:
    with closing(_connect()) as db:
        db.execute("INSERT OR IGNORE INTO contacts(app, key, name) VALUES(?,?,?)",
                   (normalize(app), normalize(name), name.strip()))
    return find(app, name)


def history(contact_id: int) -> list[dict]:
    with closing(_connect()) as db:
        rows = db.execute("SELECT sender, text FROM messages WHERE contact_id=? ORDER BY position",
                          (contact_id,)).fetchall()
    return [{"from": sender, "text": text} for sender, text in rows]


def merge(old: list[dict], new: list[dict]) -> list[dict]:
    """Stitch a screenful into saved history, whether it is newer or scrolled-up older."""
    a = [(m["from"], normalize(m["text"])) for m in old]
    b = [(m["from"], normalize(m["text"])) for m in new]
    i, j, n = SequenceMatcher(None, a, b, autojunk=False).find_longest_match()
    # One short repeated line ("ok", "lol") is not enough to prove two screens overlap.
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
        db.execute("COMMIT")


def contacts() -> list[dict]:
    with closing(_connect()) as db:
        rows = db.execute("SELECT id, app, name FROM contacts ORDER BY name").fetchall()
    return [{"id": i, "app": a, "name": n} for i, a, n in rows]


def forget(contact_id: int) -> bool:
    with closing(_connect()) as db:
        return db.execute("DELETE FROM contacts WHERE id=?", (contact_id,)).rowcount > 0
