"""Numbers for the report, one JSON file per section in results/.

Every file has a small header saying what it was computed from, so a stale one can be spotted.
Only aliases and counts go in: these files are committed.
"""

from __future__ import annotations

import hashlib
import json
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
