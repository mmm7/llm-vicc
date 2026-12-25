import re
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from jokes import friends, rating
from jokes.config import load
from jokes.web import create_app

URL = "/e/xmas-en/secret"


@pytest.fixture
def site(tmp_path):
    """The real catalog (opened read-only) with a throwaway rating.db and one friend."""
    path = tmp_path / "rating.db"
    conn = rating.connect(path)
    friends.sync(conn, {"Otter": {"xmas-en": "secret"}})
    config = replace(load(), report_url="", code_url="")  # whatever config.toml says, the report is not published here
    return TestClient(create_app(config, rating_path=path)), conn


def count(conn, table):
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def form_of(html):
    batch_id = re.search(r'name="batch_id" value="(\d+)"', html)[1]
    ids = re.findall(r'name="rank_(\d+)"', html)
    return {"batch_id": batch_id, **{f"rank_{j}": str(n) for n, j in enumerate(ids, 1)}}, ids


def test_unknown_link(site):
    client, _ = site
    assert client.get("/e/xmas-en/wrong").status_code == 404
    assert client.get("/e/xmas-hu/secret").status_code == 404  # token is per event
    assert client.post("/e/xmas-en/wrong/next").status_code == 404


def test_get_assigns_nothing_and_reload_keeps_the_batch(site):
    client, conn = site
    assert "OK, let" in client.get(URL).text
    assert count(conn, "batches") == 0
    first = client.post(URL + "/next").text  # follows the redirect
    assert client.get(URL).text == first
    client.post(URL + "/next")
    assert count(conn, "batches") == 1 and count(conn, "batch_jokes") == 5


@pytest.mark.parametrize("action", ["next", "submit"])
def test_visiting_a_post_address_redirects_and_changes_nothing(site, action):
    client, conn = site
    response = client.get(f"{URL}/{action}", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == URL
    assert count(conn, "batches") == 0


def test_batch_page_loads_its_assets(site):
    client, _ = site
    html = client.post(URL + "/next").text
    assets = re.findall(r'(?:src|href)="(/static/[^"]+)"', html)
    assert len(assets) == 3
    assert all(client.get(a).status_code == 200 for a in assets)
    assert html.count('class="card"') == 5


def test_submit_once(site):
    client, conn = site
    form, ids = form_of(client.post(URL + "/next").text)
    form["laugh"] = ids[1]
    assert "Another batch" in client.post(URL + "/submit", data=form).text
    stored = "SELECT joke_id, rank, laughed FROM batch_jokes ORDER BY rank"
    before = [tuple(r) for r in conn.execute(stored)]
    assert before == [(int(j), n, int(n == 2)) for n, j in enumerate(ids, 1)]
    form[f"rank_{ids[0]}"], form[f"rank_{ids[1]}"] = "2", "1"
    assert client.post(URL + "/submit", data=form).status_code == 200  # re-post: ignored
    assert [tuple(r) for r in conn.execute(stored)] == before


def test_bad_ranking_is_refused_and_kept_on_screen(site):
    client, conn = site
    form, ids = form_of(client.post(URL + "/next").text)
    form[f"rank_{ids[1]}"] = "1"  # two jokes ranked first
    response = client.post(URL + "/submit", data=form)
    assert response.status_code == 422 and "did not arrive complete" in response.text
    assert conn.execute("SELECT submitted_at FROM batches").fetchone()[0] is None


def test_foreign_or_malformed_batch(site):
    client, _ = site
    assert client.post(URL + "/submit", data={"batch_id": "99"}).status_code == 400
    assert client.post(URL + "/submit", data={"batch_id": "x"}).status_code == 400


def test_rating_until_done(site):
    client, conn = site
    html = client.post(URL + "/next").text
    while 'name="batch_id"' in html:
        html = client.post(URL + "/submit", data=form_of(html)[0]).text
        if "Another batch" in html:
            html = client.post(URL + "/next").text
    assert "done your share" in html


def test_healthz(site):
    client, _ = site
    assert client.get("/healthz").json() == {"ok": True}


def test_closed_event_accepts_nothing(site):
    client, conn = site
    form, ids = form_of(client.post(URL + "/next").text)
    rating.set_closed(conn, "xmas-en", True)
    assert "Rating is closed" in client.get(URL).text
    assert "Rating is closed" in client.post(URL + "/submit", data=form).text
    assert conn.execute("SELECT submitted_at FROM batches").fetchone()[0] is None  # not accepted
    rating.set_closed(conn, "xmas-en", False)
    assert 'name="batch_id"' in client.get(URL).text  # the open batch is still there


def test_closed_event_assigns_no_new_batch(site):
    client, conn = site
    rating.set_closed(conn, "xmas-en", True)
    assert "Rating is closed" in client.post(URL + "/next").text
    assert count(conn, "batches") == 0


def test_phase_cli(site, tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from jokes import cli

    _, conn = site
    monkeypatch.setattr(rating, "DB_PATH", tmp_path / "rating.db")
    run = lambda *a: CliRunner().invoke(cli.app, list(a))
    assert run("phase", "xmas-en", "closed").exit_code == 0
    assert rating.is_closed(conn, "xmas-en") and not rating.is_closed(conn, "xmas-hu")
    assert "closed" in run("phase").output
    assert run("phase", "xmas-en", "bogus").exit_code != 0
    assert run("phase", "xmas-en", "open").exit_code == 0 and not rating.is_closed(conn, "xmas-en")


def test_main_page(site):
    client, _ = site
    response = client.get("/")
    assert response.status_code == 200 and "Rating is closed" in response.text
    assert "@" not in response.text  # no contact details


def test_every_language_has_the_same_texts():
    from jokes.texts import TEXTS

    config = load()
    assert {ev.language for ev in config.events.values()} <= set(TEXTS)
    for lang, texts in TEXTS.items():
        assert texts.keys() == TEXTS["en"].keys(), lang
        assert len(texts["intro_list"]) == len(TEXTS["en"]["intro_list"]), lang
        assert all(texts[k] for k in texts), lang


@pytest.mark.parametrize("event,lang", [("xmas-hu", "hu"), ("xmas-de", "de"), ("xmas-nl", "nl"), ("xmas-cs", "cs")])
def test_pages_speak_the_events_language(tmp_path, event, lang):
    path = tmp_path / "rating.db"
    conn = rating.connect(path)
    friends.sync(conn, {"Otter": {event: "secret"}})
    client = TestClient(create_app(load(), rating_path=path))
    url = f"/e/{event}/secret"
    intro = client.get(url)
    from jokes.texts import TEXTS

    assert f'<html lang="{lang}">' in intro.text and TEXTS[lang]["intro_title"] in intro.text
    batch = client.post(url + "/next").text
    assert TEXTS[lang]["marker_top"] in batch and TEXTS[lang]["how_title"] in batch
    assert "Funniest" not in batch and "▲ collapse" not in batch and "Collapse all" not in batch
    form, ids = form_of(batch)
    form[f"rank_{ids[1]}"] = "1"
    assert TEXTS[lang]["error_incomplete"] in client.post(url + "/submit", data=form).text


def test_status_follows_the_rating(site, tmp_path, monkeypatch):
    import sqlite3

    from typer.testing import CliRunner

    from jokes import cli, db, status

    client, conn = site
    friends.sync(conn, {"Otter": {"xmas-en": "secret"}, "Fox": {"xmas-en": "other"}})
    event = load().events["xmas-en"]

    def get():
        catalog = sqlite3.connect(f"{db.DB_PATH.resolve().as_uri()}?mode=ro", uri=True)
        catalog.row_factory = sqlite3.Row
        return status.event_status(conn, catalog, event, False, 5)

    s = get()
    assert s["pool"] == 33 and s["states"] == {"not started": 2} and s["unrated"] == 33
    form, ids = form_of(client.post(URL + "/next").text)
    s = get()
    assert s["states"] == {"not started": 1, "rating": 1} and s["open"] == 1 and s["submitted"] == 0
    client.post(URL + "/submit", data=form)
    s = get()
    otter = next(f for f in s["friends"] if f["alias"] == "Otter")
    assert otter["state"] == "paused" and otter["batches"] == 1 and otter["seen"] == 5
    assert s["submitted"] == 1 and s["unrated"] == 28 and s["max"] == 1

    monkeypatch.setattr(rating, "DB_PATH", tmp_path / "rating.db")
    result = CliRunner().invoke(cli.app, ["status", "-e", "xmas-en", "--jokes"])
    assert result.exit_code == 0, result.output
    assert "Otter" in result.output and "33 jokes" in result.output and "ranked" in result.output


def test_progress_counts_batches_and_the_total_never_moves(site):
    client, _ = site
    html = client.post(URL + "/next").text
    seen = []
    while 'name="batch_id"' in html:
        seen.append(re.search(r'class="progress">([^<]*)<', html)[1])
        html = client.post(URL + "/submit", data=form_of(html)[0]).text
        if "Another batch" in html:
            html = client.post(URL + "/next").text
    total = len(seen)
    assert seen == [f"Page {n} of {total}" for n in range(1, total + 1)]
    assert total == 4  # xmas-en: 33 jokes, cap 0.5


def test_progress_is_in_the_events_language(tmp_path):
    path = tmp_path / "rating.db"
    conn = rating.connect(path)
    friends.sync(conn, {"Otter": {"xmas-hu": "secret"}})
    html = TestClient(create_app(load(), rating_path=path)).post("/e/xmas-hu/secret/next").text
    assert re.search(r'class="progress">Oldal: 1 / 5<', html)  # xmas-hu: cap 0.35


def test_thanks_page_shows_how_many_pages_are_done(site):
    client, _ = site
    html = client.post(URL + "/next").text
    html = client.post(URL + "/submit", data=form_of(html)[0]).text
    assert re.search(r'class="progress">1 of 4 pages done<', html)


def test_every_personal_page_shows_the_alias(site):
    client, conn = site
    name = '<p class="alias">Otter</p>'
    html = client.get(URL).text
    assert name in html and "Hi Otter!" in html  # welcome
    html = client.post(URL + "/next").text
    assert name in html  # ranking
    html = client.post(URL + "/submit", data=form_of(html)[0]).text
    assert "Another batch" in html and name in html and "Thank you, Otter!" in html  # pause
    while "done your share" not in html:
        html = client.post(URL + "/submit", data=form_of(client.post(URL + "/next").text)[0]).text
    assert name in html and "Thank you, Otter!" in html  # done
    rating.set_closed(conn, "xmas-en", True)
    html = client.get(URL).text
    assert "Rating is closed" in html and name in html and "Hi Otter!" in html  # closed
    assert 'class="alias"' not in client.get("/").text  # the public main page


def test_status_counts_laughs(site, tmp_path, monkeypatch):
    import sqlite3

    from typer.testing import CliRunner

    from jokes import cli, db, status

    client, conn = site
    catalog = sqlite3.connect(f"{db.DB_PATH.resolve().as_uri()}?mode=ro", uri=True)
    catalog.row_factory = sqlite3.Row
    get = lambda: status.event_status(conn, catalog, load().events["xmas-en"], False, 5)

    form, ids = form_of(client.post(URL + "/next").text)
    assert (get()["laughs"], get()["funny"]) == (0, 0)
    client.post(URL + "/submit", data=form | {"laugh": ids[:2]})
    assert (get()["laughs"], get()["funny"]) == (2, 2)

    # a second friend laughing at one of the same jokes: one more press, no new joke
    friends.sync(conn, {"Otter": {"xmas-en": "secret"}, "Fox": {"xmas-en": "other"}})
    batch_id = rating.assign_batch(conn, catalog, "Fox", "xmas-en", [int(j) for j in ids])
    rating.submit_batch(conn, "Fox", "xmas-en", batch_id, [int(j) for j in ids], {int(ids[0])})
    assert (get()["laughs"], get()["funny"]) == (3, 2)

    monkeypatch.setattr(rating, "DB_PATH", tmp_path / "rating.db")
    result = CliRunner().invoke(cli.app, ["status", "-e", "xmas-en"])
    assert "made me laugh: 3 presses; 2 of 33 jokes with at least one" in result.output


def test_home_page_without_a_report_says_results_are_coming(site):
    client, _ = site
    r = client.get("/")
    assert r.status_code == 200 and "Rating is closed" in r.text and "Read the report" not in r.text
    assert r.headers["x-robots-tag"] == "noindex"
    assert client.get("/report", follow_redirects=False).status_code == 404
    assert client.get("/report.pdf", follow_redirects=False).status_code == 404


def test_home_page_with_a_report_links_and_redirects(tmp_path):

    config = replace(load(), report_url="https://example.github.io/study", code_url="https://github.com/x/y")
    client = TestClient(create_app(config, rating_path=tmp_path / "r.db"))
    html = client.get("/").text
    assert "Read the report" in html and "Rating is closed" not in html
    assert 'href="/report"' in html and 'href="/report.pdf"' in html and 'href="https://github.com/x/y"' in html
    r = client.get("/report", follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (302, "https://example.github.io/study/")
    r = client.get("/report.pdf", follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (302, "https://example.github.io/study/report.pdf")
    no_code = replace(config, code_url="")
    assert "Code and data" not in TestClient(create_app(no_code, rating_path=tmp_path / "r.db")).get("/").text


def test_robots_keeps_crawlers_off_the_personal_links(site):
    client, _ = site
    r = client.get("/robots.txt")
    assert r.status_code == 200 and "Disallow: /e/" in r.text and r.headers["content-type"].startswith("text/plain")


def test_closed_page_names_the_alias_and_links_the_report(tmp_path):

    path = tmp_path / "rating.db"
    conn = rating.connect(path)
    friends.sync(conn, {"Otter": {"xmas-en": "secret", "xmas-hu": "titok"}})
    rating.set_closed(conn, "xmas-en", True)
    rating.set_closed(conn, "xmas-hu", True)
    config = replace(load(), report_url="https://example.github.io/study", code_url="https://github.com/x/y")
    client = TestClient(create_app(config, rating_path=path))
    html = client.get(URL).text
    assert "Hi Otter!" in html and "appear only as Otter" in html
    assert 'href="/report"' in html and 'href="/report.pdf"' in html and 'href="https://github.com/x/y"' in html
    hu = client.get("/e/xmas-hu/titok").text  # same page, in the friend's language
    assert "Szia, Otter!" in hu and "Otter néven szerepelsz" in hu and ">A cikk<" in hu
    # without a published report the page keeps the "coming soon" line and has no buttons
    plain = TestClient(create_app(replace(config, report_url=""), rating_path=path)).get(URL).text
    assert "published here soon" in plain and "linkbutton" not in plain


def _closed_site(tmp_path, personal=None, report=True):
    import json

    path = tmp_path / "rating.db"
    conn = rating.connect(path)
    friends.sync(conn, {"Otter": {"xmas-en": "secret", "xmas-hu": "titok"}, "Fox": {"xmas-en": "fox"}})
    for ev in ("xmas-en", "xmas-hu"):
        rating.set_closed(conn, ev, True)
    pp = tmp_path / "personal.json"
    if personal is not None:
        pp.write_text(json.dumps({"friends": personal}), encoding="utf-8")
    config = replace(load(), report_url="https://example.github.io/study" if report else "", code_url="")
    return TestClient(create_app(config, rating_path=path, personal_path=pp))


ME = {"language": "English", "batches": 4, "jokes": 20, "laughed": 7, "laugh_rate": 0.35, "laugh_rate_all": 0.1244, "fastest_seconds": 62,
      "agreement": 0.55, "closer_than": 0.381, "closest_judge": {"judge": "or-gemma4-31b", "agreement": 0.47},
      "awards": [{"award": "The Traditionalist"}, {"award": "The Soulmates", "with": "Gazelle"}]}


def test_closed_page_shows_the_personal_summary(tmp_path):
    client = _closed_site(tmp_path, {"Otter": {"xmas-en": ME, "xmas-hu": {**ME, "awards": [], "batches": 2, "agreement": None}}})
    html = client.get(URL).text
    assert "Your part of the study" in html and "ranked 4 pages with 20 jokes and ticked 7" in html
    assert "35% of your jokes, against 12%" in html and "62 seconds" in html and "than those of 38% of the other friends" in html
    assert "was gemma4-31b (agreement 0.47)" in html and "or-gemma4-31b" not in html  # the OpenRouter prefix is internal
    assert "The Traditionalist, The Soulmates" in html


def test_closed_page_summary_without_comparisons(tmp_path):
    few = {k: ME[k] for k in ("language", "batches", "jokes", "laughed", "laugh_rate", "laugh_rate_all", "fastest_seconds")} | {"batches": 2}
    html = _closed_site(tmp_path, {"Otter": {"xmas-en": few}}).get(URL).text
    assert "ranked 2 pages" in html and "62 seconds" in html
    assert "other friends" not in html and "AI judge" not in html and "Awards" not in html
    assert "at least 3 pages in a language" in html


def test_closed_page_without_a_summary_or_for_a_friend_outside_the_report(tmp_path):
    # no personal file at all: the page works, with no summary, and the friend is taken to be in the report
    html = _closed_site(tmp_path).get(URL).text
    assert "Your part of the study" not in html and "appear only as Otter" in html
    # a file that does not know this friend (e.g. a Dutch or Czech friend): no summary and no claim about the report
    html = _closed_site(tmp_path, {"Otter": {"xmas-en": ME}}).get("/e/xmas-en/fox").text
    assert "Your part of the study" not in html and "appear only as" not in html and 'href="/report"' in html
    # no report published: no buttons, but the summary is still shown
    html = _closed_site(tmp_path, {"Otter": {"xmas-en": ME}}, report=False).get(URL).text
    assert "linkbutton" not in html and "published here soon" in html and "Your part of the study" in html
