import json
import random
from collections import Counter
from pathlib import Path

import pytest

from jokes import annotations, batching, db, rating, simulate
from jokes.config import Event

N = 23


@pytest.fixture
def world(tmp_path, monkeypatch):
    """N distinct jokes (ids 1..N) in one event, and an empty rating.db."""
    decisions = {"generations": {}, "groups": []}
    log = {
        f"ev/m{i}/0": [{"line": i, "ordinal": 1, "event": "ev", "language": "en",
                        "model": f"m{i}", "response": f"Joke number {i}."}]
        for i in range(1, N + 1)
    }
    monkeypatch.setattr(annotations, "load", lambda *a: decisions)
    monkeypatch.setattr(db, "load_log", lambda: log)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "jokes.db")
    monkeypatch.setattr(db, "DATA_DIR", tmp_path)
    catalog = db.connect()
    db.rebuild(catalog)
    return catalog, rating.connect(tmp_path / "rating.db"), decisions


def take_all(world, share, alias="Otter"):
    """Request batches until done, always taking the first unseen jokes. Returns batch sizes."""
    catalog, conn, _ = world
    sizes = []
    while True:
        unseen, size = batching.available(conn, catalog, alias, "ev", share, 5)
        if not size:
            return sizes
        batch = rating.assign_batch(conn, catalog, alias, "ev", unseen[:size])
        assert rating.submit_batch(conn, alias, "ev", batch, unseen[:size], set())
        sizes.append(size)


@pytest.mark.parametrize("share, sizes", [
    (0.5, [5, 5, 5]),        # cap 11.5: at 10 shown a full batch is still due
    (0.6, [5, 5, 5]),        # cap 13.8
    (1.0, [5, 5, 5, 4, 4]),  # the last 8 are split in half
    (0.2, [5]),              # cap 4.6
])
def test_cap_is_a_threshold(world, share, sizes):
    assert take_all(world, share) == sizes


@pytest.mark.parametrize("left, sizes", [
    (3, [3]), (5, [5]), (6, [3, 3]), (7, [4, 3]), (8, [4, 4]), (9, [5, 4]), (10, [5, 5]), (11, [5, 3, 3]),
])
def test_remainders_are_split(left, sizes):
    got = []
    while left:
        got.append(batching.next_size(left, 5))
        left -= got[-1]
    assert got == sizes


def test_tiny_pool_gets_nothing(world):
    catalog, conn, decisions = world
    decisions["generations"] = {f"ev/m{i}/0#1": {"excluded": True} for i in range(3, N + 1)}  # 2 jokes
    db.rebuild(catalog)
    assert take_all(world, 1.0) == []


def test_last_batches_are_split(world):
    catalog, conn, decisions = world
    decisions["generations"] = {f"ev/m{i}/0#1": {"excluded": True} for i in (1, 2)}  # pool of 21
    db.rebuild(catalog)
    assert take_all(world, 1.0) == [5, 5, 5, 3, 3]  # the Dutch case


def test_friends_are_independent(world):
    assert take_all(world, 0.5, "Otter") == take_all(world, 0.5, "Fox")


def test_no_repeat_after_merge_or_exclusion(world):
    catalog, conn, decisions = world
    rating.assign_batch(conn, catalog, "Otter", "ev", [5, 6, 7])  # open batch counts too
    # shown 5 is merged into unseen 2, so joke 2 now *is* something Otter has seen
    decisions["groups"].append(["ev/m5/0#1", "ev/m2/0#1"])
    # shown 6 disappears entirely
    decisions["generations"]["ev/m6/0#1"] = {"excluded": True}
    db.rebuild(catalog)
    assert batching.shown_jokes(conn, catalog, "Otter", "ev") == {2, 7}
    unseen, _ = batching.available(conn, catalog, "Otter", "ev", 0.5, 5)
    assert not {2, 5, 6, 7} & set(unseen)


def jokes_in(conn, batch):
    return [r[0] for r in conn.execute("SELECT joke_id FROM batch_jokes WHERE batch_id=? ORDER BY position", (batch,))]


def submit(conn, batch):
    assert rating.submit_batch(conn, "Otter", "ev", batch, jokes_in(conn, batch), set())


def test_next_batch_until_done_without_repeats(world):
    catalog, conn, _ = world
    rng, seen = random.Random(1), []
    while (batch := batching.next_batch(conn, catalog, "Otter", "ev", 1.0, 5, rng)) is not None:
        assert batching.next_batch(conn, catalog, "Otter", "ev", 1.0, 5, rng) == batch  # reload
        seen += jokes_in(conn, batch)
        submit(conn, batch)
    assert sorted(seen) == list(range(1, N + 1))


def test_queued_jokes_count_so_friends_get_different_ones(world):
    catalog, conn, _ = world
    rng = random.Random(1)
    for alias in ("Otter", "Fox", "Owl", "Seal"):  # nobody submits
        batching.next_batch(conn, catalog, alias, "ev", 1.0, 5, rng)
    counts = batching.times_assigned(conn, catalog, "ev")
    assert sum(counts.values()) == 20
    assert len(counts) > 14  # a penalty, not a ban: a few overlaps are expected


def share_of_draws(models, assigned, joke, size=1, given=None):
    rng, hits, n = random.Random(0), 0, 0
    while n < 4000:
        got = batching.pick(sorted(models), size, models, Counter(assigned), rng)
        if given is None or given in got:
            n += 1
            hits += joke in got
    return hits / n


def test_priority_prefers_less_rated_and_popular_jokes():
    models = {1: ["a"], 2: ["b"]}
    assert share_of_draws(models, {2: 3}, 1) == pytest.approx(0.8, abs=0.03)  # 1 : 1/4
    models = {1: ["a", "b", "c", "d"], 2: ["e"]}
    assert share_of_draws(models, {}, 1) == pytest.approx(2 / 3, abs=0.03)  # sqrt(4) : 1


def test_diversity_damps_shared_models():
    models = {1: ["a"], 2: ["a"], 3: ["b"]}
    # in two-joke batches containing joke 1, the same-model joke 2 comes less often than joke 3
    assert share_of_draws(models, {}, 2, size=2, given=1) < 0.47
    assert share_of_draws(models, {}, 3, size=2, given=1) > 0.53


def test_pick_is_reproducible_and_has_no_repeats():
    models = {i: ["m"] for i in range(10)}
    a = batching.pick(list(range(10)), 5, models, Counter(), random.Random(7))
    assert a == batching.pick(list(range(10)), 5, models, Counter(), random.Random(7))
    assert len(set(a)) == 5


def ratings(conn):
    return [tuple(r) for r in conn.execute("SELECT joke_id, rank, laughed FROM batch_jokes ORDER BY joke_id")]


def log_lines(conn):
    path = Path(conn.execute("PRAGMA database_list").fetchone()["file"]).with_name("ratings.jsonl")
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def test_submit_stores_ranks_laughs_and_logs(world):
    catalog, conn, _ = world
    batch = rating.assign_batch(conn, catalog, "Otter", "ev", [1, 2, 3])
    assert rating.submit_batch(conn, "Otter", "ev", batch, [3, 1, 2], {3})
    assert ratings(conn) == [(1, 2, 0), (2, 3, 0), (3, 1, 1)]
    assert batching.open_batch(conn, "Otter", "ev") is None
    (record,) = log_lines(conn)
    assert record["alias"] == "Otter" and record["submitted_at"]
    assert [j["joke_id"] for j in record["ranking"]] == [3, 1, 2]
    assert record["ranking"][0]["shown_text"] == "Joke number 3."


def test_second_submit_changes_nothing(world):
    catalog, conn, _ = world
    batch = rating.assign_batch(conn, catalog, "Otter", "ev", [1, 2, 3])
    rating.submit_batch(conn, "Otter", "ev", batch, [1, 2, 3], set())
    before = ratings(conn)
    assert rating.submit_batch(conn, "Otter", "ev", batch, [3, 2, 1], {1}) is False
    assert ratings(conn) == before
    assert len(log_lines(conn)) == 1


@pytest.mark.parametrize("alias, event, ranking, laughed", [
    ("Otter", "ev", [1, 2], set()),           # partial
    ("Otter", "ev", [1, 2, 3, 4], set()),     # extra joke
    ("Otter", "ev", [1, 2, 4], set()),        # wrong joke
    ("Otter", "ev", [1, 1, 2, 3], set()),     # repeated
    ("Otter", "ev", [1, 2, 3], {4}),          # laugh outside the batch
    ("Fox", "ev", [1, 2, 3], set()),          # someone else's batch
    ("Otter", "other", [1, 2, 3], set()),     # wrong event
])
def test_bad_submissions_are_rejected(world, alias, event, ranking, laughed):
    catalog, conn, _ = world
    batch = rating.assign_batch(conn, catalog, "Otter", "ev", [1, 2, 3])
    with pytest.raises(ValueError):
        rating.submit_batch(conn, alias, event, batch, ranking, laughed)
    assert ratings(conn) == [(1, None, None), (2, None, None), (3, None, None)]
    assert batching.open_batch(conn, "Otter", "ev") == batch
    assert log_lines(conn) == []


def test_simulation_rates_everything_and_writes_nothing(world, tmp_path):
    catalog, _, _ = world
    event = Event("ev", "en", "", "", 1.0, [], 1, 1)
    before = sorted(p.name for p in tmp_path.iterdir())
    result = simulate.run_once(catalog, event, raters=3, batch_size=5, seed=1, casual=False)
    assert (result["jokes"], result["min"], result["max"]) == (N, 3, 3)
    assert sorted(p.name for p in tmp_path.iterdir()) == before
