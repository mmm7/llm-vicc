import json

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
    assert html.count("Lorem ipsum") == len(build.placeholders()) == 7


def test_a_final_build_refuses_placeholders(tmp_path):
    import pytest

    results.write("jokes", results.jokes_section(design(), rows(), events=("xmas-en",)), [], tmp_path / "res")
    with pytest.raises(ValueError, match="writers"):
        build.build(tmp_path / "out", results_dir=tmp_path / "res", pdf=False, final=True)
    res = CliRunner().invoke(cli.app, ["report", "--final", "--no-pdf", "--out", str(tmp_path / "o2")])
    assert res.exit_code != 0 and "placeholder" in res.output + str(res.exception)
