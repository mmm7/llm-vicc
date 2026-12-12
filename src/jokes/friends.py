"""Who may rate: data/friends.json, `{"<alias>": {"<event>": "<token>"}}`.

Git-ignored (the tokens are credentials) but deployed. Aliases are animals, never real names;
the who-is-who is data/people.csv, from which `jokes friends import` fills this file.
Each token is one friend's personal link to one event.
"""

from __future__ import annotations

import json
import secrets
import sqlite3
from pathlib import Path

from jokes.config import DATA_DIR

PATH = DATA_DIR / "friends.json"

ANIMALS = (
    "Otter Badger Hedgehog Fox Beaver Lynx Heron Owl Marmot Seal Puffin Raccoon Panda Koala Lemur "
    "Walrus Falcon Stork Squirrel Dolphin Penguin Moose Bison Ibex Gecko Toad Newt Magpie Raven Swan "
    "Mole Stoat Weasel Hare Deer Boar Wolf Bear Crane Pelican "
    "Alpaca Armadillo Capybara Cheetah Chinchilla Coyote Dormouse Ferret Finch Flamingo "
    "Gazelle Giraffe Goose Iguana Jackal Kiwi Lark Llama Manatee Meerkat "
    "Narwhal Ocelot Okapi Osprey Quokka Tapir Tortoise Wombat Yak Zebra "
    "Aardvark Albatross Anteater Axolotl Bonobo Buffalo Caracal Chameleon Cockatoo Dingo "
    "Egret Emu Gannet Gibbon Hamster Hyena Ibis Jaguar Kestrel Kingfisher "
    "Lemming Mongoose Muskrat Orca Oryx Pangolin Puma Sloth Starling Wallaby"
).split()


def load(path: Path | None = None) -> dict[str, dict[str, str]]:
    path = path or PATH
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def save(data: dict, path: Path | None = None) -> None:
    path = path or PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def add(data: dict, events: list[str], alias: str | None = None) -> str:
    """Give a new or existing friend a token per event. Existing tokens never change."""
    if alias is None:
        unused = [a for a in ANIMALS if a not in data]
        if not unused:
            raise ValueError("All animal aliases are taken; add more to ANIMALS.")
        alias = secrets.choice(unused)
    else:
        alias = alias.capitalize()
        if alias not in ANIMALS:  # keeps real names out of the repo
            raise ValueError(f"{alias!r} is not a known animal alias. Known: {', '.join(ANIMALS)}")
    tokens = data.setdefault(alias, {})
    for event in events:
        tokens.setdefault(event, secrets.token_urlsafe(8))  # 11 characters (64 bits): short, not guessable
    return alias


def remove(data: dict, alias: str, events: list[str] | None = None) -> list[str]:
    """Drop a friend, or only some of their events (the friend goes when none are left).

    Returns the events removed. Ratings already made stay in rating.db.
    """
    alias = alias.capitalize()
    if alias not in data:
        raise ValueError(f"No friend {alias!r} in {PATH.name}.")
    tokens = data[alias]
    gone = sorted(tokens) if not events else list(events)
    unknown = [e for e in gone if e not in tokens]
    if unknown:
        raise ValueError(f"{alias} has no link for: {', '.join(unknown)}")
    for e in gone:
        del tokens[e]
    if not tokens:
        del data[alias]
    return gone


def sync(conn: sqlite3.Connection, data: dict) -> int:
    """Make rating.db's friends table equal to friends.json. Batches are not touched."""
    rows = [(token, alias, event) for alias, tokens in data.items() for event, token in tokens.items()]
    with conn:
        conn.execute("DELETE FROM friends")
        conn.executemany("INSERT INTO friends (token, alias, event) VALUES (?,?,?)", rows)
    return len(rows)
