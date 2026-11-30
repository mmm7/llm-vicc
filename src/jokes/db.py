"""The catalog database (data/jokes.db): what the models said and what gets rated.

- `generations`: one row per model reply (110 today). Rebuilt from the raw log
  (data/generations.jsonl) and the manual decisions (data/annotations.json), so it is
  always disposable.
- `jokes`: one row per *unique* joke, the unit friends rank. Several generations (other
  models, or the same model again) can point at one joke via `generations.joke_id`.
  Filled in by the duplicate-finding step; empty until then.

Rating data (friends, batches, rankings) is NOT rebuildable and does not belong in this
file; see DESIGN.md.
"""

from __future__ import annotations

import sqlite3

from jokes import annotations
from jokes.clean import auto_flags, clean_text
from jokes.config import DATA_DIR
from jokes.generate import load_log

DB_PATH = DATA_DIR / "jokes.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS generations (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    key            TEXT NOT NULL UNIQUE,       -- '<conversation>#<ordinal>', stable across rebuilds
    event          TEXT NOT NULL,
    language       TEXT NOT NULL,
    model          TEXT NOT NULL,
    conversation   TEXT NOT NULL,
    ordinal        INTEGER NOT NULL,
    raw            TEXT NOT NULL,
    cleaned        TEXT NOT NULL,              -- from the cleaner
    flags          TEXT NOT NULL DEFAULT '',   -- from the cleaner
    kind           TEXT,                       -- joke / refusal / essay / nonsense (LLM pass, later)
    joke_id        INTEGER REFERENCES jokes(id),
    override_text  TEXT,                       -- copied from annotations.json
    excluded       INTEGER NOT NULL DEFAULT 0, -- copied from annotations.json
    exclude_reason TEXT                        -- copied from annotations.json
);

CREATE TABLE IF NOT EXISTS jokes (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    event                   TEXT NOT NULL,
    canonical_text          TEXT NOT NULL,     -- the wording raters see
    canonical_generation_id INTEGER REFERENCES generations(id)
);
"""


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    old_layout = [r[1] for r in conn.execute("PRAGMA table_info(jokes)")]
    if "key" in old_layout:  # `jokes` used to hold the generations
        raise SystemExit(
            f"{DB_PATH} has the old layout (table `jokes` held the generations). "
            "Delete it and run `uv run jokes clean`; manual decisions live in data/annotations.json."
        )
    conn.executescript(SCHEMA)
    return conn


def apply_annotations(conn: sqlite3.Connection) -> list[str]:
    """Copy the decisions in annotations.json onto the generations. Returns unknown keys."""
    conn.execute("UPDATE generations SET override_text=NULL, excluded=0, exclude_reason=NULL")
    orphans = []
    for key, entry in annotations.load()["generations"].items():
        cur = conn.execute(
            "UPDATE generations SET override_text=?, excluded=?, exclude_reason=? WHERE key=?",
            (entry.get("text"), 1 if entry.get("excluded") else 0, entry.get("reason"), key),
        )
        if cur.rowcount == 0:
            orphans.append(key)
    conn.commit()
    return orphans


def rebuild(conn: sqlite3.Connection) -> tuple[int, list[str]]:
    """(Re)build generations from the raw log, then apply annotations.

    Returns (generations processed, annotation keys that match no generation).
    """
    n = 0
    for cid, records in load_log().items():
        for r in records:
            cleaned = clean_text(r["response"])
            conn.execute(
                """INSERT INTO generations (key, event, language, model, conversation, ordinal, raw, cleaned, flags)
                   VALUES (?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(key) DO UPDATE SET raw=excluded.raw, cleaned=excluded.cleaned, flags=excluded.flags""",
                (f"{cid}#{r['ordinal']}", r["event"], r["language"], r["model"], cid,
                 r["ordinal"], r["response"], cleaned, ",".join(auto_flags(r["response"], cleaned))),
            )
            n += 1
    conn.commit()
    return n, apply_annotations(conn)


def final_text(row: sqlite3.Row) -> str:
    """What raters will see for this generation: the admin's edit if any, else the cleaned text."""
    return row["override_text"] if row["override_text"] is not None else row["cleaned"]
