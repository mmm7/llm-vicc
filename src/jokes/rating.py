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
LOG_NAME = "ratings.jsonl"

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

-- An event listed here is closed: its links show a closing page and accept nothing.
CREATE TABLE IF NOT EXISTS closed_events (
    event     TEXT PRIMARY KEY,
    closed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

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


PUBLIC_CSV = DATA_DIR / "human_ratings.csv"
PUBLIC_COLUMNS = ["event", "alias", "batch_no", "position", "joke_key", "member_keys", "rank", "laughed", "seconds"]
PUBLIC_EVENTS = ("xmas-en", "xmas-hu", "xmas-de")


def public_rows(conn: sqlite3.Connection, events: tuple[str, ...] = PUBLIC_EVENTS) -> list[dict]:
    """Every ranked joke of every submitted batch, with nothing that identifies a friend beyond the alias.

    No tokens, no clock times (only how many seconds the batch took), and no friend who submitted
    nothing. `batch_no` counts a friend's submitted batches in an event from 1.
    """
    marks = ",".join("?" * len(events))
    rows = conn.execute(
        f"""WITH done AS (
              SELECT id, event, alias, CAST(strftime('%s', submitted_at) AS INTEGER) - CAST(strftime('%s', assigned_at) AS INTEGER) AS seconds,
                     ROW_NUMBER() OVER (PARTITION BY event, alias ORDER BY id) AS batch_no
              FROM batches WHERE submitted_at IS NOT NULL AND event IN ({marks}))
            SELECT d.event, d.alias, d.batch_no, j.position, j.joke_key, j.member_keys, j.rank, COALESCE(j.laughed, 0) AS laughed, d.seconds
            FROM done d JOIN batch_jokes j ON j.batch_id = d.id WHERE j.rank IS NOT NULL
            ORDER BY d.event, d.alias, d.batch_no, j.position""",
        events,
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["member_keys"] = "|".join(json.loads(d["member_keys"]))
        out.append(d)
    return out


def write_public_csv(rows: list[dict], path: Path) -> None:
    import csv

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=PUBLIC_COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def read_public_csv(path: Path) -> list[dict]:
    import csv

    with Path(path).open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for k in ("batch_no", "position", "rank", "laughed", "seconds"):
            r[k] = int(r[k])
    return rows


def is_closed(conn: sqlite3.Connection, event: str) -> bool:
    return conn.execute("SELECT 1 FROM closed_events WHERE event=?", (event,)).fetchone() is not None


def set_closed(conn: sqlite3.Connection, event: str, closed: bool) -> None:
    with conn:
        if closed:
            conn.execute("INSERT OR IGNORE INTO closed_events (event) VALUES (?)", (event,))
        else:
            conn.execute("DELETE FROM closed_events WHERE event=?", (event,))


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


def submit_batch(
    conn: sqlite3.Connection, alias: str, event: str, batch_id: int, ranking: list[int], laughed: set[int]
) -> bool:
    """Store a friend's ranking (joke ids as assigned, funniest first) and laugh flags.

    False if the batch was already submitted (a re-post changes nothing). ValueError if the
    batch isn't this friend's, or the ranking isn't exactly its jokes.
    Each accepted submission is also appended to ratings.jsonl next to the database.
    """
    with conn:
        batch = conn.execute(
            "SELECT * FROM batches WHERE id=? AND alias=? AND event=?", (batch_id, alias, event)
        ).fetchone()
        if batch is None:
            raise ValueError(f"{alias} has no batch {batch_id} in {event}.")
        if batch["submitted_at"] is not None:
            return False
        jokes = {r["joke_id"]: r for r in conn.execute("SELECT * FROM batch_jokes WHERE batch_id=?", (batch_id,))}
        if sorted(ranking) != sorted(jokes):
            raise ValueError(f"The ranking must list each of the jokes {sorted(jokes)} exactly once.")
        if not set(laughed) <= set(jokes):
            raise ValueError("Laugh flag on a joke that is not in the batch.")
        # the WHERE makes a concurrent double submit lose here instead of overwriting
        claimed = conn.execute(
            """UPDATE batches SET submitted_at=strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
               WHERE id=? AND submitted_at IS NULL""",
            (batch_id,),
        )
        if not claimed.rowcount:
            return False
        for rank, joke_id in enumerate(ranking, start=1):
            conn.execute(
                "UPDATE batch_jokes SET rank=?, laughed=? WHERE batch_id=? AND joke_id=?",
                (rank, int(joke_id in laughed), batch_id, joke_id),
            )
    _log_submission(conn, batch_id)
    return True


def _log_submission(conn: sqlite3.Connection, batch_id: int) -> None:
    """A self-contained second copy of one submission, in case rating.db is lost or damaged."""
    db_file = conn.execute("PRAGMA database_list").fetchone()["file"]
    if not db_file:  # in-memory database (simulations)
        return
    record = dict(conn.execute("SELECT * FROM batches WHERE id=?", (batch_id,)).fetchone())
    record["ranking"] = [
        {**dict(r), "member_keys": json.loads(r["member_keys"])}
        for r in conn.execute("SELECT * FROM batch_jokes WHERE batch_id=? ORDER BY rank", (batch_id,))
    ]
    with Path(db_file).with_name(LOG_NAME).open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def backup(conn: sqlite3.Connection, keep: int | None = None) -> Path:
    """A consistent copy of rating.db (safe while the site is running) and of ratings.jsonl.

    Goes to a `backups` folder next to the database. All copies are kept, unless `keep` says to
    keep only the newest that many.
    """
    import datetime
    import shutil

    if keep is not None and keep < 1:
        raise ValueError("keep must be at least 1, or None to keep everything")
    db_file = Path(conn.execute("PRAGMA database_list").fetchone()["file"])
    folder = db_file.parent / "backups"
    folder.mkdir(exist_ok=True)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = folder / f"rating-{stamp}.db"
    copy = sqlite3.connect(target)
    with copy:
        conn.backup(copy)
    copy.close()
    log = db_file.with_name(LOG_NAME)
    if log.exists():
        shutil.copy2(log, folder / f"ratings-{stamp}.jsonl")
    if keep is not None:
        for pattern in ("rating-*.db", "ratings-*.jsonl"):
            for old in sorted(folder.glob(pattern))[: max(0, len(list(folder.glob(pattern))) - keep)]:
                old.unlink()
    return target


def reset(conn: sqlite3.Connection, test_aliases: set[str], dry_run: bool = True) -> dict[str, int]:
    """Delete all batches and rankings, but only if they all belong to the given test friends.

    Returns the number of batches per alias. Raises ValueError, and deletes nothing, if anybody
    else has a batch. Also removes ratings.jsonl and backups/ next to the database.
    """
    import shutil

    per_alias = {r["alias"]: r["n"] for r in conn.execute("SELECT alias, COUNT(*) n FROM batches GROUP BY alias")}
    others = sorted(set(per_alias) - test_aliases)
    if others:
        raise ValueError(f"Refusing: {', '.join(others)} also has batches, which look real.")
    if not dry_run:
        with conn:
            conn.execute("DELETE FROM batch_jokes")
            conn.execute("DELETE FROM batches")
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name='sqlite_sequence'").fetchone():
                conn.execute("DELETE FROM sqlite_sequence WHERE name IN ('batches', 'batch_jokes')")
        db_file = Path(conn.execute("PRAGMA database_list").fetchone()["file"])
        db_file.with_name(LOG_NAME).unlink(missing_ok=True)
        shutil.rmtree(db_file.parent / "backups", ignore_errors=True)
    return per_alias
