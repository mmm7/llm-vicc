"""LLMs as raters: the same task the friends have, many more batches, stored apart.

`design` draws, once per event, a fixed set of batches (each joke K times, never twice in a
batch, in random positions) into data/judge_batches.json. `run` shows those batches to a model
and appends every reply to data/judgments.jsonl, resumably. Nothing here touches rating.db, and
a judge sees only the joke texts: no model names, no aliases, no human ratings.
See DESIGN.md, "LLM judges".
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import sqlite3
import time
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

from openai import OpenAI

from jokes import db
from jokes.config import DATA_DIR
from jokes.text import strip_think

DESIGN_PATH = DATA_DIR / "judge_batches.json"
FRIENDS_DESIGN_PATH = DATA_DIR / "judge_batches_friends.json"  # the friends' own batches, for the humans-against-AIs section
LOG_PATH = DATA_DIR / "judgments.jsonl"
LABELS = "ABCDEFGHIJ"
MAX_API_FAILURES_IN_A_ROW = 5

# The judging prompt is fixed before any result is looked at; changing it starts a new study.
# The letters in the example are not an answer; "laughed" is an empty list so it primes nothing.
PROMPTS = {
    "en": (
        "Here are {n} jokes, labelled {labels}. Put them in order from funniest to least funny. "
        "Also say which of them, if any, actually made you laugh. Many of the jokes are bad or "
        "written in broken language: judge them as they are.\n\n"
        "Answer with JSON only, in this form (the letters are just an example): "
        '{{"ranking": {example}, "laughed": []}}\n\n'
    ),
    "hu": (
        "Itt van {n} vicc, {labels} betűkkel jelölve. Tedd őket sorrendbe a legviccesebbtől a "
        "legkevésbé viccesig. Add meg azt is, hogy melyik vicc nevettetett meg tényleg (ha egyik "
        "sem, akkor egyik sem). Sok vicc rossz, vagy hibás nyelvezetű: úgy értékeld őket, ahogy "
        "vannak.\n\n"
        "Csak JSON-nal válaszolj, ilyen alakban (a betűk csak példák): "
        '{{"ranking": {example}, "laughed": []}}\n\n'
    ),
    "de": (
        "Hier sind {n} Witze, mit {labels} bezeichnet. Bringe sie in eine Reihenfolge, vom "
        "lustigsten zum am wenigsten lustigen. Gib außerdem an, welche Witze dich tatsächlich zum "
        "Lachen gebracht haben (gegebenenfalls keinen). Viele Witze sind schlecht oder sprachlich "
        "fehlerhaft: bewerte sie so, wie sie sind.\n\n"
        "Antworte nur mit JSON in dieser Form (die Buchstaben sind nur ein Beispiel): "
        '{{"ranking": {example}, "laughed": []}}\n\n'
    ),
}


# ---- the design ------------------------------------------------------------------------------


def open_catalog(path: Path | None = None) -> sqlite3.Connection:
    path = Path(path or db.DB_PATH)
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def pool(catalog: sqlite3.Connection, event: str) -> dict[str, dict]:
    """The event's unique jokes today, by the generation key of the shown wording."""
    jokes = {}
    for j in catalog.execute(
        """SELECT j.id, j.canonical_text, g.key FROM jokes j
           JOIN generations g ON g.id = j.canonical_generation_id WHERE j.event=? ORDER BY j.id""",
        (event,),
    ):
        members = [r[0] for r in catalog.execute("SELECT key FROM generations WHERE joke_id=? ORDER BY id", (j["id"],))]
        jokes[j["key"]] = {"text": j["canonical_text"], "members": members}
    return jokes


def draw_batches(keys: list[str], k: int, batch_size: int, rng: random.Random) -> list[list[str]]:
    """Every joke k times (a few get one more to fill the last batch), never twice in a batch."""
    if len(keys) < batch_size:
        raise ValueError(f"Only {len(keys)} jokes; need at least {batch_size}.")
    seq: list[str] = []
    for _ in range(k):
        perm = keys[:]
        rng.shuffle(perm)
        seq += perm
    if len(seq) % batch_size:  # a few jokes get one more appearance, to fill the last batch
        perm = keys[:]
        rng.shuffle(perm)
        seq += perm[: -len(seq) % batch_size]
    chunks = [seq[i : i + batch_size] for i in range(0, len(seq), batch_size)]

    def repeated(chunk: list[str]) -> int | None:
        seen = set()
        for i, x in enumerate(chunk):
            if x in seen:
                return i
            seen.add(x)
        return None

    for c, chunk in enumerate(chunks):  # repair repeats where one shuffle ends and the next begins
        while (i := repeated(chunk)) is not None:
            for d, other in enumerate(chunks):
                swap = next((j for j, y in enumerate(other) if d != c and y not in chunk and chunk[i] not in other), None)
                if swap is not None:
                    chunk[i], other[swap] = other[swap], chunk[i]
                    break
            else:
                raise ValueError("Could not arrange the batches without a repeated joke.")
    return chunks


def batch_hash(keys: list[str]) -> str:
    return hashlib.sha1("\n".join(keys).encode()).hexdigest()[:12]


def load_design(path: Path | None = None) -> dict:
    path = Path(path or DESIGN_PATH)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def make_design(
    catalog: sqlite3.Connection, event: str, k: int, batch_size: int, seed: int, path: Path | None = None,
    force: bool = False,
) -> dict:
    """Draw and save the batches of one event. Refuses to replace an existing design."""
    path = Path(path or DESIGN_PATH)
    designs = load_design(path)
    if event in designs and not force:
        raise ValueError(f"{event} already has a design; --force replaces it and makes its judgments stale.")
    jokes = pool(catalog, event)
    batches = draw_batches(list(jokes), k, batch_size, random.Random(f"{seed}/{event}"))
    designs[event] = {
        "seed": seed, "k": k, "batch_size": batch_size,
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "jokes": jokes, "batches": batches,
    }
    save_design(designs, path)
    return designs[event]


def save_design(designs: dict, path: Path | None = None) -> None:
    path = Path(path or DESIGN_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(designs, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def friends_design(rows: list[dict], design: dict) -> dict:
    """The batches the friends actually saw, in the shape of a design, so that `run` can show them to a judge.

    One batch per (event, alias, batch_no), the jokes in the order of the friends' screen. `jokes` is the
    pool of the main design; `who` says whose batch each one was (aliases only).
    """
    by_batch: dict[tuple, list[dict]] = {}
    for r in rows:
        by_batch.setdefault((r["event"], r["alias"], int(r["batch_no"])), []).append(r)
    out: dict = {}
    for (event, alias, no), items in sorted(by_batch.items()):
        items.sort(key=lambda r: int(r["position"]))
        keys = [r["joke_key"] for r in items]
        missing = [k for k in keys if k not in design[event]["jokes"]]
        if missing:
            raise ValueError(f"{event}: jokes the main design does not have: {missing}")
        e = out.setdefault(event, {"jokes": design[event]["jokes"], "batch_size": design[event]["batch_size"], "batches": [], "who": []})
        e["batches"].append(keys)
        e["who"].append([alias, no])
    return out


def extend_design(event: str, add_k: int, path: Path | None = None) -> dict:
    """Append batches in which every joke of the design appears `add_k` more times.

    The existing batches are not touched, so judgments already made stay valid and `run`
    just continues with the new ones. Each new block is balanced on its own.
    """
    designs = load_design(path)
    if event not in designs:
        raise ValueError(f"{event} has no design yet; make one first.")
    d = designs[event]
    block = draw_batches(list(d["jokes"]), add_k, d["batch_size"], random.Random(f"{d['seed']}/{event}/{d['k']}"))
    d.setdefault("extended", []).append({
        "first_batch": len(d["batches"]), "added_k": add_k,
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    })
    d["batches"] += block
    d["k"] += add_k
    save_design(designs, path)
    return d


# ---- prompt and answer -----------------------------------------------------------------------


def build_prompt(language: str, texts: list[str]) -> tuple[str, list[str]]:
    """(prompt, labels): the jokes in the given order, labelled A, B, C, …"""
    if language not in PROMPTS:
        raise ValueError(f"No judging prompt for {language!r}; have {', '.join(PROMPTS)}.")
    labels = list(LABELS[: len(texts)])
    example = labels[2:] + labels[:2]
    head = PROMPTS[language].format(n=len(texts), labels=", ".join(labels), example=json.dumps(example))
    return head + "\n\n".join(f"{label})\n{text}" for label, text in zip(labels, texts, strict=True)), labels


def parse_answer(reply: str, labels: list[str]) -> tuple[list[str], list[str]]:
    """(ranking, laughed) as labels, funniest first. Raises ValueError saying what is wrong."""
    text = strip_think(reply)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object in the reply")
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError as e:
        raise ValueError(f"invalid JSON: {e.msg}") from None

    def labels_of(value, name) -> list[str]:
        if not isinstance(value, list):
            raise ValueError(f'"{name}" is not a list')
        return [re.sub(r"[\s\).:]+$", "", str(x).strip()).upper() for x in value]

    ranking = labels_of(data.get("ranking"), "ranking")
    if sorted(ranking) != sorted(labels):
        raise ValueError(f"ranking {ranking} is not an order of {labels}")
    laughed = labels_of(data.get("laughed", []), "laughed")
    if len(set(laughed)) != len(laughed) or not set(laughed) <= set(labels):
        raise ValueError(f"laughed {laughed} is not a subset of {labels}")
    return ranking, laughed


# ---- running ---------------------------------------------------------------------------------


def read_log(path: Path | None = None) -> list[dict]:
    path = Path(path or LOG_PATH)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line.strip()]


def latest(records: list[dict]) -> dict[tuple, dict]:
    """The newest record of each (judge, event, batch, rep); a retry replaces a failure."""
    return {(r["judge"], r["event"], r["batch"], r["rep"]): r for r in records}


def ask(
    client: OpenAI, judge: str, event: str, language: str, design: dict, batch: int, rep: int
) -> dict:
    """One judgment: send one batch, return the record to log. API errors propagate."""
    keys = design["batches"][batch]
    prompt, labels = build_prompt(language, [design["jokes"][k]["text"] for k in keys])
    t0 = time.monotonic()
    resp = client.chat.completions.create(model=judge, messages=[{"role": "user", "content": prompt}])
    latency = time.monotonic() - t0
    msg = resp.choices[0].message
    content = msg.content or ""
    rec = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "judge": judge, "event": event, "language": language, "batch": batch, "rep": rep,
        "batch_hash": batch_hash(keys), "order": keys, "prompt": prompt, "response": content,
        "reasoning": getattr(msg, "reasoning_content", None),
        "finish_reason": resp.choices[0].finish_reason,
        "usage": resp.usage.model_dump() if resp.usage else None,
        "latency_s": round(latency, 2), "served_model": resp.model,
        "ranking": None, "laughed": None, "error": None,
    }
    try:
        ranking, laughed = parse_answer(content, labels)
        by_label = dict(zip(labels, keys, strict=True))
        rec["ranking"] = [by_label[x] for x in ranking]
        rec["laughed"] = [by_label[x] for x in laughed]
    except ValueError as e:
        rec["error"] = str(e)
    return rec


def run(
    client: OpenAI,
    judges: list[str],
    events: dict[str, str],  # event -> language
    design: dict,
    repeats: int = 1,
    workers: int = 1,
    limit: int | None = None,
    retry_failed: bool = False,
    log_path: Path | None = None,
    echo: Callable[[str], None] = print,
) -> int:
    """Run the missing judgments, model by model. Returns how many were added to the log."""
    log_path = Path(log_path or LOG_PATH)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    added = 0
    for judge in judges:
        existing = latest(read_log(log_path))
        todo = []
        for event, language in events.items():
            d = design[event]
            for rep in range(repeats):
                for batch, keys in enumerate(d["batches"]):
                    old = existing.get((judge, event, batch, rep))
                    if old and old["batch_hash"] == batch_hash(keys) and (old["error"] is None or not retry_failed):
                        continue
                    todo.append((event, language, batch, rep))
        if limit is not None:
            todo = todo[: max(limit - added, 0)]
        echo(f"\n=== {judge}: {len(todo)} to do")
        failures = 0
        with ThreadPoolExecutor(max_workers=max(workers, 1)) as pool_:
            futures = {
                pool_.submit(ask, client, judge, event, language, design[event], batch, rep): (event, batch, rep)
                for event, language, batch, rep in todo
            }
            try:
                for n, future in enumerate(as_completed(futures), start=1):
                    event, batch, rep = futures[future]
                    try:
                        rec = future.result()
                    except Exception as e:  # noqa: BLE001 - not logged: it is retried by the next run
                        failures += 1
                        echo(f"  !! {event} #{batch}.{rep} failed: {e}")
                        if failures >= MAX_API_FAILURES_IN_A_ROW:
                            raise RuntimeError(f"{judge}: {failures} calls in a row failed, stopping.") from e
                        continue
                    failures = 0
                    with log_path.open("a", encoding="utf-8") as f:
                        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    added += 1
                    echo(f"  [{n}/{len(todo)}] {event} #{batch}.{rep} ({rec['latency_s']}s) {rec['error'] or 'ok'}")
            finally:
                pool_.shutdown(wait=False, cancel_futures=True)
    return added


def strip_reasoning(src: Path, dst: Path) -> dict:
    """Write a copy of a judgment log without the models' reasoning, for committing.

    The reasoning is about half of the log and not needed to repeat any analysis: everything
    else stays as it was, and `reasoning` is kept as an empty field so the format is the same.
    The copy goes to a temporary file first and replaces `dst` only when it is complete, so
    `src` and `dst` can be the same file.
    """
    src, dst = Path(src), Path(dst)
    tmp = dst.with_name(dst.name + ".tmp")
    records = dropped = 0
    with src.open(encoding="utf-8") as fin, tmp.open("w", encoding="utf-8") as fout:
        for line in fin:
            if not line.strip():
                continue
            rec = json.loads(line)
            dropped += len((rec.get("reasoning") or "").encode())
            rec["reasoning"] = None
            fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
            records += 1
    tmp.replace(dst)
    return {"records": records, "dropped_bytes": dropped, "size_bytes": dst.stat().st_size}


# ---- status ----------------------------------------------------------------------------------


def status(design: dict, records: list[dict]) -> list[dict]:
    """One row per (judge, event): progress and the numbers worth watching in a pilot."""
    rows = defaultdict(lambda: defaultdict(float))
    reps: dict[tuple, int] = defaultdict(int)
    for (judge, event, batch, rep), r in latest(records).items():
        row = rows[(judge, event)]
        if event not in design or batch >= len(design[event]["batches"]) or \
                r["batch_hash"] != batch_hash(design[event]["batches"][batch]):
            row["stale"] += 1
            continue
        reps[(judge, event)] = max(reps[(judge, event)], rep + 1)
        if r["error"]:
            row["failed"] += 1
            continue
        row["ok"] += 1
        row["laughs"] += len(r["laughed"])
        row["shown"] += len(r["order"])
        row["first_on_top"] += r["ranking"][0] == r["order"][0]
        row["latency"] += r["latency_s"]
        row["tokens"] += (r["usage"] or {}).get("completion_tokens") or 0
    out = []
    for (judge, event), row in sorted(rows.items()):
        ok = row["ok"]
        total = len(design.get(event, {}).get("batches", [])) * max(reps[(judge, event)], 1)
        out.append({
            "judge": judge, "event": event, "ok": int(ok), "failed": int(row["failed"]),
            "stale": int(row["stale"]), "total": total,
            "laugh_rate": row["laughs"] / row["shown"] if row["shown"] else 0.0,
            "first_on_top": row["first_on_top"] / ok if ok else 0.0,
            "latency": row["latency"] / ok if ok else 0.0,
            "tokens": int(row["tokens"]),
        })
    return out
