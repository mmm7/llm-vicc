import json
import random
import sqlite3

import pytest

from jokes import analyze, judge, rating


def test_pl_recovers_the_order_and_is_scaled():
    rng, items = random.Random(0), list("abcdef")
    true = dict(zip(items, [8, 5, 3, 2, 1.5, 1]))
    rankings = []
    for _ in range(400):  # draw orders from the model itself
        left, order = items[:], []
        while left:
            pick = rng.choices(left, [true[x] for x in left])[0]
            order.append(pick)
            left.remove(pick)
        rankings.append(order)
    s = analyze.fit_pl(rankings, items)
    assert sorted(items, key=lambda x: -s[x]) == items
    assert s["a"] / s["f"] == pytest.approx(8, rel=0.35)
    assert sum(map(__import__("math").log, s.values())) == pytest.approx(0, abs=1e-6)


def test_pl_survives_a_joke_that_never_wins():
    s = analyze.fit_pl([list("abc")] * 5, list("abc"))
    assert all(0 < v < float("inf") for v in s.values()) and s["a"] > s["b"] > s["c"]


def test_spearman_and_ties():
    assert analyze.spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1)
    assert analyze.spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1)
    assert analyze.spearman([1, 1, 2, 2], [1, 2, 3, 4]) == pytest.approx(0.8944, abs=1e-3)
    assert analyze.spearman_brown(0.6) == pytest.approx(0.75)


def ratings_db(tmp_path):
    """A small rating database: two friends, one with two batches and one still open."""
    conn = rating.connect(tmp_path / "r.db")
    conn.executescript("""
        INSERT INTO friends VALUES ('SECRET-TOKEN-1','Otter','e'), ('SECRET-TOKEN-2','Fox','e'), ('SECRET-TOKEN-3','Mole','e');
        INSERT INTO batches (id, alias, event, assigned_at, submitted_at) VALUES
          (1,'Otter','e','2026-12-01T20:00:00Z','2026-12-01T20:01:30Z'),
          (2,'Fox','e','2026-12-02T08:00:00Z',NULL),
          (3,'Otter','e','2026-12-03T09:00:00Z','2026-12-03T09:00:20Z'),
          (4,'Otter','other','2026-12-03T09:00:00Z','2026-12-03T09:00:20Z');
        INSERT INTO batch_jokes VALUES
          (1,1,1,'old-a','["old-a","a"]','x',2,0), (1,2,2,'b','["b"]','x',1,1), (1,3,3,'gone','["gone"]','x',3,0),
          (2,1,1,'a','["a"]','x',1,1),
          (3,1,1,'a','["a"]','x',1,NULL), (3,2,2,'b','["b"]','x',2,1),
          (4,1,1,'a','["a"]','x',1,1);""")
    conn.commit()
    return conn


def test_humans_are_joined_through_any_generation_key(tmp_path):
    index = {"a": "A", "old-a": "A", "b": "B"}  # 'gone' was excluded from the catalog since
    human, laughs = analyze.human_rankings(ratings_db(tmp_path), "e", index)
    assert sorted(human) == [("Otter", ["A", "B"]), ("Otter", ["B", "A"])]  # the open batch is left out
    assert laughs == {"B": [2, 2], "A": [0, 2]}


def test_public_rows_have_no_tokens_clock_times_or_open_batches(tmp_path):
    conn = ratings_db(tmp_path)
    rows = rating.public_rows(conn, ("e",))
    assert [(r["alias"], r["batch_no"], r["position"], r["rank"], r["laughed"], r["seconds"]) for r in rows] == [
        ("Otter", 1, 1, 2, 0, 90), ("Otter", 1, 2, 1, 1, 90), ("Otter", 1, 3, 3, 0, 90),
        ("Otter", 2, 1, 1, 0, 20), ("Otter", 2, 2, 2, 1, 20)]  # a NULL laughed is 0; Fox never submitted; 'other' is not asked for
    assert rows[0]["member_keys"] == "old-a|a"
    out = tmp_path / "ratings.csv"
    rating.write_public_csv(rows, out)
    text = out.read_text(encoding="utf-8")
    assert text.splitlines()[0] == ",".join(rating.PUBLIC_COLUMNS)
    assert "SECRET" not in text and "token" not in text and "2026-12" not in text and "Fox" not in text and "Mole" not in text


def test_the_csv_gives_the_same_analysis_as_the_database(tmp_path):
    conn = ratings_db(tmp_path)
    out = tmp_path / "ratings.csv"
    rating.write_public_csv(rating.public_rows(conn, ("e",)), out)
    assert rating.read_public_csv(out) == rating.public_rows(conn, ("e",))
    index = {"a": "A", "old-a": "A", "b": "B"}
    from_db = analyze.human_rankings(conn, "e", index)
    assert analyze.human_rankings(out, "e", index) == from_db
    assert analyze.human_rankings(str(out), "e", index) == from_db


def test_export_ratings_command(tmp_path):
    from typer.testing import CliRunner

    from jokes import cli

    ratings_db(tmp_path).close()
    out = tmp_path / "out.csv"
    result = CliRunner().invoke(cli.app, ["export-ratings", "-e", "e", "--ratings", str(tmp_path / "r.db"), "--out", str(out)])
    assert result.exit_code == 0 and "5 ranked jokes from 1 friends" in result.output
    assert len(out.read_text(encoding="utf-8").splitlines()) == 6
    assert CliRunner().invoke(cli.app, ["export-ratings", "--ratings", str(tmp_path / "none.db")]).exit_code != 0


def test_judge_rankings_skip_stale_and_unreadable():
    batches = [["a", "b"], ["c", "d"]]
    design = {"e": {"batches": batches}}
    good = {"judge": "m", "event": "e", "batch": 0, "rep": 0, "batch_hash": judge.batch_hash(batches[0]), "ranking": ["b", "a"]}
    stale = {**good, "batch": 1, "batch_hash": "other"}
    failed = {**good, "batch": 1, "batch_hash": judge.batch_hash(batches[1]), "ranking": None}
    assert analyze.judge_rankings(design, [good, stale, failed], "e") == {"m": [["b", "a"]]}
    assert analyze.judge_rankings(design, [good, {**failed, "batch": 1, "ranking": ["d", "c"]}], "e")["m"] == [["b", "a"], ["d", "c"]]


def _rec(judge_name, batch, rep, order, ranking):
    return {"judge": judge_name, "event": "e", "batch": batch, "rep": rep, "order": order, "ranking": ranking,
            "batch_hash": "h", "error": None, "laughed": []}


def test_self_agreement_and_position_bias():
    o = list("abcde")
    log = [
        _rec("m", 0, 0, o, list("abcde")), _rec("m", 0, 1, o, list("abcde")),   # tau +1
        _rec("m", 1, 0, o, list("abcde")), _rec("m", 1, 1, o, list("edcba")),   # tau -1
        _rec("one", 0, 0, o, list("abcde")),
    ]
    assert analyze.self_agreement(log, "m", "e") == pytest.approx(0.0)
    assert analyze.self_agreement(log, "one", "e") != analyze.self_agreement(log, "one", "e")  # nan: one pass
    biased = [_rec("b", i, 0, o, ["c"] + [x for x in o if x != "c"]) for i in range(4)]
    assert analyze.position_bias(biased, "b", "e") == (3, 1.0)
    spread = [_rec("s", i, 0, o, [o[i % 5]] + [x for x in o if x != o[i % 5]]) for i in range(5)]
    assert analyze.position_bias(spread, "s", "e")[1] == pytest.approx(0.2)


def test_warm_start_gives_the_same_fit():
    rankings = [list("abcd"), list("bacd"), list("abdc"), list("cabd")] * 3
    cold = analyze.fit_pl(rankings, list("abcd"))
    warm = analyze.fit_pl(rankings, list("abcd"), start={"a": 3.0, "b": 1.0, "c": 0.5, "d": 0.2})
    assert all(warm[x] == pytest.approx(cold[x], rel=1e-4) for x in "abcd")


def test_render_flags_a_biased_judge():
    j = {"judge": "aya", "per_joke": 20, "rho": 0.1, "lo": 0.0, "hi": 0.2, "rho_better_half": 0.0, "top5": 1,
         "top10": 3, "self_tau": 0.5, "bias_pos": 3, "bias_share": 0.62}
    r = {"event": "xmas-en", "jokes": 33, "friends": 23, "human_batches": 90, "human_per_joke": 14, "split_half": 0.75,
         "reliability": 0.86, "judges": [j, {**j, "judge": "gem", "rho": 0.8, "bias_share": 0.2}]}
    text = analyze.render(r)
    assert "rho of only about 0.93" in text and "62% at #3 !" in text and "20% at #3" in text and text.index("gem") < text.index("aya")
    md = analyze.render(r, markdown=True)
    assert md.startswith("**xmas-en") and "| `gem` |" in md
