"""Text helpers shared by generation and cleaning."""

from __future__ import annotations

import re

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


def strip_think(text: str) -> str:
    """Remove <think>…</think> reasoning blocks (and a dangling one with no opening tag)."""
    text = _THINK.sub("", text)
    if "</think>" in text.lower():  # some templates omit the opening tag
        text = re.split(r"</think>", text, flags=re.IGNORECASE)[-1]
    return text.strip()
