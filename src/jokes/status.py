"""How the rating is going, per event: who has started, who is stuck, which jokes lack ratings.

Read-only. Uses the same functions as the site, so "done" means what the site means by it.
"""

from __future__ import annotations

import sqlite3
import statistics
from collections import Counter

from jokes import batching
from jokes.config import Event
from jokes.rating import current_joke_id

FEW = 3  # a joke with fewer submitted rankings than this is reported as thin


def _counts(
    conn: sqlite3.Connection, catalog: sqlite3.Connection, event: str, submitted: bool, laughed: bool = False
) -> Counter[int]:
    """Rankings per joke today (follows merges and exclusions): submitted, or still in open batches.

    With `laughed`, only the rankings where "made me laugh" was ticked.
    """
    test = "IS NOT NULL" if submitted else "IS NULL"
    only = "AND bj.laughed = 1" if laughed else ""
    rows = conn.execute(
        f"""SELECT bj.* FROM batch_jokes bj JOIN batches b ON b.id = bj.batch_id
            WHERE b.event=? AND b.submitted_at {test} {only}""",
        (event,),
    )
    return Counter(j for j in (current_joke_id(catalog, event, r) for r in rows) if j is not None)


def event_status(
    conn: sqlite3.Connection, catalog: sqlite3.Connection, ev: Event, closed: bool, batch_size: int
) -> dict:
    pool = [r[0] for r in catalog.execute("SELECT id FROM jokes WHERE event=? ORDER BY id", (ev.name,))]
    ranked = _counts(conn, catalog, ev.name, submitted=True)
    in_open = _counts(conn, catalog, ev.name, submitted=False)
    per_joke = [ranked[j] for j in pool]
    laughed = _counts(conn, catalog, ev.name, submitted=True, laughed=True)

    linked = {r["alias"] for r in conn.execute("SELECT alias FROM friends WHERE event=?", (ev.name,))}
    had_batches = {r["alias"] for r in conn.execute("SELECT DISTINCT alias FROM batches WHERE event=?", (ev.name,))}
    friends = []
    for alias in sorted(linked | had_batches):
        done_batches, last = conn.execute(
            "SELECT COUNT(*), MAX(submitted_at) FROM batches WHERE alias=? AND event=? AND submitted_at IS NOT NULL",
            (alias, ev.name),
        ).fetchone()
        opened = conn.execute(
            "SELECT assigned_at FROM batches WHERE alias=? AND event=? AND submitted_at IS NULL", (alias, ev.name)
        ).fetchone()
        seen = batching.shown_jokes(conn, catalog, alias, ev.name) & set(pool)
        _, size = batching.available(conn, catalog, alias, ev.name, ev.max_share_per_friend, batch_size)
        if alias not in linked:
            state = "revoked"
        elif opened:
            state = "rating"
        elif not had_batches & {alias}:
            state = "not started"
        elif size == 0:
            state = "done"
        else:
            state = "paused"
        friends.append({
            "alias": alias, "state": state, "batches": done_batches, "seen": len(seen),
            "share": len(seen) / len(pool) if pool else 0.0, "last": last, "open_since": opened[0] if opened else None,
        })
    states = Counter(f["state"] for f in friends)
    return {
        "event": ev.name, "closed": closed, "pool": len(pool), "cap": ev.max_share_per_friend,
        "friends": friends, "states": states,
        "submitted": sum(f["batches"] for f in friends), "open": sum(1 for f in friends if f["open_since"]),
        "min": min(per_joke, default=0), "median": statistics.median(per_joke) if per_joke else 0,
        "max": max(per_joke, default=0),
        "unrated": sum(1 for n in per_joke if n == 0), "thin": sum(1 for n in per_joke if n < FEW),
        "laughs": sum(laughed[j] for j in pool), "funny": sum(1 for j in pool if laughed[j]),
        "jokes": [(j, ranked[j], in_open[j]) for j in pool],
    }
