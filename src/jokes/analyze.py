"""Do the judges agree with the friends? Plackett-Luce strengths and rank correlations.

Everything here is read-only: it reads rating.db (human), judge_batches.json and judgments.jsonl,
and prints. Humans and judges are joined on the joke's generation keys, so merges and wording
changes made after a batch was shown do not matter. See DESIGN.md, "LLM judges".
"""

from __future__ import annotations

import json
import math
import random
import sqlite3
from collections import defaultdict

from jokes import judge

Ranking = list[str]  # joke keys, funniest first


# ---- Plackett-Luce ---------------------------------------------------------------------------


def fit_pl(rankings: list[Ranking], items: list[str], iterations: int = 200) -> dict[str, float]:
    """Plackett-Luce strengths by the minorization-maximization algorithm (Hunter 2004).

    A weak prior (one half-won game against an item of strength 1 for every joke) keeps jokes
    that never won finite. Strengths are scaled to a geometric mean of 1; log them to compare.
    """
    g = dict.fromkeys(items, 1.0)
    wins = dict.fromkeys(items, 0.5)  # the prior
    for r in rankings:
        for x in r[:-1]:  # the last place never "wins" a choice
            wins[x] += 1
    for _ in range(iterations):
        denom = {x: 1.0 / (g[x] + 1.0) for x in items}  # the prior
        for r in rankings:
            tail = sum(g[x] for x in r)
            for i in range(len(r) - 1):
                inv = 1.0 / tail
                for x in r[i:]:
                    denom[x] += inv
                tail -= g[r[i]]
        new = {x: wins[x] / denom[x] for x in items}
        norm = math.exp(sum(math.log(v) for v in new.values()) / len(new))
        new = {x: v / norm for x, v in new.items()}
        if max(abs(math.log(new[x] / g[x])) for x in items) < 1e-7:
            return new
        g = new
    return g


def _ranks(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def spearman(a: list[float], b: list[float]) -> float:
    ra, rb = _ranks(a), _ranks(b)
    ma, mb = sum(ra) / len(ra), sum(rb) / len(rb)
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    va, vb = sum((x - ma) ** 2 for x in ra), sum((y - mb) ** 2 for y in rb)
    return cov / math.sqrt(va * vb) if va and vb else float("nan")


def spearman_brown(r: float) -> float:
    """From the correlation of two half-samples to the reliability of the whole sample."""
    return 2 * r / (1 + r)


# ---- the data --------------------------------------------------------------------------------


def key_index(design_event: dict) -> dict[str, str]:
    """Any generation key of a design joke -> the design's key for it."""
    return {m: k for k, j in design_event["jokes"].items() for m in [k, *j["members"]]}


def human_rankings(conn: sqlite3.Connection, event: str, index: dict[str, str]) -> tuple[list[tuple[str, Ranking]], dict]:
    """[(friend alias, ranking)] of the submitted batches, and per-joke laugh counts.

    Jokes that are not in the design (excluded or merged away since) are dropped from a batch.
    """
    out, laughs = [], defaultdict(lambda: [0, 0])  # key -> [laughed, shown]
    rows = conn.execute(
        """SELECT b.id, b.alias, j.joke_key, j.member_keys, j.rank, j.laughed FROM batches b
           JOIN batch_jokes j ON j.batch_id = b.id
           WHERE b.event = ? AND b.submitted_at IS NOT NULL AND j.rank IS NOT NULL
           ORDER BY b.id, j.rank""", (event,))
    batches: dict[int, tuple[str, list[tuple[int, str, int]]]] = {}
    for bid, alias, key, members, rank, laughed in rows:
        k = next((index[m] for m in [key, *json.loads(members)] if m in index), None)
        if k is not None:
            batches.setdefault(bid, (alias, []))[1].append((rank, k, laughed or 0))
    for alias, items in batches.values():
        items.sort()
        for _, k, laughed in items:
            laughs[k][0] += laughed
            laughs[k][1] += 1
        if len(items) >= 2:
            out.append((alias, [k for _, k, _ in items]))
    return out, laughs


def judge_rankings(design: dict, records: list[dict], event: str) -> dict[str, list[Ranking]]:
    """Valid, current judgments by judge (every pass counts as a ranking)."""
    out = defaultdict(list)
    batches = design[event]["batches"]
    for r in judge.latest(records).values():
        if r["event"] == event and r["ranking"] and r["batch"] < len(batches) \
                and r["batch_hash"] == judge.batch_hash(batches[r["batch"]]):
            out[r["judge"]].append(r["ranking"])
    return out


# ---- the analysis ----------------------------------------------------------------------------


def split_half(human: list[tuple[str, Ranking]], items: list[str], rounds: int, seed: int = 1) -> list[float]:
    """Spearman between the strengths of two random halves of the friends, `rounds` times."""
    friends = sorted({a for a, _ in human})
    rng, out = random.Random(seed), []
    for _ in range(rounds):
        rng.shuffle(friends)
        half = set(friends[: len(friends) // 2])
        a = fit_pl([r for f, r in human if f in half], items)
        b = fit_pl([r for f, r in human if f not in half], items)
        out.append(spearman([a[x] for x in items], [b[x] for x in items]))
    return out


def bootstrap_corr(rankings: list[Ranking], items: list[str], target: dict[str, float], rounds: int, seed: int = 1) -> list[float]:
    """Spearman with `target` over resamples of the rankings: how sure is the correlation?"""
    rng, out = random.Random(seed), []
    for _ in range(rounds):
        sample = [rng.choice(rankings) for _ in rankings]
        s = fit_pl(sample, items)
        out.append(spearman([s[x] for x in items], [target[x] for x in items]))
    return out


def _pct(values: list[float], p: float) -> float:
    values = sorted(v for v in values if v == v)
    return values[min(int(p * len(values)), len(values) - 1)] if values else float("nan")


def compare(conn: sqlite3.Connection, design: dict, records: list[dict], event: str, rounds: int = 100) -> dict:
    """Everything `jokes analyze judges` prints, as numbers."""
    d = design[event]
    items = list(d["jokes"])
    human, human_laughs = human_rankings(conn, event, key_index(d))
    if len(human) < 10:
        raise ValueError(f"Only {len(human)} human batches for {event}.")
    strength = fit_pl([r for _, r in human], items)
    halves = split_half(human, items, rounds)
    r_half = sum(halves) / len(halves)
    result = {
        "event": event, "jokes": len(items), "human_batches": len(human),
        "friends": len({a for a, _ in human}),
        "human_per_joke": len(human) * 5 / len(items),
        "split_half": r_half, "reliability": spearman_brown(r_half),
        "human_strength": strength, "judges": [],
    }
    human_vec = [strength[x] for x in items]
    for name, rankings in sorted(judge_rankings(design, records, event).items()):
        s = fit_pl(rankings, items)
        boot = bootstrap_corr(rankings, items, strength, rounds)
        # top-5: of the human top 5, how many are in the judge's top 5
        top = lambda st: set(sorted(items, key=lambda x: -st[x])[:5])
        laugh = [r for r in records if r["judge"] == name and r["event"] == event and r["laughed"] is not None]
        jl = defaultdict(int)
        for r in laugh:
            for k in r["laughed"]:
                jl[k] += 1
        result["judges"].append({
            "judge": name, "rankings": len(rankings), "per_joke": len(rankings) * 5 / len(items),
            "rho": spearman([s[x] for x in items], human_vec), "lo": _pct(boot, 0.05), "hi": _pct(boot, 0.95),
            "top5": len(top(s) & top(strength)), "strength": s,
            "laugh_rho": spearman([jl[x] for x in items], [human_laughs[x][0] / max(human_laughs[x][1], 1) for x in items])
            if jl else float("nan"),
        })
    return result
