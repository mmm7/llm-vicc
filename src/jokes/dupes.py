"""Finding duplicate jokes: exact matching and n-gram candidates (pure functions).

See DESIGN.md, "Finding duplicates". Nothing here touches the database.
"""

from __future__ import annotations

import re
import unicodedata
from itertools import combinations


def normalize(text: str) -> str:
    """Lowercase, fold accents, drop everything but letters/digits, collapse spaces."""
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[^\w\s]|_", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def last_line(text: str) -> str:
    lines = [l for l in text.strip().splitlines() if l.strip()]
    return lines[-1] if lines else ""


def ngrams(text: str, n: int = 3) -> set[str]:
    s = f" {normalize(text)} "
    return {s[i : i + n] for i in range(len(s) - n + 1)}


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def candidates(items: dict[int, str], threshold: float = 0.35) -> list[tuple[float, float, int, int]]:
    """Pairs (whole-text score, last-line score, id_a, id_b) where either score >= threshold.

    `items` maps an id to its text. Sorted by the higher score, best first.
    """
    whole = {i: ngrams(t) for i, t in items.items()}
    tail = {i: ngrams(last_line(t)) for i, t in items.items()}
    out = []
    for a, b in combinations(items, 2):
        w, l = jaccard(whole[a], whole[b]), jaccard(tail[a], tail[b])
        if max(w, l) >= threshold:
            out.append((w, l, a, b))
    return sorted(out, key=lambda x: -max(x[0], x[1]))


class UnionFind:
    def __init__(self) -> None:
        self.parent: dict = {}

    def find(self, x):
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b) -> None:
        self.parent[self.find(a)] = self.find(b)
