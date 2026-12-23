import json
import math

import pytest
from typer.testing import CliRunner

from jokes import cli, rating, results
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
    body, appendix = html.split('<h2 class="appendix"')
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
    assert html.count("Lorem ipsum") == len(build.placeholders(tmp_path / "res")) == 8


def test_a_final_build_refuses_placeholders(tmp_path):
    import pytest

    results.write("jokes", results.jokes_section(design(), rows(), events=("xmas-en",)), [], tmp_path / "res")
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
    assert "judges" in build.placeholders(tmp_path / "res") and "Figure 2" not in html
    results.write("judges", results.judges_section(d, recs, more_friends(), rounds=5, events=("xmas-en",)), [], tmp_path / "res")
    out = build.build(tmp_path / "o2", results_dir=tmp_path / "res", pdf=False)
    html = (out / "index.html").read_text(encoding="utf-8")
    assert "judges" not in build.placeholders(tmp_path / "res") and "Figure 2" in html and "reverser" in html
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
    assert (out / "figures" / "stock_en.svg").exists() and "Figure 4" in html and "Friends vs friends" in html
    assert "two random halves of the friends share 5.0" in html  # the appendix gives the baseline too
