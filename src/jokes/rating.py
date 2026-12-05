"""The rating data (data/rating.db): friends, batches and rankings.

Unlike data/jokes.db this cannot be rebuilt, so it is git-ignored and needs backups.
Joke ids may change when the catalog does (merge, exclusion), so every assigned joke also
stores the exact text shown and the keys of the generations it stood for. `current_joke_id`
follows those keys to today's catalog; nothing here is ever rewritten to match it.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from jokes.config import DATA_DIR

DB_PATH = DATA_DIR / "rating.db"

SCHEMA = """
-- Copy of data/friends.json (`jokes friends sync`), for fast token lookups.
CREATE TABLE IF NOT EXISTS friends (
    token TEXT PRIMARY KEY,
    alias TEXT NOT NULL,
    event TEXT NOT NULL,
    UNIQUE (alias, event)
);

-- No foreign key to friends: revoking a link must not delete what was rated with it.
CREATE TABLE IF NOT EXISTS batches (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    alias        TEXT NOT NULL,
    event        TEXT NOT NULL,
    assigned_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    submitted_at TEXT                      -- NULL while the batch is open
);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_batch ON batches (alias, event) WHERE submitted_at IS NULL;

CREATE TABLE IF NOT EXISTS batch_jokes (
    batch_id    INTEGER NOT NULL REFERENCES batches(id),
    position    INTEGER NOT NULL,          -- display order, 1..n
    joke_id     INTEGER NOT NULL,          -- catalog id when assigned
    joke_key    TEXT NOT NULL,             -- generation key of the wording shown
    member_keys TEXT NOT NULL,             -- JSON list: every generation of the joke when assigned
    shown_text  TEXT NOT NULL,
    rank        INTEGER,                   -- 1 = funniest; set on submit
    laughed     INTEGER,                   -- 0/1; set on submit
    PRIMARY KEY (batch_id, position),
    UNIQUE (batch_id, joke_id)
);
"""


def connect(path: Path | None = None) -> sqlite3.Connection:
    path = path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def assign_batch(
    conn: sqlite3.Connection, catalog: sqlite3.Connection, alias: str, event: str, joke_ids: list[int]
) -> int:
    """Save a batch as shown to a friend. Choosing `joke_ids` is the batching step's job.

    All or nothing. Raises ValueError for a joke not in this event's pool, and
    sqlite3.IntegrityError for a repeated joke or a second open batch.
    """
    with conn:
        batch_id = conn.execute("INSERT INTO batches (alias, event) VALUES (?,?)", (alias, event)).lastrowid
        for position, joke_id in enumerate(joke_ids, start=1):
            joke = catalog.execute(
                """SELECT j.canonical_text, g.key FROM jokes j
                   JOIN generations g ON g.id = j.canonical_generation_id
                   WHERE j.id=? AND j.event=?""",
                (joke_id, event),
            ).fetchone()
            if joke is None:
                raise ValueError(f"No joke {joke_id} in {event}.")
            members = [r[0] for r in catalog.execute(
                "SELECT key FROM generations WHERE joke_id=? ORDER BY id", (joke_id,))]
            conn.execute(
                """INSERT INTO batch_jokes (batch_id, position, joke_id, joke_key, member_keys, shown_text)
                   VALUES (?,?,?,?,?,?)""",
                (batch_id, position, joke_id, joke[1], json.dumps(members), joke[0]),
            )
    return batch_id


def current_joke_id(catalog: sqlite3.Connection, event: str, row: sqlite3.Row) -> int | None:
    """Today's joke for a batch_jokes row: via the wording shown, else any other member.

    None if all of them have since been excluded or moved out of the event's pool.
    """
    for key in [row["joke_key"], *json.loads(row["member_keys"])]:
        found = catalog.execute(
            "SELECT joke_id FROM generations WHERE key=? AND rate_event=? AND joke_id IS NOT NULL", (key, event)
        ).fetchone()
        if found:
            return found[0]
    return None
