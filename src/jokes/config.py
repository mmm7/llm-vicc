"""Load and validate config.toml."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# The container sets these: code in the image, everything else in a mounted directory.
CONFIG_PATH = Path(os.environ.get("JOKES_CONFIG") or ROOT / "config.toml")
DATA_DIR = Path(os.environ.get("JOKES_DATA_DIR") or ROOT / "data")


@dataclass(frozen=True)
class Event:
    name: str
    language: str
    first_prompt: str
    more_prompt: str
    max_share_per_friend: float
    models: list[str]
    conversations: int
    jokes_per_conversation: int


@dataclass(frozen=True)
class Config:
    base_url: str
    api_key: str
    timeout_s: float
    models: list[str]
    conversations: int
    jokes_per_conversation: int
    batch_size: int
    public_url: str
    report_url: str  # the published report; empty until it exists
    code_url: str  # the public repository; optional
    events: dict[str, Event]

    def event(self, name: str) -> Event:
        if name not in self.events:
            raise SystemExit(f"Unknown event {name!r}. Known: {', '.join(self.events)}")
        return self.events[name]


def load(path: Path = CONFIG_PATH) -> Config:
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    llm = raw["litellm"]
    if "models" in llm:
        raise SystemExit("config.toml: `models` ended up inside [litellm]; move it above the first [table].")
    gen = raw.get("generation", {})
    rating = raw.get("rating", {})
    site = raw.get("site", {})
    default_share = float(rating.get("max_share_per_friend", 0.5))
    models = list(raw.get("models", []))
    conversations = int(gen.get("conversations", 1))
    jokes_per_conversation = int(gen.get("jokes_per_conversation", 5))

    events = {
        name: Event(
            name=name,
            language=ev["language"],
            first_prompt=ev["first_prompt"],
            more_prompt=ev["more_prompt"],
            max_share_per_friend=float(ev.get("max_share_per_friend", default_share)),
            models=list(ev.get("models", models)),
            conversations=int(ev.get("conversations", conversations)),
            jokes_per_conversation=int(ev.get("jokes_per_conversation", jokes_per_conversation)),
        )
        for name, ev in raw.get("events", {}).items()
    }

    return Config(
        base_url=os.environ.get("LITELLM_BASE_URL") or llm["base_url"],
        # LiteLLM may run without auth; the OpenAI client still wants a non-empty string.
        api_key=os.environ.get(llm.get("api_key_env", "LITELLM_API_KEY"), "") or "none",
        timeout_s=float(llm.get("timeout_s", 300)),
        models=models,
        conversations=conversations,
        jokes_per_conversation=jokes_per_conversation,
        batch_size=int(rating.get("batch_size", 5)),
        public_url=str(rating.get("public_url", "")).rstrip("/"),
        report_url=str(site.get("report_url", "")).rstrip("/"),
        code_url=str(site.get("code_url", "")).rstrip("/"),
        events=events,
    )
