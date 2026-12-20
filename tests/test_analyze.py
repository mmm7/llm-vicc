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


def test_humans_are_joined_through_any_generation_key():
    conn = sqlite3.connect(":memory:")
    conn.executescript("""
        CREATE TABLE batches (id INTEGER PRIMARY KEY, alias, event, submitted_at);
        CREATE TABLE batch_jokes (batch_id, position, joke_id, joke_key, member_keys, shown_text, rank, laughed);
        INSERT INTO batches VALUES (1,'Otter','e','t'), (2,'Fox','e',NULL);
        INSERT INTO batch_jokes VALUES
          (1,1,1,'old-a','["old-a","a"]','x',2,0), (1,2,2,'b','["b"]','x',1,1), (1,3,3,'gone','["gone"]','x',3,0),
          (2,1,1,'a','["a"]','x',1,1);""")
    index = {"a": "A", "old-a": "A", "b": "B"}  # 'gone' was excluded from the catalog since
    human, laughs = analyze.human_rankings(conn, "e", index)
    assert human == [("Otter", ["B", "A"])]  # the open batch and the missing joke are left out
    assert laughs == {"B": [1, 1], "A": [0, 1]}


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
