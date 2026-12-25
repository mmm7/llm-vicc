import json
import math

import pytest
from typer.testing import CliRunner

from jokes import cli, judge, rating, results
from jokes.report import build


def design():
    jokes = {f"e/m{i}/0#1": {"text": f"joke {i}", "members": []} for i in range(6)}
    jokes["e/m0/0#1"]["members"] = ["e/m9/0#1"]  # told by two models
    return {"xmas-en": {"jokes": jokes}}


def rows():
    """Four friends, each ranking batches of the six jokes in the same order (m0 best), laughing at the top two."""
    out = []
    for f in range(4):
        for b in (1, 2):
            for pos, i in enumerate(range(6), 1):
                out.append({"event": "xmas-en", "alias": f"A{f}", "batch_no": b, "position": pos,
                            "joke_key": f"e/m{i}/0#1", "member_keys": "e/m9/0#1" if i == 0 else "",
                            "rank": i + 1, "laughed": 1 if i < 2 else 0, "seconds": 30})
    return out


def test_jokes_section_orders_by_the_friends_and_credits_every_writer():
    sec = results.jokes_section(design(), rows(), events=("xmas-en",))["xmas-en"]
    assert [r["key"] for r in sec["ranking"]] == [f"e/m{i}/0#1" for i in range(6)]
    assert sec["ranking"][0]["writers"] == ["m0", "m9"] and sec["top"][0] == "e/m0/0#1" and sec["bottom"][0] == "e/m5/0#1"
    assert (sec["friends"], sec["batches"], sec["jokes"]) == (4, 8, 6)
    top = sec["ranking"][0]
    assert (top["laughed"], top["shown"], top["laugh_rate"], top["appearances"]) == (8, 8, 1.0, 8)
    assert sec["ranking"][-1]["laugh_rate"] == 0.0 and sec["most_laughed"][0] in ("e/m0/0#1", "e/m1/0#1")


def test_results_file_has_a_header_and_round_trips(tmp_path):
    src = tmp_path / "ratings.csv"
    rating.write_public_csv(rows(), src)
    path = results.write("jokes", results.jokes_section(design(), src, events=("xmas-en",)), [src], tmp_path)
    data = results.read("jokes", tmp_path)
    assert path.name == "jokes.json" and data["meta"]["section"] == "jokes" and src.name in data["meta"]["inputs"]
    assert data["xmas-en"]["ranking"][0]["key"] == "e/m0/0#1"


def test_report_builds_from_the_results_files_alone(tmp_path):
    sec = results.jokes_section(design(), rows(), events=("xmas-en",))
    results.write("jokes", sec, [], tmp_path / "res")
    out = build.build(tmp_path / "out", results_dir=tmp_path / "res", pdf=False)
    html = (out / "index.html").read_text(encoding="utf-8")
    assert "The joke of the study" in html and "joke 0" in html and "English</h3>" in html
    assert (out / "figures" / "laughs_vs_rank.svg").stat().st_size > 1000 and (out / "report.css").exists()


def test_byline_shortens_long_lists():
    assert build._byline(["a", "b", "c"]) == "a, b, c"
    assert build._byline(list("abcdef")) == "a, b and 4 more"


def test_results_jokes_command_writes_into_results(tmp_path, monkeypatch):
    monkeypatch.setattr(results, "RESULTS_DIR", tmp_path / "res")
    src = tmp_path / "ratings.csv"
    rating.write_public_csv(rows(), src)
    monkeypatch.setattr(results.judge, "load_design", design)
    monkeypatch.setattr(results, "EVENTS", ("xmas-en",))
    monkeypatch.setattr(results.jokes_section, "__defaults__", (("xmas-en",),))
    res = CliRunner().invoke(cli.app, ["results", "jokes", "--ratings", str(src)])
    assert res.exit_code == 0, res.output
    assert json.loads((tmp_path / "res" / "jokes.json").read_text(encoding="utf-8"))["xmas-en"]["jokes"] == 6


def test_a_winner_with_stray_kannada_gets_a_note(tmp_path):
    d = design()
    d["xmas-en"]["jokes"]["e/m0/0#1"]["text"] = "very tiszteletud\u0cb0\u0cb5\u0cbe\u0c97\u0cbf says"
    results.write("jokes", results.jokes_section(d, rows(), events=("xmas-en",)), [], tmp_path / "res")
    html = (build.build(tmp_path / "out", results_dir=tmp_path / "res", pdf=False) / "index.html").read_text(encoding="utf-8")
    assert "A note on the strange letters" in html and "all 8 friends who saw it ranked it first" in html
    results.write("jokes", results.jokes_section(design(), rows(), events=("xmas-en",)), [], tmp_path / "res")
    html = (build.build(tmp_path / "out", results_dir=tmp_path / "res", pdf=False) / "index.html").read_text(encoding="utf-8")
    assert "A note on the strange letters" not in html


def many(n=12):
    """Two languages of n jokes each, ranked the same way by every friend; only German has a Kannada glitch."""
    d, r = {}, []
    for ev in ("xmas-en", "xmas-de"):
        d[ev] = {"jokes": {f"{ev}/m{i}/0#1": {"text": f"{ev} joke {i}" + ("\u0cb0\u0cb5\u0cbe\u0c97\u0cbf" if ev == "xmas-de" and i == 2 else ""), "members": []} for i in range(n)}}
        for f in range(3):
            for b in (1, 2, 3):
                for pos, i in enumerate(range(b * 2, b * 2 + 5)):  # overlapping slices keep every joke in some batch
                    i %= n
                    r.append({"event": ev, "alias": f"A{f}", "batch_no": b, "position": pos + 1, "joke_key": f"{ev}/m{i}/0#1",
                              "member_keys": "", "rank": pos + 1, "laughed": 0, "seconds": 5})
    return d, r


def test_every_language_lists_its_top_five_and_bottom_five_in_full(tmp_path):
    d, r = many()
    results.write("jokes", results.jokes_section(d, r, events=("xmas-en", "xmas-de")), [], tmp_path / "res")
    html = (build.build(tmp_path / "out", results_dir=tmp_path / "res", pdf=False) / "index.html").read_text(encoding="utf-8")
    body, appendix = html.split('<h2 class="appendix"', 1)
    parts = body.split('<h3 class="')[1:]
    assert [p.split(">")[1].split("<")[0] for p in parts] == ["English", "German"] and parts[0].startswith("l-en") and parts[1].startswith("l-de")
    for p in parts:
        assert p.count('class="small-joke ') == 4 + 5 + 1  # places 2-5, the bottom five, the most divisive
        assert p.count("<blockquote") == 1  # the joke of the study
    assert "strange letters" not in parts[0] and "strange letters" in parts[1]
    assert appendix.count('class="small-joke') == 24  # every joke of both languages, with the full byline
    assert "average place" in appendix and "class=\"small-joke l-de\"" in appendix
    assert 'blockquote class="joke l-en"' in body and 'blockquote class="joke l-de"' in body  # the side bar follows the language


def test_every_section_is_in_the_contents_and_has_its_anchor(tmp_path):
    results.write("jokes", results.jokes_section(design(), rows(), events=("xmas-en",)), [], tmp_path / "res")
    html = (build.build(tmp_path / "out", results_dir=tmp_path / "res", pdf=False) / "index.html").read_text(encoding="utf-8")
    nav = html.split('<nav class="toc"')[1].split("</nav>")[0]
    for s in build.SECTIONS:
        assert f'href="#{s["id"]}"' in nav and f'id="{s["id"]}"' in html, s["id"]
        assert html.count(f'id="{s["id"]}"') == 1
    assert html.count("Lorem ipsum") == len(build.placeholders(tmp_path / "res")) == 10


def test_a_final_build_refuses_placeholders(tmp_path, monkeypatch):
    import pytest

    results.write("jokes", results.jokes_section(design(), rows(), events=("xmas-en",)), [], tmp_path / "res")
    monkeypatch.setattr(results, "RESULTS_DIR", tmp_path / "res")  # the command reads the default folder
    with pytest.raises(ValueError, match="writers"):
        build.build(tmp_path / "out", results_dir=tmp_path / "res", pdf=False, final=True)
    res = CliRunner().invoke(cli.app, ["report", "--final", "--no-pdf", "--out", str(tmp_path / "o2")])
    assert res.exit_code != 0 and "placeholder" in res.output + str(res.exception)


def judge_records():
    """Three batches of five of the six jokes; a judge that agrees with the friends, one that reverses them,
    and a paid one with token usage. Each judged twice."""
    d = design()
    keys = list(d["xmas-en"]["jokes"])
    d["xmas-en"]["batches"] = [keys[0:5], keys[1:6], [keys[0], keys[2], keys[3], keys[4], keys[5]]] * 4
    recs = []
    for judge_name, flip in (("m0", False), ("reverser", True), ("or-cheap", False)):
        for b, batch in enumerate(d["xmas-en"]["batches"]):
            for rep in (0, 1):
                order = sorted(batch, reverse=flip)
                recs.append({"judge": judge_name, "event": "xmas-en", "batch": b, "rep": rep,
                             "batch_hash": results.judge.batch_hash(batch), "order": batch, "ranking": order,
                             "laughed": [], "error": None, "latency_s": 2.0,
                             "usage": {"completion_tokens": 100, "cost": 0.01 if judge_name == "or-cheap" else None}})
    return d, recs


def more_friends():
    return [{**r, "alias": r["alias"] + "x"} for r in rows()] + rows()


def test_judges_section_scores_costs_and_similarity(tmp_path):
    d, recs = judge_records()
    sec = results.judges_section(d, recs, more_friends(), rounds=5, events=("xmas-en",))
    ev = sec["events"]["xmas-en"]
    by = {j["judge"]: j for j in ev["judges"]}
    assert by["m0"]["rho"] > 0.9 and by["reverser"]["rho"] < -0.9
    assert ev["ceiling"] == pytest.approx(math.sqrt(ev["reliability"]), abs=1e-3)
    assert len(by["m0"]["passes"]) == 2 and by["m0"]["self_tau"] == 1.0
    assert sec["judges"]["or-cheap"]["kind"] == "frontier" and sec["judges"]["or-cheap"]["usd"] == pytest.approx(0.24, abs=1e-3)
    assert sec["judges"]["m0"]["usd"] is None and sec["judges"]["m0"]["tokens_out_per_call"] == 100
    sim = sec["similarity"]
    assert sim["names"][0] == "friends" and sim["matrix"][0][0] == 1.0
    assert sim["matrix"][sim["names"].index("m0")][0] > 0.9 > sim["matrix"][0][sim["names"].index("reverser")]
    sp = {p["judge"]: p for p in sec["self_preference"]}
    assert sp["m0"]["jokes"] == 1 and sp["m0"]["measured"] and 0 < sp["m0"]["chance"] <= 1 and "reverser" not in sp
    path = results.write("judges", sec, [], tmp_path)
    assert json.loads(path.read_text(encoding="utf-8"))["events"]["xmas-en"]["judges"][0]["judge"] in by  # valid JSON, no NaN


def test_the_judges_section_appears_only_when_its_results_exist(tmp_path):
    d, recs = judge_records()
    results.write("jokes", results.jokes_section(d, more_friends(), events=("xmas-en",)), [], tmp_path / "res")
    html = (build.build(tmp_path / "o1", results_dir=tmp_path / "res", pdf=False) / "index.html").read_text(encoding="utf-8")
    assert "judges" in build.placeholders(tmp_path / "res") and "Figure 2" not in html and "judge_dots.svg" not in html
    results.write("judges", results.judges_section(d, recs, more_friends(), rounds=5, events=("xmas-en",)), [], tmp_path / "res")
    out = build.build(tmp_path / "o2", results_dir=tmp_path / "res", pdf=False)
    html = (out / "index.html").read_text(encoding="utf-8")
    assert "judges" not in build.placeholders(tmp_path / "res") and "Figure 2" in html and "judge_dots.svg" in html and "reverser" in html
    appendix = html.split('id="appendix-judges"')[1]
    assert "Appendix B" in html and "reverser" in appendix and "<h3 class=\"l-en\">English</h3>" in appendix
    assert "wrote no jokes" in appendix and "local" in appendix  # the paid-looking and the free judges both get a cost cell
    assert (out / "figures" / "judge_dots.svg").exists() and (out / "figures" / "judge_similarity.svg").exists()


def test_the_cost_table_names_the_favourite_slot_of_a_biased_judge():
    judges = {"bias_flag": 0.4, "events": {"xmas-de": {"judges": [
        {"judge": "stuck", "rho": 0.1, "self_tau": 0.5, "bias_share": 0.89, "bias_pos": 3},
        {"judge": "reads", "rho": 0.8, "self_tau": 0.9, "bias_share": 0.25, "bias_pos": 2}]}},
        "judges": {n: {"kind": "local", "usd": None, "hours": 1.0, "tokens_out_per_call": 10.0} for n in ("stuck", "reads")}}
    rows = {r["name"]: r for r in build.judge_table(judges, ["xmas-de"])}
    assert rows["stuck"]["slot"] == "#3 in 89% (DE)" and rows["stuck"]["biased"] and rows["reads"]["slot"] == "" and not rows["reads"]["biased"]


def test_top_baselines_and_stock_jokes(tmp_path):
    d, recs = judge_records()
    d["xmas-en"]["jokes"]["e/m0/0#1"]["members"] = ["e/m9/0#1", "e/m8/0#1", "e/m7/0#1"]  # told by four models
    sec = results.judges_section(d, recs, more_friends(), rounds=5, events=("xmas-en",))
    base = sec["events"]["xmas-en"]["top_baseline"]
    assert base["top5_halves"] == 5.0 and base["top5_chance"] == pytest.approx(25 / 6, abs=0.01) and base["top10_chance"] == 10.0
    st = sec["stock"]["events"]["xmas-en"]
    assert "m0" in sec["stock"]["ensemble"] and "reverser" not in sec["stock"]["ensemble"]  # the ensemble keeps competent judges
    assert st["groups"]["stock"]["jokes"] == 1 and st["groups"]["one"]["jokes"] == 5
    assert st["friends_top5_stock"] == 1 and st["friends_top5_stock_ensemble_ranks"] == [1]
    row = next(r for r in st["jokes"] if r["key"] == "e/m0/0#1")
    assert (row["writers"], row["friends_rank"], row["ensemble_rank"]) == (4, 1, 1)
    results.write("judges", sec, [], tmp_path / "res")
    results.write("jokes", results.jokes_section(d, more_friends(), events=("xmas-en",)), [], tmp_path / "res")
    out = build.build(tmp_path / "out", results_dir=tmp_path / "res", pdf=False)
    html = (out / "index.html").read_text(encoding="utf-8")
    assert (out / "figures" / "stock_en.svg").exists() and "stock_en.svg" in html and "Friends vs friends" in html
    assert "two random halves of the friends share 5.0" in html  # the appendix gives the baseline too


def writers_world(tmp_path):
    """A catalog and a generation log for six models, one of which refused, wrote an essay and answered in the wrong language."""
    import sqlite3

    db = tmp_path / "jokes.db"
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE generations (key TEXT, event TEXT, rate_event TEXT, model TEXT, raw TEXT, cleaned TEXT, excluded INT, exclude_reason TEXT, joke_id INT)")
    rows = [(f"e/m{i}/0#1", "xmas-en", "xmas-en", f"m{i}", "A joke", "A joke", 0, None, i) for i in range(6)]
    rows[1] = rows[1][:4] + ("Sure! A joke", "A joke") + rows[1][6:]  # needed cleaning
    rows += [("e/m1/0#2", "xmas-en", "xmas-en", "m1", "no", "no", 1, "refusal", None),
             ("e/m1/0#3", "xmas-en", "xmas-en", "m1", "long", "long", 1, "long story, not a joke", None),
             ("e/m2/0#2", "xmas-en", "xmas-hu", "m2", "Egy vicc", "Egy vicc", 0, None, 99)]
    c.executemany("INSERT INTO generations VALUES (?,?,?,?,?,?,?,?,?)", rows)
    c.commit()
    log = tmp_path / "generations.jsonl"
    log.write_text("\n".join(json.dumps({"conversation": f"e/m{i}/0", "ordinal": "1", "model": f"m{i}", "event": "xmas-en",
                                         "reasoning": "hmm" if i == 0 else "", "usage": {"completion_tokens": 10 * (i + 1)}, "latency_s": 2})
                             for i in range(6)), encoding="utf-8")
    return db, log


def test_classify_exclusions_and_sizes():
    assert [results.classify_exclusion(r) for r in ("refusal", "essay, not a joke", "long story, not a joke", "incoherent, not a joke",
                                                    "nonsense, not a joke", "number puzzle, not a joke", None)] == \
        ["refusal", "essay", "essay", "incoherent", "incoherent", "other", "other"]
    assert [results.size_from_name(m) for m in ("qwen3.8-27B", "command-r7b", "olmo-3.1-32b", "llama3.1-8b", "deepseek-r1-32b", "m0")] == \
        [27.0, 7.0, 32.0, 8.0, 32.0, None]


def test_writers_section_counts_failures_and_ranks_the_jokes_of_each_model(tmp_path):
    d = design()
    jokes = results.jokes_section(d, more_friends(), events=("xmas-en",))
    db, log = writers_world(tmp_path)
    w = results.writers_section(d, jokes, db, log, events=("xmas-en",), draws=50)
    f = w["failures"]
    assert f["m1"]["xmas-en"] == {"written": 3, "refusal": 1, "essay": 1, "incoherent": 0, "other": 0, "wrong_language": 0, "needed_cleaning": 1, "repeated": 0}
    assert f["m2"]["xmas-en"]["wrong_language"] == 1 and f["m0"]["xmas-en"]["written"] == 1
    assert w["wrong_language"] == [["m2", "xmas-en", "xmas-hu"]] or w["wrong_language"] == [("m2", "xmas-en", "xmas-hu")]
    board = w["leaderboard"]["xmas-en"]
    assert [r["model"] for r in board] == [f"m{i}" for i in range(6)]  # the friends ranked m0's joke best, m5's worst
    assert board[0]["mean_z"] > 0 > board[-1]["mean_z"] and board[0]["laugh_rate"] == 1.0 and board[0]["in_top10"] == 1
    assert w["models"]["m0"]["thinks"] and not w["models"]["m1"]["thinks"] and w["models"]["m3"]["tokens_per_reply"] == 40
    assert w["fatigue"] == {} and w["size"]["models"] == 0  # too little to say anything
    g = w["models"]["m0"]["gpu"]
    assert g["replies"] == 1 and g["seconds_later"] == 2.0 and g["seconds_first"] == 2.0  # one reply only: nothing to leave out, so it is used
    assert g["laughs_per_hour"] == pytest.approx(3600 * g["usable_share"] * g["laugh_rate"] / g["seconds_later"], rel=0.01)
    assert g["per_hour_lo"] <= g["laughs_per_hour"] <= g["per_hour_hi"]
    s = w["standouts"]["xmas-en"]
    assert (s["model"], s["jokes"], s["ranks"], s["of"], s["top5"]) == ("m0", 1, [1], 6, 1)
    assert s["top5_chance"] == pytest.approx(5 / 6, abs=1e-3) and s["chance_any_model"] == 1.0  # one joke in the top five proves nothing
    assert not any(r["model"] == "m2" and r["jokes"] == 2 for r in board)  # the wrong-language reply is not rated here


def test_the_writers_section_appears_with_its_results(tmp_path):
    d = design()
    jokes = results.jokes_section(d, more_friends(), events=("xmas-en",))
    db, log = writers_world(tmp_path)
    w = results.writers_section(d, jokes, db, log, events=("xmas-en",), draws=50)
    w["size"] = {"rho": -0.1, "models": 3}  # the figures want a size, which the toy model names do not carry
    w["models"]["m0"]["size_b"] = 7.0
    results.write("jokes", jokes, [], tmp_path / "res")
    results.write("writers", w, [], tmp_path / "res")
    w["thinking"] = {"thinks": 1, "plain": 5, "thinks_mean_z": 0.1, "plain_mean_z": -0.1}
    w["fatigue"] = {"all": {"rho": -0.1, "chance": 0.3, "observations": 20, "by_ordinal": []}, "xmas-en": {"rho": -0.1, "chance": 0.3, "observations": 20, "by_ordinal": []}}
    results.write("writers", w, [], tmp_path / "res")
    out = build.build(tmp_path / "out", results_dir=tmp_path / "res", pdf=False)
    html = (out / "index.html").read_text(encoding="utf-8")
    assert "writers" not in build.placeholders(tmp_path / "res") and "How the models failed" in html and "size_vs_funny.svg" in html
    assert "Appendix C" in html and "m3" in html.split('id="appendix-writers"')[1]
    assert (out / "figures" / "writers_strip.svg").exists() and (out / "figures" / "size_vs_funny.svg").exists()
    assert "1 reply in these languages" not in html  # nothing fell outside the columns here
    assert "Does one model stand apart?" in html and "so no model stands apart" in html  # six jokes cannot show a standout


def test_figures_are_numbered_in_the_order_they_appear(tmp_path):
    import re

    d, recs = judge_records()
    db, log = writers_world(tmp_path)
    jokes = results.jokes_section(d, more_friends(), events=("xmas-en",))
    w = results.writers_section(d, jokes, db, log, events=("xmas-en",), draws=50)
    w["size"] = {"rho": -0.1, "models": 3}
    w["thinking"] = {"thinks": 1, "plain": 5, "thinks_mean_z": 0.1, "plain_mean_z": -0.1}
    w["fatigue"] = {"all": {"rho": -0.1, "chance": 0.3, "observations": 20, "by_ordinal": []}}
    results.write("jokes", jokes, [], tmp_path / "res")
    results.write("writers", w, [], tmp_path / "res")
    results.write("judges", results.judges_section(d, recs, more_friends(), rounds=5, events=("xmas-en",)), [], tmp_path / "res")
    html = (build.build(tmp_path / "out", results_dir=tmp_path / "res", pdf=False) / "index.html").read_text(encoding="utf-8")
    nums = [int(n) for n in re.findall(r"<b>Figure (\d+)\.</b>", html)]
    assert nums == list(range(1, len(nums) + 1)) and len(nums) >= 5
    assert html.index("writers_strip.svg") < html.index("judge_dots.svg")  # section 2 before section 3, numbers follow


def test_gpu_cost_leaves_out_the_first_reply_and_counts_the_refusals():
    replies = [{"ordinal": "1", "latency_s": 20.0}, {"ordinal": "2", "latency_s": 2.0}, {"ordinal": "3", "latency_s": 4.0}, {"ordinal": "4", "latency_s": 3.0}]
    g = results.gpu_cost(replies, jokes=3, laughed=6, shown=60)  # one of the four replies was a refusal: it is no joke
    assert g["seconds_later"] == 3.0 and g["seconds_first"] == 20.0  # the 20 s of loading is not in the speed
    assert g["usable_share"] == 0.75 and g["laugh_rate"] == 0.1
    assert g["laughs_per_hour"] == pytest.approx(3600 * 0.75 * 0.1 / 3.0)  # 90 an hour
    assert g["per_hour_lo"] < 90 < g["per_hour_hi"]
    none = results.gpu_cost(replies, jokes=4, laughed=0, shown=50)
    assert none["laughs_per_hour"] == 0 and none["per_hour_lo"] == 0 and none["per_hour_hi"] > 0  # no laugh: zero, with an upper bound
    lo, hi = results.wilson(5, 100)
    assert lo < 0.05 < hi and results.wilson(0, 0) == (0.0, 1.0)


def test_awards_use_a_golden_ranking_without_the_friend_and_keep_ties():
    d, _ = judge_records()
    rows = []
    for alias, order in (("Owl", "abcde"), ("Fox", "abcde"), ("Hen", "abcde"), ("Elk", "edcba")):
        for batch in (1, 2, 3):
            for pos, key in enumerate(order, 1):
                rows.append({"event": "xmas-en", "alias": alias, "batch_no": batch, "position": pos, "joke_key": f"xmas-en/m{key}/0#1", "member_keys": "",
                             "rank": pos, "laughed": 1 if (alias == "Fox" and pos == 5 and batch == 1) else 0, "seconds": 30 + 10 * batch})
    design = {"xmas-en": {"jokes": {f"xmas-en/m{c}/0#1": {"text": c * (i + 1), "members": []} for i, c in enumerate("abcde")}}}
    a = results.awards_section(design, rows, events=("xmas-en",))
    assert a["entries"] == 4 and a["batches_timed"] == 12
    assert a["oracle"]["xmas-en"][0]["agreement"] > 0.8 and {r["alias"] for r in a["oracle"]["xmas-en"]} == {"Owl", "Fox", "Hen"}  # a tie keeps both
    assert a["contrarian"]["xmas-en"][0]["alias"] == "Elk" and a["contrarian"]["xmas-en"][0]["agreement"] < 0
    assert a["speed_demon"][0]["seconds"] == 40
    # Fox laughed once, at the joke he ranked last: it sits below the four that did not make him laugh
    assert [(r["alias"], r["inverted"]) for r in a["head_over_heart"]] == [("Fox", 4)] and a["inverted_pairs"] == 4 and a["laugh_pairs"] == 4
    assert a["easiest_to_amuse"]["xmas-en"][0]["alias"] == "Fox" and "toughest_crowd" not in a
    assert set(a["short_and_sweet"]) == {"xmas-en"} and a["traditionalist"] == []
    assert {r["alias"] for r in a["short_and_sweet"]["xmas-en"]} == {"Owl", "Fox", "Hen"} and a["long_haul"]["xmas-en"][0]["alias"] == "Elk" and a["long_haul"]["xmas-en"][0]["short_taste"] < 0  # a is the shortest joke: everyone but Elk ranks it first


def test_languages_section_compares_languages_over_what_both_have():
    evs = ("xmas-en", "xmas-hu", "xmas-de")
    jokes = {e: {"language": e, "jokes": 10, "friends": 5, "batches": 9} for e in evs}
    board = lambda zs: [{"model": m, "mean_z": z, "jokes": 3} for m, z in zs.items()]
    writers = {"leaderboard": {
        "xmas-en": board({"a": 1.0, "b": 0.0, "c": -1.0, "d": 0.5}), "xmas-hu": board({"a": 2.0, "b": 0.5, "c": -0.5}),
        "xmas-de": board({"a": 1.0, "b": -0.2, "c": 0.3})}}
    judge = lambda name, r: {"judge": name, "rho": r}
    judges = {"events": {
        "xmas-en": {"reliability": .8, "ceiling": .9, "judges": [judge("j1", .8), judge("j2", .4), judge("j3", .1), judge("j4", None)]},
        "xmas-hu": {"reliability": .7, "ceiling": .85, "judges": [judge("j1", .7), judge("j2", .5), judge("j3", .2)]},
        "xmas-de": {"reliability": .75, "ceiling": .88, "judges": [judge("j1", .9), judge("j2", .5), judge("j3", .3)]}}}
    s = results.languages_section(jokes, writers, judges, evs)
    assert s["writers"]["in_all"] == 3 and {p["model"] for p in s["writers"]["points"]} == {"a", "b", "c"}  # d wrote in English only
    assert s["writers"]["above_average_everywhere"] == ["a"]
    assert s["writers"]["pairs"][0] == {"a": "xmas-en", "b": "xmas-hu", "n": 3, "rho": 1.0}
    assert s["judges"]["in_all"] == 3 and s["judges"]["pairs"][2]["rho"] == 1.0  # j4 has no number in English: left out
    assert s["specialists"] == {}  # none of the named models is in this toy data
    assert s["events"]["xmas-en"]["best_judge"] == "j1" and s["events"]["xmas-en"]["judges"] == 3


def test_repeats_of_finds_self_repeats_and_jokes_many_models_told():
    info = {"a": {"rank": 1, "text": "A"}, "b": {"rank": 2, "text": "B"}, "c": {"rank": 3, "text": "C"}}
    mk = lambda *keys: [{"key": k} for k in keys]
    by_model = {"m1": {"e": mk("a", "b", "b")}, "m2": {"e": mk("a")}, "m3": {"e": mk("a", "c")}, "m4": {"e": mk("a")}}
    r = results.repeats_of("e", by_model, info, {})
    assert (r["told"], r["distinct"], r["told_by_many"]) == (7, 3, 1)  # "a" was told by all four models
    assert r["self"] == [{"model": "m1", "times": 2, "rank": 2, "text": "B"}]
    assert r["most_told"][0] == {"text": "A", "models": 4, "times": 4, "rank": 1} and len(r["most_told"]) == 1  # one-model jokes are no news
    assert r["share_of_many"] == pytest.approx(4 / 7, abs=1e-3)


def test_equivalent_friends_reads_a_judge_off_the_panel_curve():
    curve = [{"friends": 1, "mean": 0.2}, {"friends": 4, "mean": 0.4}, {"friends": 16, "mean": 0.6}]
    assert results.equivalent_friends(curve, 0.1) == {"friends": None, "where": "below one friend"}
    assert results.equivalent_friends(curve, 0.9) == {"friends": 16, "where": "at least everybody else"}
    e = results.equivalent_friends(curve, 0.3)  # halfway between 1 and 4 friends on a log scale: 2
    assert e["where"] == "between" and e["friends"] == pytest.approx(2.0, abs=0.05)


def test_humans_vs_ai_scores_judges_on_the_friends_own_batches():
    keys = [f"xmas-en/m{c}/0#1" for c in "abcde"]
    design = {"xmas-en": {"jokes": {k: {"text": k, "members": []} for k in keys}}}
    rows, batches, who = [], [], []
    for alias, order in (("Owl", keys), ("Fox", keys), ("Hen", keys), ("Elk", keys[::-1])):
        for no in (1, 2, 3):
            batches.append(keys), who.append([alias, no])
            for pos, k in enumerate(keys, 1):
                rows.append({"event": "xmas-en", "alias": alias, "batch_no": no, "position": pos, "joke_key": k, "member_keys": "",
                             "rank": order.index(k) + 1, "laughed": 0, "seconds": 30})
    fdesign = {"xmas-en": {"batches": batches, "who": who}}

    def rec(name, order, batch):
        return {"judge": name, "event": "xmas-en", "batch": batch, "rep": 0, "batch_hash": judge.batch_hash(batches[batch]), "ranking": order, "error": None}
    records = [rec("with", keys, i) for i in range(12)] + [rec("against", keys[::-1], i) for i in range(12)]
    section = results.humans_vs_ai_section(design, fdesign, rows, records, events=("xmas-en",), draws=2)
    s = section["events"]["xmas-en"]
    by = {j["judge"]: j for j in s["judges"]}
    top = section["top_match"]  # "with" matches Owl, Fox and Hen in every batch, "against" matches Elk: 4 judge-friend pairs in 3 batches each
    assert (top["batches"], top["winner"], top["exact"], top["twin_count"], top["triplets"]) == (24, 0.5, 0.5, 4, 8)
    assert {(t["judge"], t["alias"]) for t in top["twins"]} == {("with", "Owl"), ("with", "Fox"), ("with", "Hen"), ("against", "Elk")}
    assert s["friends"] == 4 and s["batches"] == 12 and s["curve"][-1]["friends"] == 3  # "everybody else" is three friends
    assert by["with"]["mean"] == pytest.approx(0.5, abs=0.01) and by["against"]["mean"] == pytest.approx(-0.5, abs=0.01)  # three agree, Elk does not
    assert by["with"]["batches"] == 12 and [j["judge"] for j in s["judges"]] == ["with", "against"]


def test_findings_take_their_numbers_from_the_results_and_skip_what_is_missing():
    from jokes.report import findings

    assert findings.build({}) == [] and findings.build({"events": []}) == []  # nothing known, nothing claimed
    events = ["xmas-en", "xmas-hu", "xmas-de"]
    jokes = {e: {"language": e, "jokes": 10 * (i + 1), "ranking": [{"text": "x", "mean_position": 0.5, "appearances": 3, "writers": ["m"]}]} for i, e in enumerate(events)}
    judges = {"events": {e: {"reliability": r, "ceiling": 0.9, "judges": []} for e, r in zip(events, (0.87, 0.73, 0.8))}}
    awards = {"laugh_pairs": 382, "inverted_pairs": 2, "head_over_heart": [{"alias": "Jaguar"}]}
    out = {f["id"]: f for f in findings.build({"events": events, "jokes": jokes, "judges": judges, "awards": awards})}
    assert set(out) == {"reliability", "laugh-tick"}  # the rest has no data in this toy world
    assert "0.87 in English" in out["reliability"]["short"] and out["reliability"]["home"] == "jokes"
    assert "380" in out["laugh-tick"]["short"] and out["laugh-tick"]["kind"] == "odd" and "Head over Heart" in str(out["laugh-tick"]["long"])
    assert out["reliability"]["see"] == ["Section 3|judges", "Section 6|languages"]


def test_tiring_follows_the_same_friends_through_their_batches():
    rs = []
    for f in range(4):  # everybody does 3 batches: laughing at 2 jokes, then 1, then 0, and getting quicker
        for b, (laughs, secs) in enumerate([(2, 100), (1, 60), (0, 40)], 1):
            for i in range(6):
                rs.append({"event": "xmas-en", "alias": f"A{f}", "batch_no": b, "position": i + 1, "joke_key": f"e/m{i}/0#1",
                           "member_keys": "e/m9/0#1" if i == 0 else "", "rank": i + 1, "laughed": 1 if i < laughs else 0, "seconds": secs})
    rs += [{**r, "alias": "Z", "batch_no": 1, "laughed": 0} for r in rs if r["alias"] == "A0" and r["batch_no"] == 1]  # one friend who did one batch
    t = results.jokes_section(design(), rs, events=("xmas-en",))["tiring"]
    assert [p["batch"] for p in t["stayers"]] == [1, 2, 3] and t["stayer_entries"] == 4  # Z is not a stayer
    assert [p["laughed"] for p in t["stayers"]] == [8, 4, 0] and [p["seconds"] for p in t["stayers"]] == [100, 60, 40]
    assert t["faster"] == 4 and t["laughed_less"] == 4 and t["laughed_more"] == 0
    assert t["all"][0]["batches"] == 5 and t["stayers"][0]["agreement"] == 1.0



def test_awards_of_finds_single_and_pair_awards_in_one_language():
    awards = {
        "oracle": {"xmas-en": [{"alias": "Fox", "event": "xmas-en"}], "xmas-hu": [{"alias": "Fox", "event": "xmas-hu"}]},
        "speed_demon": [{"alias": "Lark", "event": "xmas-hu", "seconds": 20}],
        "soulmates": {"xmas-en": [{"pair": ["Fox", "Lark"], "event": "xmas-en"}]},
        "traditionalist": [],
    }
    assert results.awards_of(awards, "Fox", "xmas-en") == [{"award": "The Oracle"}, {"award": "The Soulmates", "with": "Lark"}]
    assert results.awards_of(awards, "Fox", "xmas-hu") == [{"award": "The Oracle"}]
    assert results.awards_of(awards, "Lark", "xmas-hu") == [{"award": "The Speed Demon"}]
    assert results.awards_of(awards, "Lark", "xmas-en") == [{"award": "The Soulmates", "with": "Fox"}]
