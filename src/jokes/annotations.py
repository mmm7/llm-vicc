"""Manual decisions about generations, kept in a tracked, human-readable file.

data/annotations.json is the source of truth for everything the admin decides by hand
(exclusions, text edits). Entries are keyed by the stable generation key
('<conversation>#<ordinal>', e.g. 'xmas-hu/mistral-small-24b/0#1'), never by a
database id, so they survive rebuilding the database.

    {"generations": {"<key>": {"excluded": true, "reason": "refusal"},
                     "<key>": {"text": "replacement text"},
                     "<key>": {"rate_event": "xmas-hu"}},   # rate it in another event's pool
     "groups": [["<canonical key>", "<key>", ...]]}

`rate_event` moves a generation into another event's rating pool (e.g. a Hungarian reply to an
English prompt). The generation keeps its own `event`/`language` for the analysis.

A group lists generation keys that are the same joke; the first one is the canonical wording.
"""

from __future__ import annotations

import json
from pathlib import Path

from jokes.config import DATA_DIR

PATH = DATA_DIR / "annotations.json"


def load(path: Path = PATH) -> dict:
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    data.setdefault("generations", {})
    data.setdefault("groups", [])
    return data


def save(data: dict, path: Path = PATH) -> None:
    """Stable formatting (sorted keys, no escaping) so git diffs show real changes only."""
    data["generations"] = {k: v for k, v in data["generations"].items() if v}  # drop empty entries
    data["groups"] = sorted(g for g in data["groups"] if len(g) > 1)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def set_excluded(data: dict, key: str, reason: str | None) -> None:
    """reason=None includes the generation again."""
    entry = data["generations"].setdefault(key, {})
    if reason is None:
        entry.pop("excluded", None)
        entry.pop("reason", None)
    else:
        entry["excluded"] = True
        entry["reason"] = reason


def set_rate_event(data: dict, key: str, event: str | None) -> None:
    """Rate this generation in `event`'s pool. event=None drops the move."""
    entry = data["generations"].setdefault(key, {})
    if event is None:
        entry.pop("rate_event", None)
    else:
        entry["rate_event"] = event


def set_text(data: dict, key: str, text: str | None) -> None:
    """text=None drops the edit."""
    entry = data["generations"].setdefault(key, {})
    if text is None:
        entry.pop("text", None)
    else:
        entry["text"] = text
