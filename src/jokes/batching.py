"""Which jokes does a friend get next? Pure logic on jokes.db and rating.db."""

from __future__ import annotations

import random
import sqlite3
from collections import Counter

from jokes.rating import assign_batch, current_joke_id

MIN_BATCH = 3  # fewer jokes than this carry almost no ranking information
POPULARITY_EXPONENT = 0.5  # priority ~ generations ** this
DIVERSITY_LAMBDA = 2.0  # penalty per model shared with the jokes already picked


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


def progress(
    conn: sqlite3.Connection,
    catalog: sqlite3.Connection,
    alias: str,
    event: str,
    max_share: float,
    batch_size: int,
) -> tuple[int, int]:
    """(batches the friend has been given, batches they will have been given in total).

    Plays `available` forward: batch sizes depend only on counts, so the total is exact
    unless the catalog changes meanwhile.
    """
    pool = {r[0] for r in catalog.execute("SELECT id FROM jokes WHERE event=?", (event,))}
    seen = len(shown_jokes(conn, catalog, alias, event) & pool)
    left = len(pool) - seen
    given = conn.execute("SELECT COUNT(*) FROM batches WHERE alias=? AND event=?", (alias, event)).fetchone()[0]
    total = given
    while True:
        size = next_size(left, batch_size)
        if size < MIN_BATCH or seen >= max_share * len(pool):
            return given, total
        total += 1
        seen += size
        left -= size


def times_assigned(conn: sqlite3.Connection, catalog: sqlite3.Connection, event: str) -> Counter[int]:
    """How often each joke was handed to anyone: submitted ratings plus open batches."""
    rows = conn.execute(
        "SELECT bj.* FROM batch_jokes bj JOIN batches b ON b.id = bj.batch_id WHERE b.event=?", (event,)
    )
    return Counter(j for j in (current_joke_id(catalog, event, r) for r in rows) if j is not None)


def pick(
    candidates: list[int],
    size: int,
    models: dict[int, list[str]],
    assigned: Counter[int],
    rng: random.Random,
) -> list[int]:
    """Weighted random draw without replacement, in shuffled (display) order.

    `models[j]` has one entry per generation of joke j. Priority is
    generations ** exponent / (times assigned + 1); each draw is then damped by
    1 / (1 + lambda * models shared with the jokes already picked).
    """
    left = list(candidates)
    picked: list[int] = []
    used: set[str] = set()
    while left and len(picked) < size:
        weights = [
            len(models[j]) ** POPULARITY_EXPONENT
            / (assigned[j] + 1)
            / (1 + DIVERSITY_LAMBDA * len(used & set(models[j])))
            for j in left
        ]
        (joke,) = rng.choices(left, weights)
        left.remove(joke)
        picked.append(joke)
        used |= set(models[joke])
    rng.shuffle(picked)
    return picked


def open_batch(conn: sqlite3.Connection, alias: str, event: str) -> int | None:
    row = conn.execute(
        "SELECT id FROM batches WHERE alias=? AND event=? AND submitted_at IS NULL", (alias, event)
    ).fetchone()
    return row[0] if row else None


def next_batch(
    conn: sqlite3.Connection,
    catalog: sqlite3.Connection,
    alias: str,
    event: str,
    max_share: float,
    batch_size: int,
    rng: random.Random | None = None,
) -> int | None:
    """The friend's open batch, else a newly saved one. None = they are done."""
    existing = open_batch(conn, alias, event)
    if existing is not None:
        return existing
    unseen, size = available(conn, catalog, alias, event, max_share, batch_size)
    if not size:
        return None
    models: dict[int, list[str]] = {}
    for joke_id, model in catalog.execute(
        "SELECT joke_id, model FROM generations WHERE joke_id IS NOT NULL AND rate_event=?", (event,)
    ):
        models.setdefault(joke_id, []).append(model)
    chosen = pick(unseen, size, models, times_assigned(conn, catalog, event), rng or random.Random())
    try:
        return assign_batch(conn, catalog, alias, event, chosen)
    except sqlite3.IntegrityError:
        # a double click: another request saved this friend's batch in the meantime
        existing = open_batch(conn, alias, event)
        if existing is None:
            raise
        return existing
