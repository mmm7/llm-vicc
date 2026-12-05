"""Collect jokes: one multi-turn conversation per (model, event, conversation #).

Every model reply is appended to data/generations.jsonl as one record. That log is
the source of truth: an interrupted run resumes by replaying each conversation's
existing turns from the log and continuing from the next ordinal.
"""

from __future__ import annotations

import json
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from openai import OpenAI

from jokes.config import DATA_DIR, Config, Event
from jokes.text import strip_think

LOG_PATH = DATA_DIR / "generations.jsonl"


def conversation_id(event: str, model: str, idx: int) -> str:
    return f"{event}/{model}/{idx}"


def load_log(path: Path = LOG_PATH) -> dict[str, list[dict]]:
    """Existing records grouped by conversation id, sorted by ordinal.

    Each record gets `line`, its 1-based line number in the log: the stable generation id.
    """
    convs: dict[str, list[dict]] = defaultdict(list)
    if path.exists():
        # split on "\n" only: splitlines() would also split on U+2028 etc. inside a reply
        for number, line in enumerate(path.read_text(encoding="utf-8").split("\n"), start=1):
            if line.strip():
                rec = json.loads(line)
                rec["line"] = number
                convs[rec["conversation"]].append(rec)
    for recs in convs.values():
        recs.sort(key=lambda r: r["ordinal"])
    return convs


def history(records: list[dict]) -> list[dict]:
    """Rebuild chat messages from logged turns (reasoning stripped, as chat templates do)."""
    messages = []
    for r in records:
        messages.append({"role": "user", "content": r["prompt"]})
        messages.append({"role": "assistant", "content": strip_think(r["response"])})
    return messages


def run(
    cfg: Config,
    client: OpenAI,
    events: list[Event],
    models: list[str] | None = None,
    jokes_per_conversation: int | None = None,
    conversations: int | None = None,
    echo: Callable[[str], None] = print,
) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    log = load_log()

    # `models`, `jokes_per_conversation` and `conversations` override every event's own settings.
    # Model-major order: each model is loaded once and serves every event that includes it.
    for model in models or list(dict.fromkeys(m for e in events for m in e.models)):
        for event in events:
            if not models and model not in event.models:
                continue
            wanted = jokes_per_conversation or event.jokes_per_conversation
            for idx in range(conversations or event.conversations):
                cid = conversation_id(event.name, model, idx)
                done = log.get(cid, [])
                if len(done) >= wanted:
                    continue
                echo(f"\n=== {cid}  (have {len(done)}/{wanted})")
                messages = history(done)

                for ordinal in range(len(done) + 1, wanted + 1):
                    prompt = event.first_prompt if ordinal == 1 else event.more_prompt
                    messages.append({"role": "user", "content": prompt})
                    t0 = time.monotonic()
                    try:
                        resp = client.chat.completions.create(model=model, messages=messages)
                    except Exception as e:  # noqa: BLE001 - log and move to the next conversation
                        echo(f"  !! #{ordinal} failed: {e}")
                        break
                    latency = time.monotonic() - t0

                    msg = resp.choices[0].message
                    content = msg.content or ""
                    # LiteLLM may return reasoning separately rather than inline <think> tags.
                    reasoning = getattr(msg, "reasoning_content", None)
                    usage = resp.usage.model_dump() if resp.usage else None

                    rec = {
                        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        "event": event.name,
                        "language": event.language,
                        "model": model,
                        "conversation": cid,
                        "ordinal": ordinal,
                        "prompt": prompt,
                        "response": content,
                        "reasoning": reasoning,
                        "finish_reason": resp.choices[0].finish_reason,
                        "usage": usage,
                        "latency_s": round(latency, 2),
                        "served_model": resp.model,
                    }
                    with LOG_PATH.open("a", encoding="utf-8") as f:
                        f.write(json.dumps(rec, ensure_ascii=False) + "\n")

                    messages.append({"role": "assistant", "content": strip_think(content)})
                    shown = strip_think(content).replace("\n", "\n      ")
                    echo(f"  #{ordinal} ({latency:.1f}s) {shown}")
