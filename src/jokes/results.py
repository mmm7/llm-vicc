"""Numbers for the report, one JSON file per section in results/.

Every file has a small header saying what it was computed from, so a stale one can be spotted.
Only aliases and counts go in: these files are committed.
"""

from __future__ import annotations

import collections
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
    out["tiring"] = tiring_section(design, analyze.ratings_rows(source), {e: {r["key"]: r["strength"] for r in out[e]["ranking"]} for e in events}, events)
    return out


TIRING_STAYERS = 3  # a friend who ranked at least this many batches in a language is a "stayer"
TIRING_BUCKETS = 5  # batches 5 and later are counted together


def tiring_section(design: dict, rows: list[dict], strengths: dict, events) -> dict:
    """Do the friends get tired? Laughs, time and agreement with the golden ranking by the number of the batch a friend is on.

    Batches are numbered per friend and language. `all` counts every batch; `stayers` only the friends who did at least
    TIRING_STAYERS batches in a language, and only their first TIRING_STAYERS batches, so the same people are compared.
    """
    batches: dict[tuple, list[tuple[int, str, int, int]]] = {}
    for ev in events:
        index = analyze.key_index(design[ev])
        for r in rows:
            if r["event"] != ev:
                continue
            keys = [r["joke_key"], *[m for m in r["member_keys"].split("|") if m]]
            k = next((index[m] for m in keys if m in index), None)
            if k is not None:
                batches.setdefault((ev, r["alias"], r["batch_no"]), []).append((r["rank"], k, r["laughed"] or 0, r.get("seconds") or 0))
    done = collections.Counter((ev, a) for ev, a, _ in batches)
    stats = []
    for (ev, alias, no), items in batches.items():
        golden = {k: i for i, k in enumerate(sorted((k for _, k, _, _ in items), key=lambda k: -strengths[ev][k]), 1)}
        rho = analyze.spearman([rk for rk, _, _, _ in items], [golden[k] for _, k, _, _ in items]) if len(items) >= 3 else float("nan")
        stats.append({"ev": ev, "alias": alias, "no": no, "n": len(items), "laughed": sum(x[2] for x in items), "seconds": items[0][3], "rho": rho,
                      "stayer": done[(ev, alias)] >= TIRING_STAYERS})

    def summarise(sel, buckets):
        out = []
        for b in range(1, buckets + 1):
            rs = [s for s in sel if (min(s["no"], buckets) == b)]
            if not rs:
                continue
            n, k = sum(s["n"] for s in rs), sum(s["laughed"] for s in rs)
            lo, hi = wilson(k, n)
            rhos = [s["rho"] for s in rs if s["rho"] == s["rho"]]
            out.append({"batch": b, "batches": len(rs), "jokes": n, "laughed": k, "rate": round(k / n, 4), "lo": round(lo, 4), "hi": round(hi, 4),
                        "seconds": statistics.median(s["seconds"] for s in rs), "agreement": _num(statistics.fmean(rhos), 3) if rhos else None})
        return out

    stayers = [s for s in stats if s["stayer"] and s["no"] <= TIRING_STAYERS]
    people: dict[tuple, dict[int, int]] = {}
    for s in stayers:
        people.setdefault((s["ev"], s["alias"]), {})[s["no"]] = s["laughed"]
    first_last = [(v[1], v[TIRING_STAYERS]) for v in people.values() if 1 in v and TIRING_STAYERS in v]
    quicker = [(next(s["seconds"] for s in stayers if (s["ev"], s["alias"], s["no"]) == (ev, a, 1)),
                next(s["seconds"] for s in stayers if (s["ev"], s["alias"], s["no"]) == (ev, a, TIRING_STAYERS))) for ev, a in people]
    last = collections.defaultdict(collections.Counter)  # language -> how many batches a friend ended on -> friends
    for (ev, a), n in ((k, max(no for e2, a2, no in batches if (e2, a2) == k)) for k in done):
        last[ev][n] += 1
    return {
        "usual_batches": {ev: max(c, key=lambda n: (c[n], n)) for ev, c in last.items()},
        "min_batches": TIRING_STAYERS,
        "all": summarise(stats, TIRING_BUCKETS),
        "stayers": summarise(stayers, TIRING_STAYERS),
        "stayer_entries": len(people),
        "laughed_less": sum(1 for a, b in first_last if b < a), "laughed_more": sum(1 for a, b in first_last if b > a),
        "laughed_same": sum(1 for a, b in first_last if b == a),
        "faster": sum(1 for a, b in quicker if b < a), "slower": sum(1 for a, b in quicker if b > a),
    }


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


# ---- section 2: the models as joke tellers ---------------------------------------------------------------

GENERATIONS_LOG = DATA_DIR / "generations.jsonl"
CATALOG = DATA_DIR / "jokes.db"
FAILURES = ("refusal", "essay", "incoherent", "other")


def classify_exclusion(reason: str | None) -> str:
    """The hand-written reason for leaving a reply out of the pool, as one of the report's columns."""
    r = (reason or "").lower()
    if r.startswith("refusal"):
        return "refusal"
    if "essay" in r or "story" in r:
        return "essay"
    if "incoherent" in r or "nonsense" in r:
        return "incoherent"
    return "other"  # a number puzzle, a bare "not a joke"


def size_from_name(model: str) -> float | None:
    """The parameter count in billions, as the model's name states it (command-r7b: 7, olmo-3.1-32b: 32)."""
    import re

    found = re.findall(r"(\d+(?:\.\d+)?)[bB](?![a-zA-Z])", model)
    return float(found[-1]) if found else None


def _interval(values: list[float], draws: int, rng: random.Random) -> tuple[float | None, float | None]:
    if len(values) < 3:
        return None, None
    means = [statistics.fmean(rng.choices(values, k=len(values))) for _ in range(draws)]
    return analyze._pct(means, 0.05), analyze._pct(means, 0.95)


def writers_section(design: dict, jokes_data: dict, catalog_path: Path | None = None, log_path: Path | None = None,
                    events=EVENTS, draws: int = 2000, seed: int = 1) -> dict:
    """What each model did: how it failed, and how the friends ranked the jokes it told."""
    import sqlite3

    catalog = sqlite3.connect(f"{Path(catalog_path or CATALOG).resolve().as_uri()}?mode=ro", uri=True)
    catalog.row_factory = sqlite3.Row
    marks = ",".join("?" * len(events))
    gens = catalog.execute(
        f"SELECT key, event, rate_event, model, raw, cleaned, excluded, exclude_reason, joke_id FROM generations WHERE event IN ({marks})",
        events).fetchall()
    log = {}
    for line in Path(log_path or GENERATIONS_LOG).read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            log[f'{r["conversation"]}#{r["ordinal"]}'] = r
    models = sorted({g["model"] for g in gens})
    rng = random.Random(seed)

    # failures, by the language the model was asked in
    failures = {m: {ev: dict.fromkeys(("written", *FAILURES, "wrong_language", "needed_cleaning"), 0) for ev in events} for m in models}
    for g in gens:
        f = failures[g["model"]][g["event"]]
        f["written"] += 1
        f["needed_cleaning"] += g["raw"].strip() != g["cleaned"].strip()
        if g["excluded"]:
            f[classify_exclusion(g["exclude_reason"])] += 1
        if g["rate_event"] != g["event"]:
            f["wrong_language"] += 1

    # how the friends ranked each joke, as a z-score of the log-strength inside its language
    zs, info, tops = {}, {}, {}
    for ev in events:
        rows = jokes_data[ev]["ranking"]
        zs[ev] = _z({r["key"]: r["strength"] for r in rows}, [r["key"] for r in rows])
        info[ev] = {r["key"]: r for r in rows}
        tops[ev] = (set(jokes_data[ev]["top"]), set(jokes_data[ev]["bottom"]))
    index = {ev: analyze.key_index(design[ev]) for ev in events}

    by_model: dict[str, dict[str, list[dict]]] = {m: {ev: [] for ev in events} for m in models}
    for g in gens:
        ev = g["rate_event"]
        if g["excluded"] or ev not in events or g["key"] not in index[ev]:
            continue
        k = index[ev][g["key"]]
        by_model[g["model"]][ev].append({"key": k, "ordinal": int(g["key"].split("#")[1]), "z": zs[ev][k], "row": info[ev][k]})

    for m in models:
        for ev in events:
            items = by_model[m][ev]
            failures[m][ev]["repeated"] = len(items) - len({i["key"] for i in items})  # a joke told again by the same model

    leaderboard: dict[str, list[dict]] = {}
    for ev in events:
        rows = []
        for m in models:
            items = by_model[m][ev]
            if not items:
                continue
            z = [i["z"] for i in items]
            lo, hi = _interval(z, draws, rng)
            laughed = sum(i["row"]["laughed"] for i in items)
            shown = sum(i["row"]["shown"] for i in items)
            top, bottom = tops[ev]
            rows.append({
                "model": m, "jokes": len(items), "distinct": len({i["key"] for i in items}), "mean_z": _num(statistics.fmean(z), 3),
                "lo": _num(lo, 3), "hi": _num(hi, 3), "z": sorted(_num(v, 3) for v in z), "laughed": laughed, "shown": shown,
                "laugh_rate": _num(laughed / shown, 3) if shown else None,
                "in_top10": sum(i["key"] in top for i in items), "in_bottom10": sum(i["key"] in bottom for i in items),
                "stock": sum(len(i["row"]["writers"]) >= STOCK_MODELS for i in items),
            })
        leaderboard[ev] = sorted(rows, key=lambda r: -r["mean_z"])

    # per model, over all languages
    meta = {}
    for m in models:
        recs = [r for k, r in log.items() if r["model"] == m and r["event"] in events]
        usage = [r.get("usage") or {} for r in recs]
        pooled = [i["z"] for ev in events for i in by_model[m][ev]]
        meta[m] = {
            "size_b": size_from_name(m),
            "thinks": sum(bool(r.get("reasoning")) for r in recs) > len(recs) / 2,
            "tokens_per_reply": _num(statistics.fmean(u.get("completion_tokens") or 0 for u in usage), 0),
            "seconds_per_reply": _num(statistics.fmean(float(r.get("latency_s") or 0) for r in recs), 1),
            "jokes": len(pooled), "mean_z": _num(statistics.fmean(pooled), 3) if pooled else None,
        }

    sized = [(meta[m]["size_b"], meta[m]["mean_z"], m) for m in models if meta[m]["size_b"] and meta[m]["mean_z"] is not None]
    think = [m for m in models if meta[m]["thinks"] and meta[m]["mean_z"] is not None]
    plain = [m for m in models if not meta[m]["thinks"] and meta[m]["mean_z"] is not None]
    mean_of = lambda ms: _num(statistics.fmean(meta[m]["mean_z"] for m in ms), 3) if ms else None

    # comedic fatigue: does a model's fifth joke rank lower than its first? (each model's own mean removed first)
    fatigue = {}
    for scope, evs in (("all", events), *((ev, (ev,)) for ev in events)):
        obs = []
        for m in models:
            for ev in evs:
                items = by_model[m][ev]
                if len(items) >= 3:
                    mean = statistics.fmean(i["z"] for i in items)
                    obs += [(m, ev, i["ordinal"], i["z"] - mean) for i in items]
        if len(obs) < 10:
            continue
        slope = lambda pairs: analyze.spearman([o for o, _ in pairs], [z for _, z in pairs])
        actual = slope([(o[2], o[3]) for o in obs])
        groups: dict[tuple, list[int]] = {}
        for idx, o in enumerate(obs):
            groups.setdefault((o[0], o[1]), []).append(idx)
        hits = 0
        for _ in range(draws):
            ords = [o[2] for o in obs]
            for idxs in groups.values():  # shuffle the ordinals inside each model and language
                shuffled = [ords[i] for i in idxs]
                rng.shuffle(shuffled)
                for i, v in zip(idxs, shuffled):
                    ords[i] = v
            hits += abs(slope([(ords[i], obs[i][3]) for i in range(len(obs))])) >= abs(actual)
        by_ord = {}
        for o in obs:
            by_ord.setdefault(o[2], []).append(o[3])
        fatigue[scope] = {"rho": _num(actual, 3), "chance": _num((hits + 1) / (draws + 1), 4), "observations": len(obs),
                          "by_ordinal": [{"ordinal": k, "mean": _num(statistics.fmean(v), 3), "n": len(v)} for k, v in sorted(by_ord.items())]}

    for m in models:
        meta[m]["gpu"] = gpu_cost([x for x in log.values() if x["model"] == m and x["event"] in events],
                                  sum(len(by_model[m][ev]) for ev in events),
                                  sum(i["row"]["laughed"] for ev in events for i in by_model[m][ev]),
                                  sum(i["row"]["shown"] for ev in events for i in by_model[m][ev]))
    repeats = {ev: repeats_of(ev, by_model, info[ev], design[ev]) for ev in events}
    standouts = {}
    for ev in events:
        s = standout(ev, leaderboard[ev], by_model, info[ev], zs[ev])
        if s:
            standouts[ev] = s

    return {
        "failures": failures, "leaderboard": leaderboard, "models": meta, "standouts": standouts, "repeats": repeats,
        "size": {"rho": _num(analyze.spearman([s for s, _, _ in sized], [z for _, z, _ in sized]), 3) if len(sized) >= 3 else None, "models": len(sized)},
        "thinking": {"thinks": len(think), "plain": len(plain), "thinks_mean_z": mean_of(think), "plain_mean_z": mean_of(plain)},
        "fatigue": fatigue,
        "wrong_language": sorted({(g["model"], g["event"], g["rate_event"]) for g in gens if g["rate_event"] != g["event"]}),
        "failure_examples": failure_examples(gens, info, index),
    }


def failure_examples(gens, info: dict, index: dict) -> list[dict]:
    """Every reply that was left out of the pool or answered in the wrong language, with its text, for the report's examples."""
    out = []
    for g in gens:
        wrong = g["rate_event"] != g["event"]
        if not g["excluded"] and not wrong:
            continue
        row = {"key": g["key"], "model": g["model"], "asked_in": g["event"], "kind": classify_exclusion(g["exclude_reason"]) if g["excluded"] else "wrong_language",
               "text": g["cleaned"].strip(), "place": None}
        if not g["excluded"] and g["rate_event"] in index and g["key"] in index[g["rate_event"]]:
            row["place"] = info[g["rate_event"]][index[g["rate_event"]][g["key"]]]["rank"]
            row["of"] = len(info[g["rate_event"]])
        out.append(row)
    return sorted(out, key=lambda r: r["key"])


def repeats_of(event: str, by_model: dict, info: dict, design_event: dict, shown: int = 5) -> dict:
    """Jokes told more than once: by the same model again, and by many models independently."""
    told: dict[str, list[str]] = {}
    for m, evs in by_model.items():
        for i in evs[event]:
            told.setdefault(i["key"], []).append(m)
    selfs = []
    for k, ms in told.items():
        for m in sorted(set(ms)):
            if ms.count(m) > 1:
                selfs.append({"model": m, "times": ms.count(m), "rank": info[k]["rank"], "text": info[k]["text"]})
    many = sorted(told, key=lambda k: (-len(set(told[k])), info[k]["rank"]))
    return {
        "told": sum(len(v) for v in told.values()), "distinct": len(told),
        "told_by_many": sum(len(set(v)) >= STOCK_MODELS for v in told.values()),
        "share_of_many": _num(sum(len(v) for v in told.values() if len(set(v)) >= STOCK_MODELS) / max(1, sum(len(v) for v in told.values())), 3),
        "of": len(info), "self": selfs,
        "most_told": [{"text": info[k]["text"], "models": len(set(told[k])), "times": len(told[k]), "rank": info[k]["rank"]}
                      for k in many[:shown] if len(set(told[k])) > 1],
    }


def wilson(k: int, n: int, z: float = 1.645) -> tuple[float, float]:
    """The 90% Wilson interval for a share (k of n)."""
    if n == 0:
        return 0.0, 1.0
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def gpu_cost(replies: list[dict], jokes: int, laughed: int, shown: int) -> dict:
    """Laughs per GPU hour if every joke were told once to one person.

    Time per reply is the model's average over its replies after the first of each conversation (the first one carries the time
    to load the model). Every reply costs that, refusals and essays included, but only the usable ones become jokes, so the
    expected laughs per reply are (usable share) x (laugh rate per viewing). The interval comes from the laugh rate.
    """
    later = [float(r["latency_s"]) for r in replies if int(r["ordinal"]) > 1] or [float(r["latency_s"]) for r in replies]
    first = [float(r["latency_s"]) for r in replies if int(r["ordinal"]) == 1]
    seconds = statistics.fmean(later)
    usable = jokes / len(replies)
    rate = laughed / shown if shown else 0.0
    lo, hi = wilson(laughed, shown) if shown else (0.0, 1.0)
    per_hour = lambda p: 3600 * usable * p / seconds
    return {"replies": len(replies), "seconds_later": _num(seconds, 2), "seconds_first": _num(statistics.fmean(first), 2) if first else None,
            "usable_share": _num(usable, 3), "laughed": laughed, "shown": shown, "laugh_rate": _num(rate, 4),
            "rate_lo": _num(lo, 4), "rate_hi": _num(hi, 4),
            "laughs_per_hour": _num(per_hour(rate), 1), "per_hour_lo": _num(per_hour(lo), 1), "per_hour_hi": _num(per_hour(hi), 1)}


def standout(event: str, board: list[dict], by_model: dict, info: dict, z: dict) -> dict | None:
    """Does the best model of a language stand apart, or is it simply first among equals?

    The model with the best average: where do its distinct jokes rank, how likely is it that so many of a random model's jokes
    land in the top five (hypergeometric), and how likely is it that the best of all the models does (that times the number of
    models, because the leader was picked after the fact). Length is checked as a possible explanation.
    """
    if len(board) < 2:
        return None
    leader = board[0]["model"]
    keys = sorted({i["key"] for i in by_model[leader][event]}, key=lambda k: info[k]["rank"])
    n, k = len(info), len(keys)
    ranks = [info[x]["rank"] for x in keys]
    hits = sum(r <= 5 for r in ranks)
    chance = sum(math.comb(5, i) * math.comb(n - 5, k - i) for i in range(hits, min(k, 5) + 1)) / math.comb(n, k)
    others = [x for x in info if x not in set(keys)]
    length = {x: len(info[x]["text"]) for x in info}
    longest = sorted(others, key=lambda x: -length[x])[:5]
    return {
        "model": leader, "jokes": k, "of": n, "ranks": ranks, "top5": hits, "top5_chance": _num(chance, 5),
        "chance_any_model": _num(min(1.0, chance * len(board)), 5), "models": len(board),
        "margin": _num(board[0]["mean_z"] - board[1]["mean_z"], 2), "runner_up": board[1]["model"],
        "length_leader": statistics.median(length[x] for x in keys), "length_others": statistics.median(length[x] for x in others),
        "length_rho_all": _num(analyze.spearman([length[x] for x in info], [z[x] for x in info]), 2),
        "length_rho_others": _num(analyze.spearman([length[x] for x in others], [z[x] for x in others]), 2),
        "longest_others_ranks": sorted(info[x]["rank"] for x in longest),
        "best_other_rank": min(info[x]["rank"] for x in others),
    }


def build_writers(results_dir: Path | None = None) -> Path:
    design = judge.load_design()
    jokes_data = read("jokes", results_dir)
    out = writers_section(design, jokes_data)
    return write("writers", out, [RESULTS_DIR / "jokes.json" if results_dir is None else Path(results_dir) / "jokes.json",
                                  judge.DESIGN_PATH, CATALOG, GENERATIONS_LOG], results_dir)


# ---- section 4: the awards -----------------------------------------------------------------------------

MIN_BATCHES = 3  # a friend needs this many submitted batches in a language to be eligible (the lowest cap of the three events)
MIN_SHARED_PAIRS = 5  # two friends need this many joke pairs ranked by both (in a batch each) to be compared
TOP_N = 1
MIN_TILT = 0.2  # a length taste weaker than this is no taste at all
MIN_STOCK_SEEN = 3  # stock jokes a friend must have ranked before their taste for them is measured


def _entries(rows: list[dict], event: str, index: dict[str, str]) -> dict[str, dict[int, list[dict]]]:
    """alias -> batch_no -> the batch's jokes ({key, rank, laughed, seconds}), as the design knows them."""
    out: dict[str, dict[int, list[dict]]] = {}
    for r in rows:
        if r["event"] != event:
            continue
        keys = [r["joke_key"], *[m for m in r["member_keys"].split("|") if m]]
        k = next((index[m] for m in keys if m in index), None)
        if k is not None:
            out.setdefault(r["alias"], {}).setdefault(int(r["batch_no"]), []).append(
                {"key": k, "rank": r["rank"], "laughed": r["laughed"] or 0, "seconds": r["seconds"]})
    return out


def _top(rows: list[dict], field: str, reverse: bool, n: int = TOP_N) -> list[dict]:
    """The first n by `field`; ties at the n-th place are all kept, so the table does not pick arbitrarily."""
    rows = sorted(rows, key=lambda r: r[field], reverse=reverse)
    if len(rows) <= n:
        return rows
    cut = rows[n - 1][field]
    return [r for r in rows if (r[field] >= cut if reverse else r[field] <= cut)]


def _pair_best(couples: list[dict], most: bool) -> list[dict]:
    """The pair(s) of one language that agree most (or least); among equals, the pair with most shared joke pairs wins, and a
    tie after that names both."""
    if not couples:
        return []
    key = (lambda c: (c["agreement"], c["shared"])) if most else (lambda c: (-c["agreement"], c["shared"]))
    best = max(key(c) for c in couples)
    return [c for c in couples if key(c) == best]


def awards_section(design: dict, source, events=EVENTS) -> dict:
    """Awards for the friends, by alias and language. Only friends with at least MIN_BATCHES batches in a language compete,
    except the Speed Demon (no floor). The Oracle is judged against the golden ranking computed *without* the friend's own ratings."""
    rows = analyze.ratings_rows(source)
    people, speeds = [], []
    for ev in events:
        d = design[ev]
        items = list(d["jokes"])
        ent = _entries(rows, ev, analyze.key_index(d))
        rankings = {a: [[x["key"] for x in sorted(b, key=lambda x: x["rank"])] for b in bs.values() if len(b) >= 2] for a, bs in ent.items()}
        full = analyze.fit_pl([r for rs in rankings.values() for r in rs], items)
        for a, bs in ent.items():
            for no, b in bs.items():
                speeds.append({"alias": a, "event": ev, "language": LANGUAGES[ev], "batch": no, "seconds": b[0]["seconds"]})
        eligible = {a: bs for a, bs in ent.items() if len(bs) >= MIN_BATCHES}
        pairs: dict[str, dict[frozenset, str]] = {}
        for a, bs in eligible.items():
            others = [r for b, rs in rankings.items() if b != a for r in rs]
            gold = analyze.fit_pl(others, items, start=full)
            rhos = [analyze.spearman(list(range(len(r))), [-gold[k] for k in r]) for r in rankings[a]]
            jokes = [x for b in bs.values() for x in b]
            laughed = sum(x["laughed"] for x in jokes)
            inverted = laugh_pairs = 0  # a joke that made the friend laugh against one that did not, in the same batch
            for b in bs.values():
                for x, y in __import__("itertools").permutations(b, 2):
                    if x["laughed"] and not y["laughed"]:
                        laugh_pairs += 1
                        inverted += x["rank"] > y["rank"]
            length = [len(d["jokes"][x["key"]]["text"]) for x in jokes]
            short_taste = analyze.spearman(length, [x["rank"] for x in jokes])  # + : the longer, the lower it was ranked
            stock = [x["rank"] for x in jokes if len(writers_of(x["key"], d["jokes"][x["key"]]["members"])) >= STOCK_MODELS]
            rest = [x["rank"] for x in jokes if len(writers_of(x["key"], d["jokes"][x["key"]]["members"])) < STOCK_MODELS]
            stock_edge = statistics.fmean(rest) - statistics.fmean(stock) if len(stock) >= MIN_STOCK_SEEN and rest else None  # + : ranks stock jokes better
            people.append({
                "alias": a, "event": ev, "language": LANGUAGES[ev], "batches": len(bs), "jokes": len(jokes),
                "agreement": _num(statistics.fmean(rhos), 3), "laughed": laughed, "laugh_rate": _num(laughed / len(jokes), 4),
                "inverted": inverted, "laugh_pairs": laugh_pairs, "short_taste": _num(short_taste, 3),
                "stock_seen": len(stock), "stock_edge": _num(stock_edge, 2),
            })
            pr = {}
            for b in bs.values():
                for x, y in __import__("itertools").combinations(b, 2):
                    pr[frozenset((x["key"], y["key"]))] = x["key"] if x["rank"] < y["rank"] else y["key"]
            pairs[a] = pr
        for a, c in __import__("itertools").combinations(sorted(pairs), 2):
            shared = pairs[a].keys() & pairs[c].keys()
            if len(shared) >= MIN_SHARED_PAIRS:
                same = sum(1 for p in shared if pairs[a][p] == pairs[c][p])
                people.append({"pair": [a, c], "event": ev, "language": LANGUAGES[ev], "shared": len(shared), "same": same, "agreement": _num(same / len(shared), 3)})
    singles = [p for p in people if "alias" in p]
    couples = [p for p in people if "pair" in p]
    stockers = [p for p in singles if p["stock_edge"] is not None]
    per_language = lambda field, reverse: {ev: _top([p for p in singles if p["event"] == ev], field, reverse) for ev in events}
    fastest = sorted(speeds, key=lambda s: s["seconds"])[:TOP_N]
    return {
        "min_batches": MIN_BATCHES, "min_shared_pairs": MIN_SHARED_PAIRS,
        "entries": len(singles), "per_language": {ev: sum(1 for p in singles if p["event"] == ev) for ev in events},
        "batches_timed": len(speeds), "pairs_compared": len(couples),
        "oracle": per_language("agreement", True), "contrarian": per_language("agreement", False),
        "speed_demon": fastest,
        "easiest_to_amuse": per_language("laugh_rate", True),
        "head_over_heart": _top([p for p in singles if p["inverted"]], "inverted", True),  # a zero is no win
        "laugh_pairs": sum(p["laugh_pairs"] for p in singles), "inverted_pairs": sum(p["inverted"] for p in singles),
        "laughing_entries": sum(1 for p in singles if p["laugh_pairs"]),
        "short_and_sweet": {ev: _top([p for p in singles if p["event"] == ev and p["short_taste"] >= MIN_TILT], "short_taste", True) for ev in events},
        "long_haul": {ev: _top([p for p in singles if p["event"] == ev and p["short_taste"] <= -MIN_TILT], "short_taste", False) for ev in events},
        "traditionalist": _top(stockers, "stock_edge", True), "avant_garde": _top(stockers, "stock_edge", False),
        "stock_entries": len(stockers),
        "soulmates": {ev: _pair_best([c for c in couples if c["event"] == ev], True) for ev in events},
        "opposites": {ev: _pair_best([c for c in couples if c["event"] == ev], False) for ev in events},
        "overall_laugh_rate": _num(sum(p["laughed"] for p in singles) / sum(p["jokes"] for p in singles), 4),
    }


def build_awards(source: Path | None = None, results_dir: Path | None = None) -> Path:
    source = Path(source or rating.PUBLIC_CSV)
    design = judge.load_design()
    return write("awards", awards_section(design, source), [source, judge.DESIGN_PATH], results_dir)


# ---- section 6: the languages side by side -------------------------------------------------------------------

def _pair_rhos(table: dict[str, dict[str, float]], events: tuple[str, ...]) -> list[dict]:
    """Rank correlation between two languages over the items (models, judges) that have a number in both."""
    out = []
    for i, a in enumerate(events):
        for b in events[i + 1:]:
            both = [m for m in table[a] if m in table[b]]
            rho = analyze.spearman([table[a][m] for m in both], [table[b][m] for m in both]) if len(both) >= 3 else None
            out.append({"a": a, "b": b, "n": len(both), "rho": _num(rho, 2)})
    return out


SPECIALISTS = ("eurollm-22b", "aya-expanse-32b", "qwen-hun-27b", "qwen3.8-27B", "gemma4-31b")  # trained for these languages, and the general models next to them


def languages_section(jokes: dict, writers: dict, judges: dict, events=EVENTS) -> dict:
    """The three languages next to each other: how solid the friends' ranking is, and whether strength carries over.

    Writers: a model's average standing in one language against another. Judges: a judge's agreement with the friends.
    """
    wz = {ev: {r["model"]: r["mean_z"] for r in writers["leaderboard"][ev] if r["mean_z"] is not None} for ev in events}
    jr = {ev: {j["judge"]: j["rho"] for j in judges["events"][ev]["judges"] if j["rho"] is not None} for ev in events}
    all_w = [m for m in wz[events[0]] if all(m in wz[ev] for ev in events)]
    all_j = [m for m in jr[events[0]] if all(m in jr[ev] for ev in events)]
    per = {}
    for ev in events:
        rho = sorted(jr[ev].values())
        per[ev] = {
            "language": jokes[ev]["language"], "jokes": jokes[ev]["jokes"], "friends": jokes[ev]["friends"], "batches": jokes[ev]["batches"],
            "reliability": judges["events"][ev]["reliability"], "ceiling": judges["events"][ev]["ceiling"],
            "writers": len(wz[ev]), "judges": len(rho), "median_judge_rho": _num(statistics.median(rho), 3),
            "best_judge": max(jr[ev], key=jr[ev].get), "best_judge_rho": _num(max(rho), 3),
            "wrote": sum(r["jokes"] for r in writers["leaderboard"][ev]),
        }
    spec = {}
    for m in SPECIALISTS:
        for ev in events:
            board = [row for row in writers["leaderboard"][ev] if row["mean_z"] is not None]
            for rank, row in enumerate(board, 1):
                if row["model"] == m:
                    spec.setdefault(m, {})[ev] = {"rank": rank, "of": len(board), "mean_z": _num(row["mean_z"], 2), "jokes": row["jokes"]}
    return {
        "events": per, "specialists": spec,
        "writers": {"pairs": _pair_rhos(wz, events), "in_all": len(all_w),
                    "points": [{"model": m, **{ev: _num(wz[ev][m], 2) for ev in events}} for m in all_w],
                    "above_average_everywhere": [m for m in all_w if all(wz[ev][m] > 0 for ev in events)]},
        "judges": {"pairs": _pair_rhos(jr, events), "in_all": len(all_j),
                   "points": [{"judge": m, **{ev: _num(jr[ev][m], 3) for ev in events}} for m in all_j]},
    }


def build_languages(results_dir: Path | None = None) -> Path:
    inputs = {n: read(n, results_dir) for n in ("jokes", "writers", "judges")}
    return write("languages", languages_section(**inputs), [Path(results_dir or RESULTS_DIR) / f"{n}.json" for n in inputs], results_dir)


# ---- section 5: humans against AIs --------------------------------------------------------------------------

FRIENDS_LOGS = (DATA_DIR / "judgments_friends_api.jsonl", DATA_DIR / "judgments_friends_local.jsonl")
TWIN_MIN_BATCHES = 3  # batches a friend must have ranked in a language for a judge to count as agreeing with them every time
PANEL_SIZES = (1, 2, 3, 5, 8, 13, 21)  # friends in a panel; the last point is always "everybody else"
PANEL_DRAWS = 8


def _batch_rho(order: list[str], other) -> float:
    """Rank correlation between a friend's order of five jokes (best first) and another ordering or strength per joke.

    `other` is a dict of strengths (higher is better) or a list of keys (best first). A panel that knows nothing about
    these jokes (all tied) counts as no agreement, 0."""
    if isinstance(other, dict):
        score = [-math.log(other[k]) for k in order]
    else:
        pos = {k: i for i, k in enumerate(other)}
        score = [pos[k] for k in order]
    r = analyze.spearman(list(range(len(order))), score)
    return 0.0 if r != r else r


def _curve_point(n: int, vals: list[float], rng: random.Random, rounds: int = 1000) -> dict:
    boots = sorted(statistics.fmean(rng.choices(vals, k=len(vals))) for _ in range(rounds))
    return {"friends": n, "mean": _num(statistics.fmean(vals), 3), "lo": _num(boots[int(.05 * rounds)], 3), "hi": _num(boots[int(.95 * rounds) - 1], 3)}


def equivalent_friends(curve: list[dict], value: float) -> dict:
    """Where on the panel curve a judge's score falls: interpolated on a log scale of the number of friends."""
    pts = [(p["friends"], p["mean"]) for p in curve]
    if value <= pts[0][1]:
        return {"friends": None, "where": "below one friend"}
    if value >= pts[-1][1]:
        return {"friends": pts[-1][0], "where": "at least everybody else"}
    for (n0, v0), (n1, v1) in zip(pts, pts[1:]):
        if v0 <= value <= v1:
            t = (value - v0) / (v1 - v0) if v1 > v0 else 0.0
            return {"friends": _num(math.exp(math.log(n0) + t * (math.log(n1) - math.log(n0))), 1), "where": "between"}
    return {"friends": None, "where": "below one friend"}


def humans_vs_ai_section(design: dict, fdesign: dict, source, records: list[dict], events=EVENTS, seed: int = 1,
                         draws: int = PANEL_DRAWS) -> dict:
    """The judges against the friends on the friends' own batches.

    The yardstick is how well something predicts a friend's ranking of their own five jokes, as a rank correlation per
    batch, averaged. A panel of N other friends predicts with the Plackett-Luce ranking of their ratings; a judge
    predicts with the ranking it gave the same five jokes. The judge is then read off the panel's curve: it is worth about
    as many friends as the curve says."""
    rows = analyze.ratings_rows(source)
    rng = random.Random(seed)
    cur = judge.latest(records)
    out = {"events": {}, "panel_sizes": list(PANEL_SIZES), "draws": draws}
    tops = {"batches": 0, "winner": 0, "top2": 0, "exact": 0}  # judge-batches whose order of five matches the friend's
    trips: dict[tuple, list[int]] = {}  # (judge, friend, event) -> [batches, top-2 in order, exact]
    for ev in events:
        d, fd = design[ev], fdesign[ev]
        items = list(d["jokes"])
        ent = _entries(rows, ev, analyze.key_index(d))
        orders = {a: {no: [x["key"] for x in sorted(b, key=lambda x: x["rank"])] for no, b in bs.items() if len(b) >= 2} for a, bs in ent.items()}
        pool = {a: [o for o in bs.values()] for a, bs in orders.items()}
        # the panel curve
        per_batch: dict[int, dict[tuple, list[float]]] = {}
        for a, bs in orders.items():
            others = [b for b in pool if b != a]
            sizes = [n for n in PANEL_SIZES if n < len(others)] + [len(others)]
            for n in sizes:
                for _ in range(draws if n < len(others) else 1):
                    chosen = rng.sample(others, n) if n < len(others) else others
                    strength = analyze.fit_pl([o for b in chosen for o in pool[b]], items)
                    for no, o in bs.items():
                        per_batch.setdefault(n if n < len(others) else -1, {}).setdefault((a, no), []).append(_batch_rho(o, strength))
        curve = []
        everybody = [statistics.fmean(v) for v in per_batch.get(-1, {}).values()]
        for n in sorted(k for k in per_batch if k != -1):
            curve.append(_curve_point(n, [statistics.fmean(v) for v in per_batch[n].values()], rng))
        full = len({a for a in pool})  # friends in this language; the last point is "everybody else"
        curve.append(_curve_point(full - 1, everybody, rng))
        # the judges on the same batches
        who = {i: tuple(w) for i, w in enumerate(fd["who"])}
        scores: dict[str, dict[tuple, float]] = {}
        unreadable: dict[str, int] = {}
        for (j, e, batch, rep), r in cur.items():
            if e != ev or rep != 0 or batch >= len(fd["batches"]) or r["batch_hash"] != judge.batch_hash(fd["batches"][batch]):
                continue
            if not r["ranking"]:
                unreadable[j] = unreadable.get(j, 0) + 1
                continue
            a, no = who[batch]
            mine = orders.get(a, {}).get(no)
            if mine:
                scores.setdefault(j, {})[(a, no)] = _batch_rho(mine, r["ranking"])
                if len(mine) == 5 and len(r["ranking"]) == 5:
                    tops["batches"] += 1
                    tops["winner"] += mine[0] == r["ranking"][0]
                    tops["top2"] += mine[:2] == r["ranking"][:2]
                    tops["exact"] += mine == list(r["ranking"])
                    t = trips.setdefault((j, a, ev), [0, 0, 0])
                    t[0] += 1
                    t[1] += mine[:2] == r["ranking"][:2]
                    t[2] += mine == list(r["ranking"])
        judges = []
        for j, vals in scores.items():
            pt = _curve_point(0, list(vals.values()), rng)
            judges.append({"judge": j, "batches": len(vals), "unreadable": unreadable.get(j, 0), "mean": pt["mean"], "lo": pt["lo"], "hi": pt["hi"],
                           **{"equivalent": equivalent_friends(curve, pt["mean"])}})
        out["events"][ev] = {"language": LANGUAGES[ev], "friends": len(pool), "batches": sum(len(b) for b in orders.values()),
                             "curve": curve, "judges": sorted(judges, key=lambda r: -r["mean"])}
    # judge-friend pairs that agreed on the top two, in order, in every batch the friend ranked in that language (3 or more)
    twins = sorted(((k, t) for k, t in trips.items() if t[0] >= TWIN_MIN_BATCHES and t[1] == t[0]), key=lambda kv: (-kv[1][0], -kv[1][2], kv[0]))
    if tops["batches"]:
        n = tops["batches"]
        out["top_match"] = {"batches": n, "winner": round(tops["winner"] / n, 4), "winner_chance": 0.2, "top2": round(tops["top2"] / n, 4),
                            "top2_chance": 0.05, "exact": round(tops["exact"] / n, 4), "exact_chance": round(1 / 120, 4), "triplets": len(trips), "twin_count": len(twins),
                            "twins": [{"judge": j, "alias": a, "event": e, "language": LANGUAGES[e], "batches": t[0], "exact": t[2]} for (j, a, e), t in twins[:5]]}
    return out


def build_humans_vs_ai(source: Path | None = None, results_dir: Path | None = None, draws: int = PANEL_DRAWS) -> Path:
    source = Path(source or rating.PUBLIC_CSV)
    design, fdesign = judge.load_design(), judge.load_design(judge.FRIENDS_DESIGN_PATH)
    records = [r for p in FRIENDS_LOGS for r in judge.read_log(p)]
    return write("humans_vs_ai", humans_vs_ai_section(design, fdesign, source, records, draws=draws),
                 [source, judge.DESIGN_PATH, judge.FRIENDS_DESIGN_PATH, *[p for p in FRIENDS_LOGS if p.exists()]], results_dir)


# ---- the personal pages: a short summary per friend and language ----------------------------------------------

PERSONAL_PATH = DATA_DIR / "personal.json"  # private: never committed; deployed next to friends.json

AWARD_LISTS = (  # (results/awards.json key, name in the report); one winner row per language or one list
    ("oracle", "The Oracle"), ("contrarian", "The Contrarian"), ("speed_demon", "The Speed Demon"),
    ("easiest_to_amuse", "Easiest to Amuse"), ("head_over_heart", "Head over Heart"), ("short_and_sweet", "Short and Sweet"),
    ("long_haul", "The Long Haul"), ("traditionalist", "The Traditionalist"), ("avant_garde", "The Avant-Gardist"),
    ("soulmates", "The Soulmates"), ("opposites", "The Opposites"),
)


def awards_of(awards: dict, alias: str, event: str) -> list[dict]:
    """The awards of one friend in one language, as {"award", "with"?}; a pair award names the other friend."""
    out = []
    for key, name in AWARD_LISTS:
        rows = awards.get(key) or []
        rows = [r for ev_rows in rows.values() for r in ev_rows] if isinstance(rows, dict) else rows
        for r in rows:
            if r.get("event") != event:
                continue
            if r.get("alias") == alias:
                out.append({"award": name})
            elif alias in r.get("pair", []):
                out.append({"award": name, "with": next(x for x in r["pair"] if x != alias)})
    return out


def personal_section(design: dict, fdesign: dict, source, records: list[dict], awards: dict, events=EVENTS) -> dict:
    """What each friend did in each language, for their own closing page.

    Everything is counted per friend and language (a friend with two links has two entries). A friend with fewer than
    MIN_BATCHES batches in a language gets counts and no comparisons: the agreement, the closest judge and the awards
    need the same floor as the awards in the report."""
    rows = analyze.ratings_rows(source)
    cur = judge.latest(records)
    out: dict[str, dict[str, dict]] = {}
    overall: dict[str, float] = {}
    for ev in events:
        d, fd = design[ev], fdesign[ev]
        items = list(d["jokes"])
        ent = _entries(rows, ev, analyze.key_index(d))
        orders = {a: {no: [x["key"] for x in sorted(b, key=lambda x: x["rank"])] for no, b in bs.items() if len(b) >= 2} for a, bs in ent.items()}
        rankings = {a: list(bs.values()) for a, bs in orders.items()}
        full = analyze.fit_pl([r for rs in rankings.values() for r in rs], items)
        eligible = [a for a, bs in ent.items() if len(bs) >= MIN_BATCHES]
        agreement = {}
        for a in eligible:
            gold = analyze.fit_pl([r for b, rs in rankings.items() if b != a for r in rs], items, start=full)
            agreement[a] = statistics.fmean(analyze.spearman(list(range(len(r))), [-gold[k] for k in r]) for r in rankings[a])
        jokes_total = sum(len(b) for bs in ent.values() for b in bs.values())
        laughed_total = sum(x["laughed"] for bs in ent.values() for b in bs.values() for x in b)
        overall[ev] = laughed_total / jokes_total
        # the judges on this friend's own batches (first pass, as in section 4)
        who = {i: tuple(w) for i, w in enumerate(fd["who"])}
        close: dict[str, dict[str, list[float]]] = {}
        for (j, e, batch, rep), r in cur.items():
            if e != ev or rep != 0 or batch >= len(fd["batches"]) or r["batch_hash"] != judge.batch_hash(fd["batches"][batch]) or not r["ranking"]:
                continue
            a, no = who[batch]
            mine = orders.get(a, {}).get(no)
            if a in agreement and mine:
                close.setdefault(a, {}).setdefault(j, []).append(_batch_rho(mine, r["ranking"]))
        for a, bs in ent.items():
            jokes = [x for b in bs.values() for x in b]
            laughed = sum(x["laughed"] for x in jokes)
            entry = {"language": LANGUAGES[ev], "batches": len(bs), "jokes": len(jokes), "laughed": laughed,
                     "laugh_rate": _num(laughed / len(jokes), 4), "laugh_rate_all": _num(overall[ev], 4),
                     "fastest_seconds": min(b[0]["seconds"] for b in bs.values())}
            if a in agreement:
                others = [v for k, v in agreement.items() if k != a]
                entry["agreement"] = _num(agreement[a], 3)
                entry["closer_than"] = _num(sum(v < agreement[a] for v in others) / len(others), 3) if others else None
                scored = {j: statistics.fmean(v) for j, v in close.get(a, {}).items()}
                if scored:
                    best = max(scored, key=lambda j: (scored[j], j))
                    entry["closest_judge"] = {"judge": best, "agreement": _num(scored[best], 2)}
                entry["awards"] = awards_of(awards, a, ev)
            out.setdefault(a, {})[ev] = entry
    return {"min_batches": MIN_BATCHES, "events": list(events), "friends": out}


def build_personal(source: Path | None = None, path: Path | None = None) -> Path:
    """Write data/personal.json (private). Needs results/awards.json and the judges' logs on the friends' batches."""
    source = Path(source or rating.PUBLIC_CSV)
    design, fdesign = judge.load_design(), judge.load_design(judge.FRIENDS_DESIGN_PATH)
    records = [r for p in FRIENDS_LOGS for r in judge.read_log(p)]
    awards = read("awards")
    data = personal_section(design, fdesign, source, records, awards)
    inputs = [source, judge.DESIGN_PATH, judge.FRIENDS_DESIGN_PATH, RESULTS_DIR / "awards.json", *[p for p in FRIENDS_LOGS if p.exists()]]
    path = Path(path or PERSONAL_PATH)
    path.write_text(json.dumps({"meta": header("personal", inputs), **data}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path
