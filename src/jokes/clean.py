"""Turn raw model replies into the text raters will see.

Mechanical cleaning only: strip reasoning, chatty intros/outros, labels, quotes and
trailing emoji. Judgement calls (is this a joke at all? is it two jokes?) are left to
the admin via `jokes exclude` / `jokes edit`; those live in separate columns that a
re-run of `jokes clean` never overwrites.
"""

from __future__ import annotations

import re
import sqlite3
import unicodedata

from jokes.config import DATA_DIR
from jokes.generate import load_log
from jokes.text import strip_think

DB_PATH = DATA_DIR / "jokes.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS jokes (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    key           TEXT NOT NULL UNIQUE,      -- '<conversation>#<ordinal>'
    event         TEXT NOT NULL,
    language      TEXT NOT NULL,
    model         TEXT NOT NULL,
    conversation  TEXT NOT NULL,
    ordinal       INTEGER NOT NULL,
    raw           TEXT NOT NULL,
    cleaned       TEXT NOT NULL,             -- rebuilt on every `jokes clean`
    flags         TEXT NOT NULL DEFAULT '',  -- rebuilt on every `jokes clean`
    override_text TEXT,                      -- admin edit; never overwritten
    excluded      INTEGER NOT NULL DEFAULT 0,-- admin decision; never overwritten
    exclude_reason TEXT
);
"""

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


# --- database ---------------------------------------------------------------


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def rebuild(conn: sqlite3.Connection) -> int:
    """(Re)build cleaned text + flags from the log. Admin columns are preserved."""
    n = 0
    for cid, records in load_log().items():
        for r in records:
            cleaned = clean_text(r["response"])
            conn.execute(
                """INSERT INTO jokes (key, event, language, model, conversation, ordinal, raw, cleaned, flags)
                   VALUES (?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(key) DO UPDATE SET raw=excluded.raw, cleaned=excluded.cleaned, flags=excluded.flags""",
                (f"{cid}#{r['ordinal']}", r["event"], r["language"], r["model"], cid,
                 r["ordinal"], r["response"], cleaned, ",".join(auto_flags(r["response"], cleaned))),
            )
            n += 1
    conn.commit()
    return n


def final_text(row: sqlite3.Row) -> str:
    """What raters see: the admin's edit if there is one, else the cleaned text."""
    return row["override_text"] if row["override_text"] is not None else row["cleaned"]
