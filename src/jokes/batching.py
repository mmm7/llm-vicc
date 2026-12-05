"""Which jokes does a friend get next? Pure logic on jokes.db and rating.db."""

from __future__ import annotations

import sqlite3

from jokes.rating import current_joke_id

MIN_BATCH = 3  # fewer jokes than this carry almost no ranking information


def shown_jokes(conn: sqlite3.Connection, catalog: sqlite3.Connection, alias: str, event: str) -> set[int]:
    """Today's ids of the jokes this friend has been assigned, submitted or not.

    Followed through the stored keys, so merges and exclusions don't bring a joke back.
    """
    rows = conn.execute(
        """SELECT bj.* FROM batch_jokes bj JOIN batches b ON b.id = bj.batch_id
           WHERE b.alias=? AND b.event=?""",
        (alias, event),
    )
    return {j for j in (current_joke_id(catalog, event, r) for r in rows) if j is not None}


def next_size(left: int, batch_size: int) -> int:
    if left <= batch_size:
        return left
    if left < 2 * batch_size:
        return (left + 1) // 2
    return batch_size


def available(
    conn: sqlite3.Connection,
    catalog: sqlite3.Connection,
    alias: str,
    event: str,
    max_share: float,
    batch_size: int,
) -> tuple[list[int], int]:
    """(joke ids the friend may still get, size of the next batch). Size 0 = done.

    When fewer than two batches' worth are left, they are split in half (6 -> 3 + 3), so
    nobody is left with a remainder too small to rank.

    The cap is a threshold: below `max_share` of the pool a friend gets a full batch,
    even if that passes it.
    """
    pool = [r[0] for r in catalog.execute("SELECT id FROM jokes WHERE event=? ORDER BY id", (event,))]
    shown = shown_jokes(conn, catalog, alias, event)
    unseen = [j for j in pool if j not in shown]
    size = next_size(len(unseen), batch_size)
    if size < MIN_BATCH or len(shown & set(pool)) >= max_share * len(pool):
        return unseen, 0
    return unseen, size
