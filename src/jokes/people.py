"""The private who-is-who: data/people.csv (git-ignored, never deployed).

One row per friend: `name` (free text), `languages` (e.g. "hu en", main language first),
`alias` (a column that must exist; blank until `friends import` assigns an animal and writes it back),
optional `note`.
Real names stay in this file; everything else (friends.json, rating.db) knows only aliases.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path

from jokes import friends
from jokes.config import Config

SPLIT = re.compile(r"[\s,;/+]+")


@dataclass
class Table:
    rows: list[dict[str, str]]
    fields: list[str]
    delimiter: str = ","
    bom: bool = False


def read(path: Path) -> Table:
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig")
    lines = text.splitlines()
    first = lines[0] if lines else ""
    delimiter = ";" if first.count(";") > first.count(",") else ","  # Hungarian Excel writes ;
    reader = csv.DictReader(lines, delimiter=delimiter)
    fields = [f.strip().lower() for f in reader.fieldnames or []]
    rows = [{k.strip().lower(): (v or "").strip() for k, v in row.items() if k} for row in reader]
    missing = [f for f in ("name", "languages", "alias") if f not in fields]
    if missing:
        raise ValueError(
            f"{path.name} needs the columns name, languages and alias (missing: {', '.join(missing)}). "
            "Leave alias empty; the import fills it in."
        )
    return Table([r for r in rows if any(r.values())], fields, delimiter, raw.startswith(b"\xef\xbb\xbf"))


def write(path: Path, table: Table) -> None:
    with path.open("w", encoding="utf-8-sig" if table.bom else "utf-8", newline="") as f:
        out = csv.DictWriter(f, table.fields, delimiter=table.delimiter, extrasaction="ignore", lineterminator="\n")
        out.writeheader()
        out.writerows(table.rows)


def languages(row: dict[str, str]) -> list[str]:
    seen: list[str] = []
    for lang in SPLIT.split(row.get("languages", "").lower()):
        if lang and lang not in seen:
            seen.append(lang)
    return seen


def events_by_language(config: Config) -> dict[str, str]:
    by_lang: dict[str, list[str]] = {}
    for ev in config.events.values():
        by_lang.setdefault(ev.language, []).append(ev.name)
    clash = {lang: names for lang, names in by_lang.items() if len(names) > 1}
    if clash:
        raise ValueError(f"More than one event per language ({clash}); the CSV cannot choose between them.")
    return {lang: names[0] for lang, names in by_lang.items()}


def import_people(table: Table, data: dict, by_lang: dict[str, str]) -> list[str]:
    """Give every row an alias (written into the row) and a link per language (added to `data`).

    All or nothing: on a problem a ValueError lists every one and nothing is changed.
    Returns warnings. Existing aliases and tokens are never changed.
    """
    problems: list[str] = []
    warnings: list[str] = []
    aliases: dict[str, str] = {}
    names: set[str] = set()
    for i, row in enumerate(table.rows, 2):  # line numbers, the header being line 1
        name = row.get("name", "")
        where = f"line {i} ({name or '?'})"
        langs = languages(row)
        if not name:
            problems.append(f"line {i}: no name")
        elif name.lower() in names:
            warnings.append(f"{where}: the name appears twice; they get two aliases")
        names.add(name.lower())
        if not langs:
            problems.append(f"{where}: no languages")
        for lang in langs:
            if lang not in by_lang:
                problems.append(f"{where}: no event for language {lang!r} (have: {', '.join(sorted(by_lang))})")
        alias = row.get("alias", "").capitalize()
        if alias:
            if alias not in friends.ANIMALS:
                problems.append(f"{where}: {alias!r} is not a known animal alias")
            elif alias in aliases:
                problems.append(f"{where}: alias {alias} is already used by {aliases[alias]}")
            aliases[alias] = name or "?"
    if problems:
        raise ValueError("\n".join(problems))
    for blank in (False, True):  # given aliases first, so a random pick cannot take one of them
        for row in table.rows:
            if bool(row.get("alias")) == blank:
                continue
            row["alias"] = friends.add(data, [by_lang[l] for l in languages(row)], row.get("alias") or None)
    return warnings


def links(row: dict[str, str], data: dict, by_lang: dict[str, str], public_url: str) -> list[tuple[str, str | None]]:
    """(language, URL) per language of the row; URL None when friends.json lacks it (run `friends import`)."""
    tokens = data.get(row.get("alias", "").capitalize(), {})
    return [
        (lang, f"{public_url}/e/{by_lang[lang]}/{tokens[by_lang[lang]]}" if by_lang.get(lang) in tokens else None)
        for lang in languages(row)
    ]


# A greeting in the friend's main language, to copy and paste; edit freely. The links stand
# alone between blank lines, so they are easy to tap, and the alias lets everybody find
# themselves in the report.
GREETINGS = {
    "en": (
        "Hi {name}! I'm running a small double-blind study: AI models wrote jokes, and friends rank them "
        "without knowing which model wrote what. A batch of 5 jokes takes a few minutes; you can stop any "
        "time and come back with the same link. The link is personal, please don't share it:\n\n{links}\n\n"
        "In the report you'll appear as {alias}, so you can find yourself there. "
        "The results come out at Christmas."
    ),
    "hu": (
        "Szia {name}! Egy kis dupla vak vizsgálatot csinálok: mesterséges intelligencia modellek írtak "
        "vicceket, és a barátaim sorba rakják őket anélkül, hogy tudnák, melyik modell melyiket írta. "
        "Egy ötös csomag pár perc; bármikor abbahagyhatod, és ugyanazzal a linkkel folytathatod. "
        "A link személyes, kérlek ne oszd meg:\n\n{links}\n\n"
        "A beszámolóban {alias} néven szerepelsz majd, így megtalálhatod magad. "
        "Az eredmények karácsonykor derülnek ki."
    ),
    "de": (
        "Hallo {name}! Ich führe eine kleine Doppelblindstudie durch: KI-Modelle haben Witze geschrieben, "
        "und Freunde bringen sie in eine Reihenfolge, ohne zu wissen, welches Modell welchen Witz "
        "geschrieben hat. Ein Paket mit 5 Witzen dauert ein paar Minuten; du kannst jederzeit aufhören und "
        "mit demselben Link weitermachen. Der Link ist persönlich, bitte gib ihn nicht weiter:\n\n{links}\n\n"
        "Im Bericht erscheinst du als {alias}, so kannst du dich dort wiederfinden. "
        "Die Ergebnisse gibt es an Weihnachten."
    ),
    "nl": (
        "Hoi {name}! Ik doe een klein dubbelblind onderzoek: AI-modellen hebben grappen geschreven en "
        "vrienden zetten ze op volgorde zonder te weten welk model welke grap schreef. Een pakketje van 5 "
        "grappen kost een paar minuten; je kunt altijd stoppen en met dezelfde link verdergaan. "
        "De link is persoonlijk, deel hem alsjeblieft niet:\n\n{links}\n\n"
        "In het verslag kom je voor als {alias}, zodat je jezelf kunt terugvinden. "
        "De resultaten volgen met Kerst."
    ),
    "cs": (
        "Ahoj {name}! Dělám malou dvojitě zaslepenou studii: modely umělé inteligence napsaly vtipy a "
        "přátelé je řadí, aniž by věděli, který model napsal který. Sada pěti vtipů zabere pár minut; "
        "kdykoli můžeš přestat a stejným odkazem pokračovat. Odkaz je osobní, prosím nesdílej ho:\n\n{links}\n\n"
        "V reportu budeš vystupovat jako {alias}, takže se tam najdeš. "
        "Výsledky přijdou o Vánocích."
    ),
}
OPTIONAL = {
    "en": "One language is enough; the other link is optional.",
    "hu": "Elég az egyik nyelv; a másik link nem kötelező.",
    "de": "Eine Sprache genügt; der andere Link ist freiwillig.",
    "nl": "Eén taal is genoeg; de andere link is optioneel.",
    "cs": "Stačí jeden jazyk; druhý odkaz je dobrovolný.",
}
LANGUAGE_NAMES = {"en": "English", "hu": "Magyar", "de": "Deutsch", "nl": "Nederlands", "cs": "Čeština"}


def greeting(name: str, alias: str, found: list[tuple[str, str | None]]) -> str:
    """The message for one person, in their main language; "" if they have no link yet."""
    ready = [(lang, url) for lang, url in found if url]
    if not ready:
        return ""
    main = ready[0][0]
    if len(ready) == 1:
        block = ready[0][1]
    else:  # one link per line, each with its language
        block = "\n".join(f"{LANGUAGE_NAMES.get(lang, lang)}: {url}" for lang, url in ready)
    text = GREETINGS.get(main, GREETINGS["en"]).format(name=name, alias=alias, links=block)
    return text + (f" {OPTIONAL.get(main, OPTIONAL['en'])}" if len(ready) > 1 else "")
