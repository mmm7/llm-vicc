import json
import random
import re
from collections import Counter
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from jokes import cli, db, judge
from jokes.config import load


@pytest.fixture(scope="module")
def catalog():
    return judge.open_catalog(db.DB_PATH)


@pytest.fixture
def design(catalog, tmp_path):
    judge.make_design(catalog, "xmas-en", 4, 5, 1, path=tmp_path / "d.json")
    return judge.load_design(tmp_path / "d.json")


class Fake:
    """An OpenAI-like client. `answer(prompt)` returns the reply text, or raises."""

    def __init__(self, answer):
        self.answer, self.calls = answer, 0
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, model, messages):
        self.calls += 1
        text = self.answer(messages[0]["content"])
        usage = SimpleNamespace(model_dump=lambda: {"completion_tokens": 7})
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=text), finish_reason="stop")],
            usage=usage, model=model,
        )


def in_order(prompt):  # ranks the jokes as shown, and laughs at the first
    labels = re.findall(r"^([A-J])\)$", prompt, re.M)
    return json.dumps({"ranking": labels, "laughed": labels[:1]})


def test_batches_are_balanced_distinct_and_reproducible(catalog):
    keys = list(judge.pool(catalog, "xmas-en"))
    a = judge.draw_batches(keys, 20, 5, random.Random(1))
    assert a == judge.draw_batches(keys, 20, 5, random.Random(1)) != judge.draw_batches(keys, 20, 5, random.Random(2))
    counts = Counter(k for batch in a for k in batch)
    assert set(counts) == set(keys) and set(counts.values()) == {20}  # 33 × 20 = 132 × 5
    assert all(len(batch) == 5 == len(set(batch)) for batch in a)


def test_uneven_pool_still_gives_full_distinct_batches():
    keys = [f"j{i}" for i in range(12)]  # 12 × 3 = 36, not a multiple of 5
    for seed in range(30):
        batches = judge.draw_batches(keys, 3, 5, random.Random(seed))
        assert all(len(b) == 5 == len(set(b)) for b in batches)
        counts = Counter(k for b in batches for k in b)
        assert min(counts.values()) == 3 and max(counts.values()) <= 4


def test_design_is_saved_once(catalog, tmp_path):
    path = tmp_path / "d.json"
    d = judge.make_design(catalog, "xmas-en", 2, 5, 1, path=path)
    assert judge.load_design(path)["xmas-en"]["batches"] == d["batches"]
    assert all(set(b) <= set(d["jokes"]) for b in d["batches"])
    with pytest.raises(ValueError, match="already has a design"):
        judge.make_design(catalog, "xmas-en", 2, 5, 1, path=path)
    assert judge.make_design(catalog, "xmas-en", 3, 5, 1, path=path, force=True)["k"] == 3


def test_prompt_labels_and_languages():
    prompt, labels = judge.build_prompt("de", ["eins", "zwei", "drei", "vier", "fünf"])
    assert labels == list("ABCDE") and "Witze" in prompt and "C)\ndrei" in prompt
    assert "Funniest" not in prompt and "funniest" in judge.build_prompt("en", ["x"] * 5)[0]
    with pytest.raises(ValueError, match="No judging prompt"):
        judge.build_prompt("nl", ["x"] * 5)


L = list("ABCDE")


@pytest.mark.parametrize("reply,expected", [
    ('{"ranking": ["C","A","E","B","D"], "laughed": ["C"]}', (list("CAEBD"), ["C"])),
    ('```json\n{"ranking": ["c", "a)", "e", "b.", "d"]}\n```', (list("CAEBD"), [])),
    ('<think>hmm {"x": 1}</think>Sure! {"ranking": ["A","B","C","D","E"], "laughed": []} Done.', (L, [])),
])
def test_parse_accepts(reply, expected):
    assert judge.parse_answer(reply, L) == expected


@pytest.mark.parametrize("reply", [
    "I think C is best.",
    '{"ranking": ["A","B","C","D"]}',  # one missing
    '{"ranking": ["A","B","C","D","D"]}',
    '{"ranking": ["A","B","C","D","F"]}',
    '{"ranking": "ABCDE"}',
    '{"ranking": ["A","B","C","D","E"], "laughed": ["Z"]}',
    '{"ranking": ["A","B","C","D","E"], "laughed": ["A","A"]}',
    '{"ranking": ["A","B",}',
])
def test_parse_rejects(reply):
    with pytest.raises(ValueError):
        judge.parse_answer(reply, L)


def run(design, client, tmp_path, **kw):
    return judge.run(client, ["m1"], {"xmas-en": "en"}, {"xmas-en": design["xmas-en"]},
                     log_path=tmp_path / "log.jsonl", echo=lambda s: None, **kw)


def test_run_logs_resumes_and_maps_labels_to_jokes(design, tmp_path):
    d = design["xmas-en"]
    n = len(d["batches"])
    client = Fake(in_order)
    assert run(design, client, tmp_path, limit=10) == 10
    assert run(design, client, tmp_path) == n - 10  # resumes where it stopped
    assert run(design, client, tmp_path) == 0 and client.calls == n
    records = judge.read_log(tmp_path / "log.jsonl")
    assert len(records) == n
    r = records[0]
    assert r["ranking"] == r["order"] == d["batches"][r["batch"]] and r["laughed"] == r["order"][:1]
    assert d["jokes"][r["order"][0]]["text"] in r["prompt"] and "Otter" not in r["prompt"]
    assert r["usage"] == {"completion_tokens": 7} and r["error"] is None


def test_unreadable_answers_are_logged_and_retried_only_on_request(design, tmp_path):
    n = len(design["xmas-en"]["batches"])
    assert run(design, Fake(lambda p: "no idea"), tmp_path) == n
    assert all(r["error"] and r["ranking"] is None for r in judge.read_log(tmp_path / "log.jsonl"))
    assert run(design, Fake(in_order), tmp_path) == 0
    assert run(design, Fake(in_order), tmp_path, retry_failed=True) == n
    rows = judge.status(design, judge.read_log(tmp_path / "log.jsonl"))
    assert (rows[0]["ok"], rows[0]["failed"], rows[0]["total"]) == (n, 0, n)


def test_api_errors_are_not_logged_and_stop_the_run(design, tmp_path):
    def boom(prompt):
        raise ConnectionError("model not found")

    with pytest.raises(RuntimeError, match="in a row failed"):
        run(design, Fake(boom), tmp_path)
    assert judge.read_log(tmp_path / "log.jsonl") == []
    assert run(design, Fake(in_order), tmp_path) == len(design["xmas-en"]["batches"])


def test_parallel_workers_and_repeats(design, tmp_path):
    n = len(design["xmas-en"]["batches"])
    assert run(design, Fake(in_order), tmp_path, workers=4, repeats=2) == 2 * n
    keys = {(r["batch"], r["rep"]) for r in judge.read_log(tmp_path / "log.jsonl")}
    assert len(keys) == 2 * n


def test_status_numbers_and_stale_judgments(design, tmp_path):
    run(design, Fake(in_order), tmp_path)
    log = judge.read_log(tmp_path / "log.jsonl")
    row = judge.status(design, log)[0]
    assert row["first_on_top"] == 1.0 and row["laugh_rate"] == pytest.approx(0.2) and row["tokens"] == 7 * len(log)
    new = json.loads(json.dumps(design))
    new["xmas-en"]["batches"][0] = list(reversed(new["xmas-en"]["batches"][0]))  # a different design
    row = judge.status(new, log)[0]
    assert row["stale"] == 1 and row["ok"] == len(log) - 1


def test_cli(catalog, tmp_path, monkeypatch):
    monkeypatch.setattr(judge, "DESIGN_PATH", tmp_path / "d.json")
    monkeypatch.setattr(judge, "LOG_PATH", tmp_path / "log.jsonl")
    monkeypatch.setattr(cli, "client", lambda c: Fake(in_order))
    call = lambda *a: CliRunner().invoke(cli.app, ["judge", *a])
    assert "No design" in call("run", "-m", "m1").output
    out = call("design", "-e", "xmas-en", "-k", "2").output
    assert "33 jokes × 2 → 14 batches" in out  # 66 appearances → 70 → 14 batches of 5
    assert call("design", "-e", "xmas-en").exit_code != 0  # already designed
    assert call("design", "-e", "xmas-nl").exit_code != 0  # no prompt in that language
    result = call("run", "-m", "m1", "--limit", "5")
    assert result.exit_code == 0 and "5 judgments added" in result.output
    out = call("status").output
    assert "m1" in out and "5/14" in out and "1st→top" in out


def test_extending_a_design_keeps_every_batch_and_judgment(catalog, tmp_path):
    path = tmp_path / "d.json"
    first = judge.make_design(catalog, "xmas-en", 2, 5, 1, path=path)
    old = [b[:] for b in first["batches"]]
    d = judge.extend_design("xmas-en", 3, path=path)
    assert d["k"] == 5 and d["batches"][: len(old)] == old and len(d["batches"]) == len(old) + 20    # 33 × 3 = 99 → 100 → 20 batches
    assert judge.load_design(path)["xmas-en"]["batches"] == d["batches"]
    assert d["extended"][0]["first_batch"] == len(old) and d["extended"][0]["added_k"] == 3
    new_block = Counter(k for b in d["batches"][len(old):] for k in b)
    assert set(new_block) == set(d["jokes"]) and min(new_block.values()) == 3 and max(new_block.values()) <= 4
    assert all(len(b) == 5 == len(set(b)) for b in d["batches"])
    assert judge.extend_design("xmas-en", 3, path=path)["batches"][: len(d["batches"])] == d["batches"]  # again
    with pytest.raises(ValueError, match="no design"):
        judge.extend_design("xmas-hu", 3, path=path)


def test_judgments_survive_an_extension(design, tmp_path):
    n = len(design["xmas-en"]["batches"])
    log = tmp_path / "log.jsonl"
    judge.run(Fake(in_order), ["m1"], {"xmas-en": "en"}, design, log_path=log, echo=lambda s: None)
    path = tmp_path / "d.json"  # the `design` fixture saved here
    bigger = judge.extend_design("xmas-en", 2, path=path)
    client = Fake(in_order)
    added = judge.run(client, ["m1"], {"xmas-en": "en"}, judge.load_design(path), log_path=log, echo=lambda s: None)
    assert added == len(bigger["batches"]) - n == client.calls  # only the new batches
    row = judge.status(judge.load_design(path), judge.read_log(log))[0]
    assert (row["ok"], row["stale"], row["total"]) == (len(bigger["batches"]), 0, len(bigger["batches"]))


def test_cli_add_k(catalog, tmp_path, monkeypatch):
    monkeypatch.setattr(judge, "DESIGN_PATH", tmp_path / "d.json")
    call = lambda *a: CliRunner().invoke(cli.app, ["judge", *a])
    assert call("design", "--add-k", "2", "-e", "xmas-en").exit_code != 0
    call("design", "-e", "xmas-en", "-k", "2")
    out = call("design", "--add-k", "3", "-e", "xmas-en").output
    assert "+3 appearances" in out and "34 batches, k=5" in out
    assert call("design", "--add-k", "3", "--force", "-e", "xmas-en").exit_code != 0


def test_strip_reasoning_keeps_everything_else(tmp_path):
    full = tmp_path / "full.jsonl"
    recs = [
        {"judge": "m", "batch": 0, "reasoning": "hmm " * 50, "response": "{}", "ranking": ["a", "b"], "usage": {"completion_tokens": 3}},
        {"judge": "m", "batch": 1, "reasoning": None, "response": "é", "ranking": None, "error": "x"},
    ]
    full.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs) + "\n", encoding="utf-8")
    out = tmp_path / "public.jsonl"
    stats = judge.strip_reasoning(full, out)
    got = judge.read_log(out)
    assert stats["records"] == 2 and stats["dropped_bytes"] == 200 and stats["size_bytes"] < full.stat().st_size
    assert [{**r, "reasoning": None} for r in recs] == got        # only the reasoning differs
    assert all(r["reasoning"] is None for r in got) and "hmm" not in out.read_text(encoding="utf-8")
    assert not (tmp_path / "public.jsonl.tmp").exists()
    judge.strip_reasoning(out, out)                               # the same file: allowed in the library, idempotent
    assert judge.read_log(out) == got


def test_cli_strip(tmp_path):
    full = tmp_path / "full.jsonl"
    full.write_text(json.dumps({"reasoning": "long", "x": 1}) + "\n", encoding="utf-8")
    runner = CliRunner()
    ok = runner.invoke(cli.app, ["judge", "strip", "--src", str(full), "--dst", str(tmp_path / "p.jsonl")])
    assert ok.exit_code == 0 and "1 records" in ok.output
    assert runner.invoke(cli.app, ["judge", "strip", "--src", str(full), "--dst", str(full)]).exit_code != 0
    assert runner.invoke(cli.app, ["judge", "strip", "--src", str(tmp_path / "none")]).exit_code != 0


def test_friends_design_keeps_the_friends_batches_and_their_order():
    design = {"xmas-en": {"jokes": {"a": {}, "b": {}, "c": {}}, "batch_size": 3, "batches": []}}
    rows = [
        {"event": "xmas-en", "alias": "Owl", "batch_no": "1", "position": "2", "joke_key": "b"},
        {"event": "xmas-en", "alias": "Owl", "batch_no": "1", "position": "1", "joke_key": "a"},
        {"event": "xmas-en", "alias": "Owl", "batch_no": "1", "position": "3", "joke_key": "c"},
        {"event": "xmas-en", "alias": "Fox", "batch_no": "1", "position": "1", "joke_key": "c"},
    ]
    d = judge.friends_design(rows, design)["xmas-en"]
    assert d["batches"] == [["c"], ["a", "b", "c"]] and d["who"] == [["Fox", 1], ["Owl", 1]]
    with pytest.raises(ValueError):
        judge.friends_design([{**rows[0], "joke_key": "zzz"}], design)
