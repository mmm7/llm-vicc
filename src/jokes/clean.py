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

LABEL = re.compile(r"^\*\*(joke|vicc|válasz|answer|witz|mopje|mop|nog een|vtip)\s*:?\*\*\s*:?\s*", re.IGNORECASE)
QA_LABEL = re.compile(r"(?m)^\*\*(frage|antwort|vraag|antwoord)\s*:\*\*[ \t]*", re.IGNORECASE)
PLAIN_LABEL = re.compile(r"^vtip\s*:\s*", re.IGNORECASE)  # llama3.2, without bold
ASIDE = re.compile(r"^\(.*\)$", re.DOTALL)  # "(wait for it...)"

INTRO = re.compile(
    r"^(sure|of course|certainly|absolutely|alright|all right|okay|oh|you are|here|"
    r"hát|persze|rendben|oké|íme|itt|természetesen|szívesen|jöjjön|na jó|nem gond|"
    r"nagyszer|találom|közelgő|egy (másik )?vicc|aztán|rögtön|szia|kérek|tessék|tudom|"
    r"klar|alles klar|gerne|natürlich|natuurlijk|zeker|vooruit|nog eentje|ga je mee|"
    r"tady|zde|samozřejmě|jistě|dobře|ano|mám jeden)\b",
    re.IGNORECASE,
)

OUTRO = re.compile(
    r"^[\W_]*(i hope|hope|enjoy|remélem|ezt is remélem|ezek a viccek|let me know|if you|"
    r"seriously though|how's that|vicces volt|nem vicces|remember|keep in mind|"
    r"it's always|stay safe|ha szeretnél|ha van|ha valamilyen|would you|do you want|szólj|"
    r"ich hoffe|viel spaß|soll ich|möchtest du|oder möchtest|oder soll|hat er dir|hilft dir|noch einen(?=\?)|"
    r"ik hoop|hopelijk|wil je|nog een(?=[?,])|als je (wilt|nog|meer)|of een andere|of eentje|"
    r"chceš|chcete|jak (se ti|se vám|je tento)|doufám|snad se|pokud (chcete|chceš|máte|máš)|už ti stačí)\b"
    r"|^[\W_]+$",  # emoji / punctuation only
    re.IGNORECASE,
)

# A first paragraph ending in ":" that talks about the joke itself ("Itt egy vicc:", "Here's another:").
INTRO_COLON = re.compile(
    r"\b(joke|jokes|one|another|here|vicc\w*|egyet|újabb|ilyen|itt|íme|klasszikus|"
    r"witz\w*|vtip\w*|tady|další|ist einer|noch einer|der nächste|mop|mopje|klassieker|er nog een)\b", re.IGNORECASE
)
# Same-line intro: "Sure! Why did ...", "Alright, here's another one: Why did ..."
INTRO_PREFIX = re.compile(r"^(?P<intro>[^?!:\n]{0,80}[!:])\s+(?=\S)")

# A paragraph that explains the joke; it and everything after it is dropped.
EXPLAIN = re.compile(
    r"^[\W_]*(ez (egy |a )?([\w-]+ )?(vicc|poén)\b|a vicc\b|this (joke|one)\b|the (joke|humou?r|pun)\b|"
    r"explanation\b|magyarázat\b|"
    r"erklärung\b|(der|dieser) witz (spielt|ist|lebt)\b|(deze|de) mop (speelt|is)\b|het verhaal speelt\b)",
    re.IGNORECASE,
)


def _starts_with_emoji(text: str) -> bool:
    """A trailing paragraph that starts with an emoji is chatter ("😄 Farming humor, ...")."""
    return bool(text) and unicodedata.category(text[0]) in ("So", "Sk")


REFUSAL = re.compile(r"nem tudok vicce|i can'?t (tell|share)|i cannot|i'm unable|as an ai", re.IGNORECASE)
LONG_CHARS = 500


def _strip_trailing_symbols(text: str) -> str:
    while text and (text[-1].isspace() or unicodedata.category(text[-1]) in ("So", "Sk", "Cf", "Mn")):
        text = text[:-1]
    return text


def _strip_emphasis(text: str) -> str:
    """Drop markdown bold/italics (`**Question?**`, `*fin-ance*`); unpaired asterisks are left alone."""
    return re.sub(r"(\*{1,2})(?=[^\s*])([^*\n]*?[^\s*])\1", r"\2", text)


def _strip_intro(paras: list[str]) -> list[str]:
    first = paras[0]
    if len(paras) > 1 and len(first) <= 160 and (
        (INTRO.match(first) and ("?" not in first or first.rstrip().endswith(":")))  # not "Jistě! Proč …?"
        or (first.rstrip().endswith(":") and "?" not in first and INTRO_COLON.search(first))
    ):
        return paras[1:]
    # repeatedly: "Dobře! Tady máte další: Proč ..." is two intros
    while (m := INTRO_PREFIX.match(first)) and INTRO.match(first) and len(first) - m.end() >= 15:
        first = first[m.end():]
    return [first] + paras[1:]


def clean_text(raw: str) -> str:
    text = LABEL.sub("", strip_think(raw).strip())
    paras = [LABEL.sub("", p.strip()).strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    paras = [p for p in paras if p and not ASIDE.match(p)]

    if paras:
        paras = _strip_intro(paras)
        paras[0] = PLAIN_LABEL.sub("", paras[0])
    for i in range(1, len(paras)):  # explanation: drop it and whatever follows
        if EXPLAIN.match(paras[i]):
            paras = paras[:i]
            break
    while len(paras) > 1 and len(paras[-1]) <= 700 and (OUTRO.search(paras[-1]) or _starts_with_emoji(paras[-1])):
        paras.pop()

    text = _strip_emphasis(QA_LABEL.sub("", "\n\n".join(paras)))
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
