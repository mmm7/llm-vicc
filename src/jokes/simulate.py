"""Simulated friends: how evenly does batching spread ratings over the real catalog?

Reads jokes.db read-only and keeps all rating data in memory; nothing is written.
"""

from __future__ import annotations

import random
import sqlite3
import statistics
from pathlib import Path

from jokes import batching, db, rating
from jokes.config import Event


def load_catalog() -> sqlite3.Connection:
    """An in-memory copy of jokes.db."""
    source = sqlite3.connect(f"file:{db.DB_PATH}?mode=ro", uri=True)
    memory = sqlite3.connect(":memory:")
    source.backup(memory)
    source.close()
    memory.row_factory = sqlite3.Row
    return memory


def run_once(
    catalog: sqlite3.Connection, event: Event, raters: int, batch_size: int, seed: int, casual: bool
) -> dict[str, float]:
    """One rating period. Friends take turns in random order.

    `casual`: each friend stops after a random number of batches (at least 1) instead of
    going on until the cap, which is closer to real life.
    """
    rng = random.Random(seed)
    conn = rating.connect(Path(":memory:"))
    models: dict[int, list[str]] = {}
    for joke_id, model in catalog.execute(
        "SELECT joke_id, model FROM generations WHERE joke_id IS NOT NULL AND rate_event=?", (event.name,)
    ):
        models.setdefault(joke_id, []).append(model)

    most = len(models) // batch_size + 1
    wanted = {f"r{i}": rng.randint(1, most) if casual else most + 1 for i in range(raters)}
    done = dict.fromkeys(wanted, 0)
    batches: list[list[int]] = []
    active = list(wanted)
    while active:
        alias = rng.choice(active)
        batch = batching.next_batch(
            conn, catalog, alias, event.name, event.max_share_per_friend, batch_size, rng
        )
        if batch is None:
            active.remove(alias)
            continue
        jokes = [r[0] for r in conn.execute("SELECT joke_id FROM batch_jokes WHERE batch_id=?", (batch,))]
        rating.submit_batch(conn, alias, event.name, batch, jokes, set())
        batches.append(jokes)
        done[alias] += 1
        if done[alias] >= wanted[alias]:
            active.remove(alias)
    conn.close()

    counts = {j: 0 for j in models}
    for jokes in batches:
        for j in jokes:
            counts[j] += 1
    popular = [counts[j] for j in models if len(models[j]) >= 4]
    single = [counts[j] for j in models if len(models[j]) == 1]
    clashes = [
        any(set(models[a]) & set(models[b]) for i, a in enumerate(jokes) for b in jokes[i + 1:])
        for jokes in batches
    ]
    return {
        "jokes": len(models),
        "batches": len(batches) / raters,
        "mean": statistics.mean(counts.values()),
        "min": min(counts.values()),
        "max": max(counts.values()),
        "unrated": sum(not c for c in counts.values()),
        "popular": statistics.mean(popular) / statistics.mean(single) if popular and single else float("nan"),
        "clash": 100 * sum(clashes) / len(clashes),
    }


def simulate(
    catalog: sqlite3.Connection, event: Event, raters: int, batch_size: int, runs: int, casual: bool
) -> dict[str, float]:
    """Averages over `runs` seeds."""
    results = [run_once(catalog, event, raters, batch_size, seed, casual) for seed in range(runs)]
    return {k: statistics.mean(r[k] for r in results) for k in results[0]}
