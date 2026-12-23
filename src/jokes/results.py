"""Numbers for the report, one JSON file per section in results/.

Every file has a small header saying what it was computed from, so a stale one can be spotted.
Only aliases and counts go in: these files are committed.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import statistics
from datetime import date
from pathlib import Path

from jokes import analyze, judge, rating
from jokes.config import DATA_DIR

RESULTS_DIR = DATA_DIR.parent / "results"
EVENTS = ("xmas-en", "xmas-hu", "xmas-de")
LANGUAGES = {"xmas-en": "English", "xmas-hu": "Hungarian", "xmas-de": "German"}
MIN_APPEARANCES = 8  # a joke needs this many rankings before it can win a "most divisive" kind of title


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]


def header(section: str, inputs: list[Path]) -> dict:
    return {
        "section": section,
        "computed": date.today().isoformat(),
        "inputs": {Path(p).name: sha(p) for p in inputs},
    }


def writers_of(key: str, members: list[str]) -> list[str]:
    """The models that wrote this joke (several, if the same joke came up more than once)."""
    return sorted({k.split("/")[1] for k in [key, *members]})


def jokes_section(design: dict, source, events=EVENTS) -> dict:
    """The golden ranking per language and the headline lists of section 1."""
    out = {}
    for ev in events:
        d = design[ev]
        items = list(d["jokes"])
        human, laughs = analyze.human_rankings(source, ev, analyze.key_index(d))
        strength = analyze.fit_pl([r for _, r in human], items)
        positions: dict[str, list[float]] = {k: [] for k in items}
        for _, ranking in human:
            n = len(ranking)
            for pos, k in enumerate(ranking):
                positions[k].append(pos / (n - 1))  # 0 = first place, 1 = last
        order = sorted(items, key=lambda k: -strength[k])
        rows = []
        for rank, k in enumerate(order, 1):
            shown = laughs[k][1]
            rows.append({
                "key": k,
                "rank": rank,
                "text": d["jokes"][k]["text"],
                "writers": writers_of(k, d["jokes"][k]["members"]),
                "strength": round(strength[k], 4),
                "appearances": len(positions[k]),
                "mean_position": round(statistics.fmean(positions[k]), 4) if positions[k] else None,
                "sd_position": round(statistics.pstdev(positions[k]), 4) if len(positions[k]) > 1 else None,
                "laughed": laughs[k][0],
                "shown": shown,
                "laugh_rate": round(laughs[k][0] / shown, 4) if shown else None,
            })
        eligible = [r for r in rows if r["appearances"] >= MIN_APPEARANCES]
        by = lambda field, reverse=True, n=5: [r["key"] for r in sorted(eligible, key=lambda r: r[field], reverse=reverse)[:n]]
        # laugh rank minus golden rank: a groaner is ranked high yet rarely laughed at
        laugh_order = {r["key"]: i for i, r in enumerate(sorted(eligible, key=lambda r: -r["laugh_rate"]), 1)}
        gold_order = {r["key"]: i for i, r in enumerate(eligible, 1)}  # rows are already in golden order
        gap = {k: laugh_order[k] - gold_order[k] for k in laugh_order}
        out[ev] = {
            "language": LANGUAGES[ev],
            "jokes": len(items),
            "friends": len({a for a, _ in human}),
            "batches": len(human),
            "writers": sorted({w for r in rows for w in r["writers"]}),
            "ranking": rows,
            "top": [r["key"] for r in rows[:10]],
            "bottom": [r["key"] for r in rows[-10:]][::-1],
            "most_divisive": by("sd_position"),
            "most_laughed": by("laugh_rate"),
            "least_laughed": by("laugh_rate", reverse=False),
            "groaners": sorted(gap, key=lambda k: -gap[k])[:3],  # ranked well, laughed at little
            "sleepers": sorted(gap, key=lambda k: gap[k])[:3],  # laughed at a lot, ranked poorly
            "laugh_vs_rank": round(analyze.spearman([laugh_order[k] for k in laugh_order], [gold_order[k] for k in laugh_order]), 3),
        }
    return out


def write(section: str, data: dict, inputs: list[Path], results_dir: Path | None = None) -> Path:
    path = (results_dir or RESULTS_DIR) / f"{section}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"meta": header(section, inputs), **data}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    return path


def read(section: str, results_dir: Path | None = None) -> dict:
    return json.loads(((results_dir or RESULTS_DIR) / f"{section}.json").read_text(encoding="utf-8"))


def build_jokes(source: Path | None = None, results_dir: Path | None = None) -> Path:
    source = Path(source or rating.PUBLIC_CSV)
    design = judge.load_design()
    return write("jokes", jokes_section(design, source), [source, judge.DESIGN_PATH], results_dir)


# ---- section 3: the judges -------------------------------------------------------------------------------

def _num(x, nd: int = 4):
    """JSON has no NaN: an undefined number is null."""
    return None if x is None or x != x else round(x, nd)


def _z(strength: dict[str, float], items: list[str]) -> dict[str, float]:
    logs = {k: math.log(strength[k]) for k in items}
    mean = statistics.fmean(logs.values())
    sd = statistics.pstdev(logs.values()) or 1.0
    return {k: (v - mean) / sd for k, v in logs.items()}


def judge_costs(records: list[dict]) -> dict[str, dict]:
    """What each judge used, from the log itself: calls, dollars (OpenRouter reports its own), tokens, seconds."""
    out: dict[str, dict] = {}
    for r in records:
        o = out.setdefault(r["judge"], {"calls": 0, "usd": 0.0, "tokens_out": 0, "seconds": 0.0, "with_usage": 0})
        o["calls"] += 1
        o["seconds"] += r.get("latency_s") or 0.0
        u = r.get("usage") or {}
        if u:
            o["with_usage"] += 1
            o["tokens_out"] += u.get("completion_tokens") or 0
            o["usd"] += u.get("cost") or 0.0
    return {
        name: {
            "kind": "frontier" if name.startswith("or-") else "local",
            "calls": o["calls"],
            "usd": round(o["usd"], 3) if name.startswith("or-") else None,
            "tokens_out_per_call": round(o["tokens_out"] / o["with_usage"], 1) if o["with_usage"] else None,
            "seconds_per_call": round(o["seconds"] / o["calls"], 1),
            "hours": round(o["seconds"] / 3600, 2),
        }
        for name, o in sorted(out.items())
    }


def pass_rhos(design: dict, records: list[dict], event: str, human_strength: dict[str, float]) -> dict[str, list[float | None]]:
    """Each judge's rho with the friends when only one pass at a time is used: how much a rerun would change it."""
    items = list(design[event]["jokes"])
    out: dict[str, list] = {}
    for rep in sorted({r["rep"] for r in records if r["event"] == event}):
        by_judge = analyze.judge_rankings(design, [r for r in records if r["rep"] == rep], event)
        for name, rankings in by_judge.items():
            s = analyze.fit_pl(rankings, items)
            out.setdefault(name, []).append(_num(analyze.spearman([s[x] for x in items], [human_strength[x] for x in items]), 3))
    return out


def _residuals(zj: dict[str, float], zf: dict[str, float]) -> dict[str, float]:
    """What a judge scored each joke beyond what its own agreement with the friends predicts (least squares)."""
    ks = list(zf)
    mf, mj = statistics.fmean(zf.values()), statistics.fmean(zj[k] for k in ks)
    var = sum((zf[k] - mf) ** 2 for k in ks) or 1.0
    slope = sum((zf[k] - mf) * (zj[k] - mj) for k in ks) / var
    return {k: zj[k] - (mj + slope * (zf[k] - mf)) for k in ks}


def self_preference(design: dict, per_event: dict, min_rho: float = 0.4, draws: int = 2000, seed: int = 1) -> list[dict]:
    """Does a model rank its own jokes higher than judges of about its skill would, given what the friends think of them?

    Each judge's score for a joke is compared with the score its own agreement with the friends predicts (so a judge
    that is hopeless is not credited with "liking" the jokes the friends disliked). The bonus is that surplus on J's own
    jokes minus the same surplus averaged over the other judges who are at least roughly competent (mean rho >= min_rho).
    `chance` is the share of random sets of the same number of jokes (same languages) that look at least as favourable.
    Only competent judges are measured: for a judge that barely tracks the friends the "peers" baseline would measure
    what good judges think of that writer's jokes, not the judge's own taste. The others are listed with `measured: false`.
    """
    judges = {j["judge"] for ev in per_event.values() for j in ev["judges"]}
    mean_rho = {n: statistics.fmean(j["rho"] for ev in per_event.values() for j in ev["judges"] if j["judge"] == n and j["rho"] == j["rho"]) for n in judges}
    competent = {n for n, v in mean_rho.items() if v >= min_rho}
    zf, res = {}, {}
    for ev, data in per_event.items():
        items = list(design[ev]["jokes"])
        zf[ev] = _z(data["human_strength"], items)
        res[ev] = {j["judge"]: _residuals(_z(j["strength"], items), zf[ev]) for j in data["judges"]}
    rng = random.Random(seed)
    out = []
    for name in sorted(judges):
        if name not in competent:
            if any(name in writers_of(k, design[ev]["jokes"][k]["members"]) for ev in per_event for k in design[ev]["jokes"]):
                out.append({"judge": name, "jokes": None, "own_bonus": None, "chance": None, "measured": False,
                            "mean_rho": _num(mean_rho[name], 2)})
            continue
        gap: dict[str, dict[str, float]] = {}  # event -> joke -> this judge's surplus minus the peers' surplus
        own: dict[str, list[str]] = {}
        for ev, by in res.items():
            if name not in by:
                continue
            items = list(design[ev]["jokes"])
            peers = [o for o in by if o != name and o in competent]
            if not peers:
                continue
            gap[ev] = {k: by[name][k] - statistics.fmean(by[o][k] for o in peers) for k in items}
            own[ev] = [k for k in items if name in writers_of(k, design[ev]["jokes"][k]["members"])]
        n = sum(len(v) for v in own.values())
        if not n:
            continue
        bonus = statistics.fmean(gap[ev][k] for ev in own for k in own[ev])
        hits = 0
        for _ in range(draws):
            pick = [gap[ev][k] for ev in own for k in rng.sample(list(gap[ev]), len(own[ev]))]
            hits += statistics.fmean(pick) >= bonus
        out.append({"judge": name, "jokes": n, "own_bonus": _num(bonus), "chance": _num((hits + 1) / (draws + 1), 4),
                    "measured": True, "mean_rho": _num(mean_rho[name], 2)})
    return out


def similarity(design: dict, per_event: dict) -> dict:
    """How alike two judges rank the jokes (Spearman over the jokes of every language both judged), friends included."""
    vecs: dict[str, dict[str, float]] = {"friends": {}}
    for ev, data in per_event.items():
        items = list(design[ev]["jokes"])
        for k, v in _z(data["human_strength"], items).items():
            vecs["friends"][k] = v
        for j in data["judges"]:
            for k, v in _z(j["strength"], items).items():
                vecs.setdefault(j["judge"], {})[k] = v
    names = list(vecs)
    matrix = []
    for a in names:
        row = []
        for b in names:
            shared = sorted(set(vecs[a]) & set(vecs[b]))
            row.append(_num(analyze.spearman([vecs[a][k] for k in shared], [vecs[b][k] for k in shared]), 3) if len(shared) > 5 else None)
        matrix.append(row)
    return {"names": names, "matrix": matrix}


def judges_section(design: dict, records: list[dict], source, rounds: int = 100, events=EVENTS) -> dict:
    per_event = {}
    for ev in events:
        r = analyze.compare(source, design, records, ev, rounds)
        passes = pass_rhos(design, records, ev, r["human_strength"])
        per_event[ev] = r
        r["passes"] = passes
    costs = judge_costs(records)
    out = {"events": {}, "judges": costs}
    for ev, r in per_event.items():
        out["events"][ev] = {
            "language": LANGUAGES[ev], "jokes": r["jokes"], "friends": r["friends"], "batches": r["human_batches"],
            "per_joke_friends": _num(r["human_per_joke"], 1), "split_half": _num(r["split_half"], 3),
            "reliability": _num(r["reliability"], 3), "ceiling": _num(math.sqrt(max(r["reliability"], 0)), 3),
            "human_strength": {k: _num(v) for k, v in r["human_strength"].items()},
            "judges": [
                {"judge": j["judge"], "rankings": j["rankings"], "per_joke": _num(j["per_joke"], 1), "rho": _num(j["rho"], 3),
                 "lo": _num(j["lo"], 3), "hi": _num(j["hi"], 3), "top5": j["top5"], "top10": j["top10"],
                 "rho_better_half": _num(j["rho_better_half"], 3), "self_tau": _num(j["self_tau"], 3),
                 "bias_pos": j["bias_pos"], "bias_share": _num(j["bias_share"], 3), "laugh_rho": _num(j["laugh_rho"], 3),
                 "passes": r["passes"].get(j["judge"], []), "strength": {k: _num(v) for k, v in j["strength"].items()}}
                for j in sorted(r["judges"], key=lambda j: -j["rho"] if j["rho"] == j["rho"] else 9)
            ],
        }
    # the helper functions want the numbers as computed, not rounded
    out["self_preference"] = self_preference(design, per_event)
    out["similarity"] = similarity(design, per_event)
    out["bias_flag"] = analyze.BIAS_FLAG
    return add_derived(out, design, source)


def build_judges(source: Path | None = None, rounds: int = 100, results_dir: Path | None = None) -> Path:
    source = Path(source or rating.PUBLIC_CSV)
    design = judge.load_design()
    records = judge.read_log()
    return write("judges", judges_section(design, records, source, rounds), [source, judge.DESIGN_PATH, judge.LOG_PATH], results_dir)


# ---- derived numbers for section 3: top-k baselines and the stock jokes ----------------------------------

ENSEMBLE_MIN_RHO = 0.6  # a judge is in the "ensemble" of good judges when its mean rho over the languages is at least this
STOCK_MODELS = 4  # a joke told independently by this many models or more is a "stock joke"


def top_baseline(human: list, items: list[str], rounds: int = 300, seed: int = 1) -> dict:
    """How many of the friends' favourites two random halves of the friends agree on, and what chance would give."""
    friends = sorted({a for a, _ in human})
    rng = random.Random(seed)
    top = lambda s, n: set(sorted(items, key=lambda x: -s[x])[:n])
    five, ten = [], []
    for _ in range(rounds):
        rng.shuffle(friends)
        half = set(friends[: len(friends) // 2])
        a = analyze.fit_pl([r for f, r in human if f in half], items)
        b = analyze.fit_pl([r for f, r in human if f not in half], items)
        five.append(len(top(a, 5) & top(b, 5)))
        ten.append(len(top(a, 10) & top(b, 10)))
    n = len(items)
    return {"jokes": n, "rounds": rounds, "top5_halves": _num(statistics.fmean(five), 2), "top10_halves": _num(statistics.fmean(ten), 2),
            "top5_chance": _num(25 / n, 2), "top10_chance": _num(min(10, 100 / n), 2)}


def stock_jokes(design: dict, events: dict, min_rho: float = ENSEMBLE_MIN_RHO) -> dict:
    """Do the good judges rate the jokes many models told differently from how the friends do?

    The ensemble is the average z-score of the judges whose mean rho is at least `min_rho`. Per language: every joke's
    number of writers, the friends' rank and the ensemble's rank, and a summary by group (1 writer, 2-3, 4 or more).
    """
    mean_rho: dict[str, list[float]] = {}
    for data in events.values():
        for j in data["judges"]:
            if j["rho"] is not None:
                mean_rho.setdefault(j["judge"], []).append(j["rho"])
    ensemble = sorted(n for n, v in mean_rho.items() if statistics.fmean(v) >= min_rho)
    out = {"ensemble": ensemble, "min_rho": min_rho, "events": {}}
    for ev, data in events.items():
        items = list(design[ev]["jokes"])
        zf = _z(data["human_strength"], items)
        zj = {j["judge"]: _z(j["strength"], items) for j in data["judges"] if j["judge"] in ensemble}
        if not zj:
            continue
        zens = {k: statistics.fmean(z[k] for z in zj.values()) for k in items}
        frank = {k: i for i, k in enumerate(sorted(items, key=lambda k: -zf[k]), 1)}
        erank = {k: i for i, k in enumerate(sorted(items, key=lambda k: -zens[k]), 1)}
        rows = [{"key": k, "writers": len(writers_of(k, design[ev]["jokes"][k]["members"])), "friends_rank": frank[k],
                 "ensemble_rank": erank[k], "friends_z": _num(zf[k], 3), "ensemble_z": _num(zens[k], 3),
                 "text": " ".join(design[ev]["jokes"][k]["text"].split())[:80]} for k in sorted(items, key=lambda k: frank[k])]
        groups = {}
        for name, test in (("one", lambda w: w == 1), ("few", lambda w: 2 <= w < STOCK_MODELS), ("stock", lambda w: w >= STOCK_MODELS)):
            sel = [r for r in rows if test(r["writers"])]
            if sel:
                groups[name] = {"jokes": len(sel), "friends_z": _num(statistics.fmean(r["friends_z"] for r in sel), 2),
                                "ensemble_z": _num(statistics.fmean(r["ensemble_z"] for r in sel), 2)}
        top5 = [r for r in rows if r["friends_rank"] <= 5]
        out["events"][ev] = {"jokes": rows, "groups": groups,
                             "friends_top5_stock": sum(r["writers"] >= STOCK_MODELS for r in top5),
                             "friends_top5_stock_ensemble_ranks": [r["ensemble_rank"] for r in top5 if r["writers"] >= STOCK_MODELS]}
    return out


def add_derived(out: dict, design: dict, source, rounds: int = 300) -> dict:
    """The top-k baselines and the stock-joke comparison, from what judges.json already holds."""
    for ev, data in out["events"].items():
        human, _ = analyze.human_rankings(source, ev, analyze.key_index(design[ev]))
        data["top_baseline"] = top_baseline(human, list(design[ev]["jokes"]), rounds)
    out["stock"] = stock_jokes(design, out["events"])
    return out
