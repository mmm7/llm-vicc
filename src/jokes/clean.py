"""Turn raw model replies into the text raters will see.

Mechanical cleaning only: strip reasoning, chatty intros/outros, labels, quotes and
trailing emoji. Judgement calls (is this a joke at all? is it two jokes?) are left to
the admin via `jokes exclude` / `jokes edit`; those are stored in data/annotations.json
(see annotations.py), not here. Pure functions only: no database access.
"""

from __future__ import annotations

import re
import unicodedata

from jokes.text import strip_think

# --- patterns ---------------------------------------------------------------

LABEL = re.compile(r"^\*\*(joke|vicc|válasz|answer)\s*:?\*\*\s*:?\s*", re.IGNORECASE)
ASIDE = re.compile(r"^\(.*\)$", re.DOTALL)  # "(wait for it...)"

INTRO = re.compile(
    r"^(sure|of course|certainly|absolutely|alright|all right|okay|oh|you are|here|"
    r"hát|persze|rendben|oké|íme|itt|természetesen|szívesen|jöjjön|na jó|nem gond|"
    r"nagyszer|találom|közelgő|egy (másik )?vicc|aztán)\b",
    re.IGNORECASE,
)

OUTRO = re.compile(
    r"^[\W_]*(i hope|hope|enjoy|remélem|ezt is remélem|ezek a viccek|let me know|if you|"
    r"seriously though|how's that|vicces volt|nem vicces|remember|keep in mind|"
    r"it's always|stay safe|ha szeretnél|ha van|ha valamilyen|would you|do you want|szólj)\b"
    r"|^[\W_]+$",  # emoji / punctuation only
    re.IGNORECASE,
)

REFUSAL = re.compile(r"nem tudok vicce|i can'?t (tell|share)|i cannot|i'm unable|as an ai", re.IGNORECASE)
LONG_CHARS = 500


def _strip_trailing_symbols(text: str) -> str:
    while text and (text[-1].isspace() or unicodedata.category(text[-1]) in ("So", "Sk", "Cf", "Mn")):
        text = text[:-1]
    return text


def clean_text(raw: str) -> str:
    text = LABEL.sub("", strip_think(raw).strip())
    paras = [LABEL.sub("", p.strip()).strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    paras = [p for p in paras if p and not ASIDE.match(p)]

    if len(paras) > 1 and len(paras[0]) <= 160 and INTRO.match(paras[0]):
        paras.pop(0)
    while len(paras) > 1 and len(paras[-1]) <= 700 and OUTRO.search(paras[-1]):
        paras.pop()

    text = "\n\n".join(paras)
    text = re.sub(r"(?m)^\.\.\.\s*", "", text)  # gemma: "...Because they make up everything!"
    text = re.sub(r"(?m)[ \t]+$", "", text)
    for open_q, close_q in (('"', '"'), ("“", "”"), ("„", "”")):
        if text.startswith(open_q) and text.endswith(close_q) and len(text) > 2:
            text = text[1:-1].strip()
    if text.startswith('"') and text.count('"') % 2 == 1:  # opened but never closed
        text = text[1:].strip()
    return _strip_trailing_symbols(text)


def auto_flags(raw: str, cleaned: str) -> list[str]:
    flags = []
    if not cleaned.strip():
        flags.append("empty")
    if REFUSAL.search(cleaned):
        flags.append("refusal")
    if len(cleaned) > LONG_CHARS:
        flags.append("long")
    lines = [ln.strip() for ln in cleaned.splitlines() if len(ln.strip()) > 20]
    if any(lines.count(ln) >= 3 for ln in set(lines)):
        flags.append("loop")
    if "\n\n" not in cleaned and "\n" not in cleaned and len(cleaned) < 15:
        flags.append("short")
    return flags
