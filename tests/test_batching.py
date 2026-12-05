import pytest

from jokes import annotations, batching, db, rating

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
        conn.execute("UPDATE batches SET submitted_at='now' WHERE id=?", (batch,))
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
