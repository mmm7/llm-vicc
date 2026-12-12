"""Rating data must survive catalog changes. Everything runs on temporary files."""

import sqlite3

import pytest
from typer.testing import CliRunner

from jokes import annotations, cli, db, friends, rating

TEXTS = ["Atoms make everything up.", "Atoms make everything up!", "A gummy bear.", "An impasta.", "A stick."]
KEYS = [f"xmas-en/m{i}/0#1" for i in range(len(TEXTS))]


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A small catalog (jokes 1 = two identical replies, 3, 4, 5) and an empty rating.db."""
    decisions = {"generations": {}, "groups": []}
    log = {
        f"xmas-en/m{i}/0": [{"line": i + 1, "ordinal": 1, "event": "xmas-en", "language": "en",
                             "model": f"m{i}", "response": text}]
        for i, text in enumerate(TEXTS)
    }
    monkeypatch.setattr(annotations, "load", lambda *a: decisions)
    monkeypatch.setattr(db, "load_log", lambda: log)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "jokes.db")
    monkeypatch.setattr(db, "DATA_DIR", tmp_path)
    monkeypatch.setattr(rating, "DB_PATH", tmp_path / "rating.db")
    monkeypatch.setattr(friends, "PATH", tmp_path / "friends.json")
    catalog = db.connect()
    db.rebuild(catalog)
    return catalog, rating.connect(), decisions


def rows(conn):
    return [tuple(r) for r in conn.execute("SELECT * FROM batch_jokes ORDER BY batch_id, position")]


def current(catalog, conn, position):
    row = conn.execute("SELECT * FROM batch_jokes WHERE position=?", (position,)).fetchone()
    return rating.current_joke_id(catalog, "xmas-en", row)


def test_snapshot_survives_rebuild_and_edit(world):
    catalog, conn, decisions = world
    rating.assign_batch(conn, catalog, "Otter", "xmas-en", [1, 3, 4])
    before = rows(conn)
    decisions["generations"][KEYS[2]] = {"text": "A gummy bear, edited."}
    db.rebuild(catalog)
    assert rows(conn) == before
    assert before[1][5] == "A gummy bear."
    assert current(catalog, conn, 2) == 3


def test_excluding_the_shown_reply_follows_another_member(world):
    catalog, conn, decisions = world
    rating.assign_batch(conn, catalog, "Otter", "xmas-en", [1, 3, 4])
    decisions["generations"][KEYS[0]] = {"excluded": True}
    db.rebuild(catalog)
    assert current(catalog, conn, 1) == 2  # the joke now carries its other member's id


def test_merge_follows_the_new_joke(world):
    catalog, conn, decisions = world
    rating.assign_batch(conn, catalog, "Otter", "xmas-en", [1, 3, 4])
    decisions["groups"].append([KEYS[3], KEYS[2]])
    db.rebuild(catalog)
    assert current(catalog, conn, 2) == current(catalog, conn, 3) == 3


def test_fully_excluded_joke_keeps_its_row_but_maps_to_nothing(world):
    catalog, conn, decisions = world
    rating.assign_batch(conn, catalog, "Otter", "xmas-en", [3, 4, 5])
    decisions["generations"][KEYS[2]] = {"excluded": True}
    db.rebuild(catalog)
    assert len(rows(conn)) == 3
    assert current(catalog, conn, 1) is None


def test_bad_batches_leave_nothing_behind(world):
    catalog, conn, _ = world
    with pytest.raises(ValueError):
        rating.assign_batch(conn, catalog, "Otter", "xmas-en", [1, 999])
    with pytest.raises(sqlite3.IntegrityError):
        rating.assign_batch(conn, catalog, "Otter", "xmas-en", [1, 1])
    assert rows(conn) == []
    rating.assign_batch(conn, catalog, "Otter", "xmas-en", [1])
    with pytest.raises(sqlite3.IntegrityError):  # one open batch per friend and event
        rating.assign_batch(conn, catalog, "Otter", "xmas-en", [3])


def test_friends_cli(world):
    catalog, conn, _ = world
    run = lambda *args: CliRunner().invoke(cli.app, list(args))
    assert run("friends", "add", "otter", "-e", "xmas-en").exit_code == 0
    token = friends.load()["Otter"]["xmas-en"]
    assert run("friends", "add", "Otter", "-e", "xmas-en", "-e", "xmas-de").exit_code == 0
    assert friends.load()["Otter"]["xmas-en"] == token
    assert run("friends", "add", "Robert", "-e", "xmas-en").exit_code != 0
    assert run("friends", "add", "Fox", "-e", "nope").exit_code != 0
    assert run("friends", "add", "-e", "xmas-hu").exit_code == 0  # random alias
    assert len(friends.load()) == 2
    assert run("friends", "sync").exit_code == 0
    assert conn.execute("SELECT COUNT(*) FROM friends").fetchone()[0] == 3
    assert f"/e/xmas-en/{token}" in run("links", "-e", "xmas-en").output

    rating.assign_batch(conn, catalog, "Otter", "xmas-en", [1])
    friends.save({})  # revoking links keeps what was rated
    assert run("friends", "sync").exit_code == 0
    assert conn.execute("SELECT COUNT(*) FROM friends").fetchone()[0] == 0
    assert len(rows(conn)) == 1


def test_backup_is_consistent_and_pruned(world):
    import json

    catalog, conn, _ = world
    rating.assign_batch(conn, catalog, "Otter", "xmas-en", [1, 3, 4])
    rating.submit_batch(conn, "Otter", "xmas-en", 1, [4, 1, 3], {1})
    first = rating.backup(conn, keep=2)
    copy = sqlite3.connect(first)
    assert copy.execute("SELECT COUNT(*) FROM batch_jokes WHERE rank IS NOT NULL").fetchone()[0] == 3
    folder = first.parent
    assert len(list(folder.glob("ratings-*.jsonl"))) == 1
    assert json.loads(next(folder.glob("ratings-*.jsonl")).read_text().splitlines()[0])["alias"] == "Otter"
    for stamp in ("20200101T000000Z", "20200102T000000Z"):  # two older copies
        (folder / f"rating-{stamp}.db").write_bytes(b"")
    rating.backup(conn, keep=2)
    assert len(list(folder.glob("rating-*.db"))) == 2
    (folder / "rating-20200103T000000Z.db").write_bytes(b"")  # a third old copy
    with pytest.raises(ValueError):
        rating.backup(conn, keep=0)
    rating.backup(conn)  # by default nothing is deleted
    assert len(list(folder.glob("rating-*.db"))) == 3


def test_sync_refuses_without_friends_file(world):
    result = CliRunner().invoke(cli.app, ["friends", "sync"])
    assert result.exit_code != 0 and "refusing" in result.output


def test_friends_remove():
    data = {"Otter": {"xmas-en": "a", "xmas-hu": "b"}, "Fox": {"xmas-en": "c"}}
    assert friends.remove(data, "otter", ["xmas-hu"]) == ["xmas-hu"]
    assert data["Otter"] == {"xmas-en": "a"}
    assert friends.remove(data, "Otter") == ["xmas-en"]
    assert "Otter" not in data and "Fox" in data
    with pytest.raises(ValueError):
        friends.remove(data, "Otter")
    with pytest.raises(ValueError):
        friends.remove(data, "Fox", ["xmas-nl"])
    assert data["Fox"] == {"xmas-en": "c"}


def test_reset_ratings(world):
    catalog, conn, _ = world
    run = lambda *args: CliRunner().invoke(cli.app, list(args))
    rating.assign_batch(conn, catalog, "Otter", "xmas-en", [1, 3, 4])
    rating.submit_batch(conn, "Otter", "xmas-en", 1, [4, 1, 3], {1})
    rating.assign_batch(conn, catalog, "Fox", "xmas-en", [1])
    path = rating.DB_PATH.parent
    rating.backup(conn)
    assert run("reset-ratings", "-a", "Otter", "--yes").exit_code != 0  # Fox's batch looks real
    assert len(rows(conn)) == 4 and (path / "ratings.jsonl").exists()
    conn.execute("DELETE FROM batch_jokes WHERE batch_id=2")
    conn.execute("DELETE FROM batches WHERE id=2")
    conn.commit()
    assert "Nothing deleted" in run("reset-ratings", "-a", "otter").output
    assert len(rows(conn)) == 3
    assert run("reset-ratings", "-a", "otter", "--yes").exit_code == 0
    assert rows(conn) == []
    assert not (path / "ratings.jsonl").exists() and not (path / "backups").exists()


def test_import_people_and_links(world, tmp_path):
    from jokes import people

    run = lambda *args: CliRunner().invoke(cli.app, list(args))
    csv_path = tmp_path / "people.csv"
    csv_path.write_text("﻿Name;Languages;Alias;Note\nAnna K.;hu en;;x\nHans;de;;\nFox's friend;nl, hu;;\n", encoding="utf-8")
    result = run("friends", "import", str(csv_path))
    assert result.exit_code == 0, result.output
    data = friends.load()
    table = people.read(csv_path)  # aliases were written back; delimiter, BOM and note kept
    assert table.delimiter == ";" and table.bom and table.fields == ["name", "languages", "alias", "note"]
    aliases = [r["alias"] for r in table.rows]
    assert len(set(aliases)) == 3 and set(aliases) == set(data)
    assert set(data[aliases[0]]) == {"xmas-hu", "xmas-en"} and set(data[aliases[1]]) == {"xmas-de"}
    assert set(data[aliases[2]]) == {"xmas-nl", "xmas-hu"}

    before = (csv_path.read_text(encoding="utf-8"), dict(data))
    assert run("friends", "import", str(csv_path)).exit_code == 0  # again: nothing changes
    assert (csv_path.read_text(encoding="utf-8"), friends.load()) == before

    csv_path.write_text(csv_path.read_text(encoding="utf-8") + "Eva;hu fr;;\n", encoding="utf-8")
    bad = run("friends", "import", str(csv_path))
    assert bad.exit_code != 0 and "'fr'" in bad.output and "Eva" in bad.output
    assert friends.load() == before[1]  # all or nothing

    out = run("links", "--csv", str(csv_path)).output  # the real config has the public_url
    assert f"hu  https://vicc.50.hu/e/xmas-hu/{data[aliases[0]]['xmas-hu']}" in out
    assert f"en  https://vicc.50.hu/e/xmas-en/{data[aliases[0]]['xmas-en']}" in out
    assert "Eva (no alias yet)" in out and "missing" in out
    assert "Szia Anna K.!" in run("links", "--csv", str(csv_path), "--message").output


def test_import_needs_an_alias_column(world, tmp_path):
    csv_path = tmp_path / "people.csv"
    csv_path.write_text("name,languages\nAnna,hu\n", encoding="utf-8")
    result = CliRunner().invoke(cli.app, ["friends", "import", str(csv_path)])
    assert result.exit_code != 0 and "alias" in result.output
    assert csv_path.read_text(encoding="utf-8") == "name,languages\nAnna,hu\n" and friends.load() == {}


def test_import_rejects_duplicate_and_unknown_aliases(world, tmp_path):
    from jokes import people

    table = people.Table(
        [{"name": "A", "languages": "en", "alias": "otter"}, {"name": "B", "languages": "en", "alias": "Otter"},
         {"name": "C", "languages": "en", "alias": "Robert"}],
        ["name", "languages", "alias"],
    )
    with pytest.raises(ValueError) as e:
        people.import_people(table, {}, {"en": "xmas-en"})
    assert "already used by A" in str(e.value) and "Robert" in str(e.value)


def test_greeting_in_the_main_language():
    from jokes import people

    one = people.greeting("Anna", "Fox", [("hu", "https://x/e/xmas-hu/t")])
    assert one.startswith("Szia Anna!") and "másik link" not in one
    assert "\n\nhttps://x/e/xmas-hu/t\n\n" in one and "Fox néven szerepelsz" in one
    two = people.greeting("Anna", "Fox", [("de", "https://x/d"), ("en", "https://x/e")])
    assert two.startswith("Hallo Anna!") and "\n\nDeutsch: https://x/d\nEnglish: https://x/e\n\n" in two
    assert "erscheinst du als Fox" in two and "freiwillig" in two
    assert people.greeting("Anna", "Fox", [("hu", None)]) == ""


def test_animal_aliases_are_unique_capitalized_words():
    assert len(friends.ANIMALS) == 100 and len(set(friends.ANIMALS)) == 100
    assert all(a.isalpha() and a == a.capitalize() for a in friends.ANIMALS)
