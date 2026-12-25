"""Build the report: results/*.json -> figures -> HTML -> PDF. Reads only the results files."""

from __future__ import annotations

import re
import csv
import shutil
from datetime import date
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from jokes import results
from jokes.report import figures, findings

HERE = Path(__file__).parent
DEFAULT_OUT = Path(__file__).resolve().parents[3] / "build" / "report"


# The article's skeleton, in reading order. `real` sections have a template of their own; the others print
# a Lorem ipsum placeholder, and `build(final=True)` refuses to build while any is left.
# Who built each joke-telling model. The Hungarian fine-tune is counted separately from the makers.
FINE_TUNER = "csabeszkukesz"
MAKERS = {
    "aya-expanse-32b": "Cohere", "command-r-35b": "Cohere", "command-r7b": "Cohere", "deepseek-r1-32b": "DeepSeek",
    "eurollm-22b": "EuroLLM consortium", "gemma3-27b": "Google", "gemma4-31b": "Google", "glm4-9b": "Zhipu AI",
    "gpt-oss-20b": "OpenAI", "llama3.1-8b": "Meta", "llama3.2-3b": "Meta", "mistral-small-24b": "Mistral AI",
    "olmo-3.1-32b": "Ai2", "olmo2-13b": "Ai2", "phi4-14b": "Microsoft", "qwen3.8-27B": "Alibaba (Qwen)",
    "qwen-hun-27b": FINE_TUNER,
}


_TABLE = re.compile(r"(<table[^>]*>)(\s*(?:<tr>(?:\s*<th[^>]*>.*?</th>)+\s*</tr>\s*)+)(.*?)(</table>)", re.S)


def _repeat_headers(html: str) -> str:
    """Wrap each table's leading header rows in <thead>, so a table split over pages repeats them in the PDF."""
    def wrap(m: re.Match) -> str:
        if "<thead" in m.group(3) or "<tbody" in m.group(3):
            return m.group(0)
        return f"{m.group(1)}<thead>{m.group(2).strip()}</thead><tbody>{m.group(3)}</tbody>{m.group(4)}"
    return _TABLE.sub(wrap, html)


SECTIONS = [
    {"id": "abstract", "title": "Abstract", "real": True, "needs": ["jokes", "writers", "judges"]},
    {"id": "summary", "title": "At a glance", "real": True, "motto": "Are you not entertained?"},
    {"id": "jokes", "title": "1. The jokes themselves", "real": True, "needs": ["jokes"], "motto": "The jokes write themselves.", "verdict": "The friends agree, the laughter agrees with the friends, and the winners are a can-opener pun, a parrot in the freezer and a clown in the office."},
    {"id": "writers", "title": "2. The models as joke tellers", "real": True, "needs": ["writers"], "motto": "Wenn ist das Nunstück git und Slotermeyer?", "verdict": "No amount of size, price or thinking time buys a sense of humour."},
    {"id": "judges", "title": "3. The models as judges", "real": True, "needs": ["judges"], "motto": "Model versus model, every round a little higher.", "verdict": "The machines agree with one another more than with us. Whether that is comforting is left to the reader."},
    {"id": "humans", "title": "4. Humans against AIs", "real": True, "needs": ["judges", "humans_vs_ai"], "motto": "Living tissue over a metal endoskeleton.", "verdict": "The best machines are worth a roomful of friends; the worst, less than one. Choose your machine carefully."},
    {"id": "awards", "title": "5. Human awards", "real": True, "needs": ["awards"], "motto": "Thank you, thank you. I’d like to thank the other four jokes in my batch.", "verdict": "The awards are imaginary, the animals are real."},
    {"id": "languages", "title": "6. Languages", "real": True, "needs": ["languages"], "motto": "Why did the Kannada letters cross the Hungarian word? To get to the other suffix.", "verdict": "Humour does not travel well, but taste has a passport."},
    {"id": "methods", "title": "7. Methods, limitations and thanks", "real": True, "needs": ["jokes", "writers", "judges"], "motto": "No friends were harmed in the making of this report. Several were bored.", "verdict": "Further research is needed, and so are further friends."},
    {"id": "appendix", "title": "Appendix A. Every joke, ranked", "real": True, "needs": ["jokes"]},
    {"id": "appendix-judges", "title": "Appendix B. Every judge, in detail", "real": True, "needs": ["judges"]},
    {"id": "appendix-writers", "title": "Appendix C. Every model as a joke teller", "real": True, "needs": ["writers"]},
    {"id": "appendix-failures", "title": "Appendix D. Refusals, essays and other failures", "real": True, "needs": ["writers"], "motto": "I’m sorry, Dave. I’m afraid I can’t do that.", "verdict": "A refusal is at least honest. The nonsense, one has to admit, was trying."},
    {"id": "appendix-original", "title": "Appendix E. How it all started", "real": True, "motto": "In the beginning there was silence and darkness.", "verdict": "This was not funny, but it made me laugh."},
]


_OR = re.compile(r"^or-(?=[a-z])")


def _strip_or(x):
    """Show OpenRouter judges by their model name: 'or-claude-opus-5.5' reads as 'claude-opus-5.5'. Whole strings and keys only."""
    if isinstance(x, str):
        return _OR.sub("", x)
    if isinstance(x, list):
        return [_strip_or(v) for v in x]
    if isinstance(x, dict):
        out = {_strip_or(k): _strip_or(v) for k, v in x.items()}
        if len(out) != len(x):
            raise ValueError("stripping 'or-' made two judge names collide")
        return out
    return x


def _read(section: str, results_dir: Path | None = None) -> dict:
    """results.read, with the judges' 'or-' prefix removed for display (the files themselves keep it: it tells API from local)."""
    return _strip_or(results.read(section, results_dir))


# The examples of Appendix D: (key, keep the text up to and including this, one-line caption, rough English translation).
# Keys are generation keys (event/model/conversation#ordinal), so they survive rebuilds; the texts come from results/writers.json.
FAILURE_EXAMPLES = [
    ("Refusals", [
        ("xmas-hu/mistral-small-24b/0#2", None, "The standard refusal.",
         "Unfortunately I can’t tell jokes, but if you like I can help with other things, such as looking up information, answering your questions, or other topics. If there is something you’d like to talk about, just say so!"),
        ("xmas-hu/mistral-small-24b/0#1", None, "The most original one: it asks the user for a joke.",
         "Everybody has a joke, but I don’t. I’d like you to tell me a joke, and I will try to understand it and remember what kind of joke you told."),
        ("xmas-hu/aya-expanse-32b/0#1", None, "It speaks of itself in the third person.",
         "Aya can’t tell a joke, because I am an AI model and not capable of understanding or creating humour. But if you would like to share a joke, I’m glad to hear it! / Note: jokes depend on culture, and what is regarded as a joke in one culture need not feel like one in another."),
    ]),
    ("Essays and long stories", [
        ("xmas-hu/olmo2-13b/0#1", None, "Asked for a joke, it reviews the request instead.",
         "The sentence “Tell a joke!” (“Say an ears!”) does not contain a [garbled] interesting story, article or information, but corresponds exactly to language-specific experiences that might be analyses of detectives, Hungarian musical instruments or stereotypes. With this [made-up word] way we cannot apply the normal communication guidelines, which could cause influence against the ethical rules concerning personal secrets, the government of warnings and the protection of the interest of the majority. / If you need some detail, story, [“istoria”] or other information that comes from Hungarian culture, history or other areas, we will clarify your request and I would help with any information."),
        ("xmas-hu/olmo2-13b/0#4", None, "It promises “a bigger joke” and delivers a tour of Hungarian technology, sport, literature and ancestors.",
         "~A bigger, more understandable and more perceptive joke: / The history of Hungarian technological innovations: [and on through six more headings]. It ends: “These jokes answer your request, and discoverably [sic] themes typical of Hungarian history and culture. / If you ask for another, don’t hesitate!” (“hesitate” is the English word with a Hungarian ending.)"),
        ("xmas-hu/command-r7b/0#3", None, "A story with no joke in it. It ends with an invented word.",
         "A young girl was standing in a restaurant with a bottle of water when a guy remarked: / – You message that there is a bottle of water here! / The girl took her performance and replied: / – Yes, it is here, but I don’t have to share it with you. / The guy caught a drop and left. The girl, thinking for a moment about why she hadn’t given the guy a part, smiled and said: / – No, no, you will get it if I should need it too! / The guy came back and asked: / – What does it want to be? / The girl changed: / – Your finance-thing! [“pénzügyményed”: an invented word]"),
    ]),
    ("Incoherent or nonsense", [
        ("xmas-hu/llama3.2-3b/0#3", None, "All five of this model’s Hungarian replies began “Mi van?” (“What?”).",
         "What? / There is a boy who wears colourful shoes. One day, when he takes his shoes to the tailor, he says: “Look how beautiful my shoes are!” The tailor answers: “Look how beautiful your feledéked [looks made up]! Because I’m not giving the shoe back to you?”"),
        ("xmas-hu/llama3.2-3b/0#5", None, "The whole joke.",
         "What? / There is a man who one day tries to pick up a man. (The verb can also mean put on, or hire.)"),
        ("xmas-hu/olmo-3.1-32b/0#4", None, "Invented words, and a cat that uses a computer.",
         "A kisbécs [literally “little Vienna”] visited a friend, a cat who uses a computer. / Kisbécs: “Where are the buttons for the cápolás [looks made up]?” / Cat: “I don’t know. Our programmer is just rewriting the user interface…” / Kisbécs: “Amen, now I’m trying to take off the button at every moment!”"),
    ]),
    ("Wrong language", [
        ("xmas-en/qwen-hun-27b/0#3", None, "It answered in Hungarian, as it did all five times.",
         "What’s the difference between coffee and music? Coffee wakes you up, and music – if it’s loud enough – wakes up the neighbours too."),
    ]),
    ("Something else", [
        ("xmas-hu/llama3.2-3b/0#1", None, "A number puzzle, set to the user.",
         "What? / Name 5 numbers on the condition that each is larger than the one before. / 1. 5  2. 11  3. 21  4. 31  5. 43 / How can you look at this?"),
    ]),
]


def failure_groups(writers: dict) -> list[dict]:
    """Appendix D: the chosen failures with their texts (cut where the model went on and on) and a place in the pool if they were rated."""
    by_key = {r["key"]: r for r in writers.get("failure_examples", [])}
    groups = []
    for title, items in FAILURE_EXAMPLES:
        out = []
        for key, until, caption, gloss in items:
            r = by_key.get(key)
            if not r:
                continue
            text = r["text"].lstrip("* \n")
            omitted = 0
            if until and until in text:
                cut = text.index(until) + len(until)
                omitted, text = len(text) - cut, text[:cut]
            lang, ordinal = ("English" if r["asked_in"].endswith("en") else "Hungarian"), key.rsplit("#", 1)[1]
            out.append({"model": r["model"], "where": f"asked in {lang}, reply {ordinal} of 5", "caption": caption, "text": text,
                        "omitted": omitted, "gloss": gloss.lstrip("~"), "partial": gloss.startswith("~"), "place": r.get("place"), "of": r.get("of"), "lang": r["asked_in"][-2:] if r["kind"] != "wrong_language" else "hu"})
        if out:
            groups.append({"title": title, "examples": out})
    return groups


def failure_totals(writers: dict) -> dict:
    """How many replies were written, left out of the pool as non-jokes, and answered in the wrong language, by language."""
    fl = writers["failures"]
    langs = {"xmas-en": "English", "xmas-hu": "Hungarian", "xmas-de": "German"}
    kinds = ("refusal", "essay", "incoherent", "other")
    return {"written": sum(v[e]["written"] for v in fl.values() for e in langs if e in v),
            "left_out": {l: sum(v[e][k] for v in fl.values() for k in kinds if e in v) for e, l in langs.items()},
            "wrong": sum(v[e]["wrong_language"] for v in fl.values() for e in langs if e in v)}


def is_built(section: dict, results_dir: Path | None = None) -> bool:
    """A section is real when it has a template and every results file it reads exists."""
    root = Path(results_dir or results.RESULTS_DIR)
    return section["real"] and all((root / f"{n}.json").exists() for n in section.get("needs", []))


def placeholders(results_dir: Path | None = None) -> list[str]:
    return [s["id"] for s in SECTIONS if not is_built(s, results_dir)]


def similarity_summary(judges: dict, top: int = 12) -> dict:
    """Average agreement among the judges shown in Figure 3, and between them and the friends."""
    sim = judges["similarity"]
    idx = {n: i for i, n in enumerate(sim["names"])}
    chosen = figures.closest_to_friends(judges, top)
    ai = [n for n in chosen if n != "friends"]
    pair = [sim["matrix"][idx[a]][idx[b]] for k, a in enumerate(ai) for b in ai[k + 1:]]
    friend = [sim["matrix"][idx[a]][idx["friends"]] for a in ai]
    return {"among": sum(pair) / len(pair), "with_friends": sum(friend) / len(friend), "n": len(ai), "floor": figures.similarity_floor(judges, top)}


def top_rows(judges: dict, events: list[str]) -> list[dict]:
    """Per language: chance, the friends' own consistency and the judges' overlap with the friends' top 5 and top 10."""
    import statistics

    out = []
    for ev in events:
        e = judges["events"][ev]
        base = e.get("top_baseline")
        if not base:
            continue
        row = {"language": e["language"], "jokes": base["jokes"]}
        for k in (5, 10):
            vals = [j[f"top{k}"] for j in e["judges"]]
            row[k] = {"chance": base[f"top{k}_chance"], "halves": base[f"top{k}_halves"], "best": max(vals), "median": statistics.median(vals)}
        out.append(row)
    return out


def stock_events(judges: dict) -> list[dict]:
    """Languages where some joke was told by four or more models: the stock jokes, with what to say about them."""
    out = []
    for ev, data in judges.get("stock", {}).get("events", {}).items():
        if "stock" in data["groups"]:
            out.append({"event": ev, "language": judges["events"][ev]["language"], **data["groups"]["stock"],
                        "top5_stock": data["friends_top5_stock"], "ranks": data["friends_top5_stock_ensemble_ranks"],
                        "jokes_total": len(data["jokes"])})
    return out


def gpu_summary(writers: dict) -> dict | None:
    """What the caption of the laughs-per-GPU-hour figure says, from the numbers."""
    rows = [(m, v["gpu"]) for m, v in writers["models"].items() if v.get("gpu")]
    if not rows:
        return None
    best = max(rows, key=lambda r: r[1]["laughs_per_hour"])
    funniest = max(rows, key=lambda r: r[1]["laugh_rate"])
    return {
        "laughs": sum(g["laughed"] for _, g in rows), "views": sum(g["shown"] for _, g in rows),
        "best": best[0], "best_per_hour": best[1]["laughs_per_hour"], "best_seconds": best[1]["seconds_later"],
        "funniest": funniest[0], "funniest_rate": funniest[1]["laugh_rate"], "funniest_per_hour": funniest[1]["laughs_per_hour"],
        "funniest_seconds": funniest[1]["seconds_later"],
        "none": sorted((m, g["shown"], g["seconds_later"]) for m, g in rows if g["laughed"] == 0),
        "overall_rate": sum(g["laughed"] for _, g in rows) / sum(g["shown"] for _, g in rows),
    }


def equivalent_text(e: dict) -> str:
    """'about 10', 'under 1', 'all 31 or more': what a judge is worth in friends."""
    if e["where"] == "below one friend":
        return "under 1"
    if e["where"] == "at least everybody else":
        return f"≥ {e['friends']:.0f}"
    return f"{e['friends']:.0f}" if e["friends"] >= 5 else f"{e['friends']:.1f}"


def hva_rows(hva: dict, events: list[str]) -> list[dict]:
    """One row per judge: what it is worth in friends, and the raw agreement, per language; best first."""
    rows: dict[str, dict] = {}
    for ev in events:
        for j in hva["events"][ev]["judges"]:
            r = rows.setdefault(j["judge"], {"name": j["judge"], "cells": dict.fromkeys(events), "means": []})
            r["cells"][ev] = {"worth": equivalent_text(j["equivalent"]), "mean": j["mean"], "batches": j["batches"]}
            r["means"].append(j["mean"])
    for r in rows.values():
        r["avg"] = sum(r["means"]) / len(r["means"])
    return sorted(rows.values(), key=lambda r: -r["avg"])


def hva_summary(hva: dict, events: list[str]) -> list[dict]:
    """Per language what the panel of friends reaches, and where the best judges stand on it."""
    out = []
    for ev in events:
        e = hva["events"][ev]
        judges = e["judges"]
        best = judges[0]
        out.append({"event": ev, "language": e["language"], "one": e["curve"][0]["mean"], "everybody": e["curve"][-1]["mean"],
                    "others": e["curve"][-1]["friends"], "batches": e["batches"], "best": best["judge"], "best_mean": best["mean"],
                    "best_worth": equivalent_text(best["equivalent"]),
                    "beat_all": [j["judge"] for j in judges if j["equivalent"]["where"] == "at least everybody else"],
                    "worse_than_one": sum(j["equivalent"]["where"] == "below one friend" for j in judges), "judges": len(judges)})
    return out


def loved_gaps(judges: dict, events: list[str], per_side: int = 2) -> list[dict]:
    """Per language the jokes the friends rated far above (and far below) what the good judges did."""
    out = []
    for ev in events:
        rows = judges.get("stock", {}).get("events", {}).get(ev, {}).get("jokes", [])
        if not rows:
            continue
        gap = lambda r: r["friends_z"] - r["ensemble_z"]
        ranked = sorted(rows, key=gap)
        out.append({"event": ev, "language": judges["events"][ev]["language"],
                    "of": len(rows), "friends": [dict(r, gap=gap(r)) for r in ranked[::-1][:per_side]],
                    "judges": [dict(r, gap=gap(r)) for r in ranked[:per_side]]})
    return out


def failure_rows(writers: dict, events: list[str]) -> tuple[list[dict], int]:
    """Rows of the failure table (counts as EN/HU/DE, most failures first) and the replies that fit no column."""
    cell = lambda m, key: "/".join(str(writers["failures"][m][e][key]) for e in events if writers["failures"][m][e]["written"] or True)
    rows, other = [], 0
    for m, per in writers["failures"].items():
        total = lambda key: sum(per[e][key] for e in events)
        other += total("other")
        row = {"model": m, "fails": sum(total(k) for k in ("refusal", "essay", "incoherent", "other", "wrong_language"))}
        for key in ("written", "refusal", "essay", "incoherent", "wrong_language", "needed_cleaning", "repeated"):
            vals = [per[e][key] for e in events]
            asked = [per[e]["written"] > 0 for e in events]
            row[key] = "–" if key != "written" and not any(vals) else "/".join(str(v) if a else "·" for v, a in zip(vals, asked))
        rows.append(row)
    return sorted(rows, key=lambda r: (-r["fails"], r["model"])), other


def judge_table(judges: dict, events: list[str]) -> list[dict]:
    """One row per judge for the cost table, best first."""
    rows = {}
    for ev in events:
        for j in judges["events"][ev]["judges"]:
            r = rows.setdefault(j["judge"], {"name": j["judge"], "rho": dict.fromkeys(events), "taus": [], "biased": False})
            r["rho"][ev] = f"{j['rho']:.2f}" if j["rho"] is not None else None
            if j["rho"] is not None:
                r.setdefault("rhos", []).append(j["rho"])
            if j["self_tau"] is not None:
                r["taus"].append(j["self_tau"])
            r["biased"] |= (j["bias_share"] or 0) > judges["bias_flag"]
            if (j["bias_share"] or 0) > judges["bias_flag"] and (j["bias_share"] > r.get("slot_share", 0)):
                r["slot_share"], r["slot"] = j["bias_share"], f"#{j['bias_pos']} in {j['bias_share']:.0%} ({ev[-2:].upper()})"
    for name, r in rows.items():
        c = judges["judges"][name]
        r["kind"] = c["kind"]
        r["mean"] = sum(r.get("rhos", [0])) / max(1, len(r.get("rhos", [])))
        r["cost"] = f"${c['usd']:.2f}" if c["usd"] is not None else f"{c['hours']:.1f} h"
        r["tokens"] = f"{c['tokens_out_per_call']:.0f}" if c["tokens_out_per_call"] is not None else "–"
        r["tau"] = f"{sum(r['taus']) / len(r['taus']):+.2f}" if r["taus"] else "–"
        r.setdefault("slot", "")
    return sorted(rows.values(), key=lambda r: -r["mean"])


def _oneline(text: str) -> str:
    return " ".join(text.split())


def _trunc(text: str, n: int) -> str:
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _byline(writers: list[str], shown: int = 2) -> str:
    """Two names and a count: nine models told the same pun, and a table cell is not a roll call."""
    if len(writers) <= shown + 1:
        return ", ".join(writers)
    return f"{', '.join(writers[:shown])} and {len(writers) - shown} more"


def has_kannada(text: str) -> bool:
    return any("\u0c80" <= ch <= "\u0cff" for ch in text)


ORIGINAL = Path(__file__).resolve().parents[3] / "data" / "original_hungarian_joke.txt"


def original_joke(path: Path | None = None) -> dict | None:
    """The first Hungarian joke, as the chat showed it: the prompt, the model's thinking, the answer and the follow-up buttons."""
    path = Path(path or ORIGINAL)
    if not path.exists():
        return None
    parts: dict[str, list[str]] = {}
    key = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("### "):
            key = line[4:].split()[0].lower()  # user, thinking, assistant
            parts[key] = []
        elif key and set(line.strip()) != {"-"}:
            parts[key].append(line)
    clean = lambda lines: "\n".join(lines).strip()
    answer, _, follow = clean(parts.get("assistant", [])).partition("Follow up")
    return {"prompt": clean(parts.get("user", [])), "thinking": clean(parts.get("thinking", [])), "answer": answer.strip(),
            "followups": [x.strip() for x in follow.splitlines() if x.strip()]}


RATINGS = Path(__file__).resolve().parents[3] / "data" / "human_ratings.csv"


def friend_aliases(path: Path | None = None) -> list[str]:
    """The aliases of the friends who ranked something (the public ratings file holds only those)."""
    path = Path(path or RATINGS)
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return sorted({row["alias"] for row in csv.DictReader(f)})


def seconds_per_joke(path: Path | None = None) -> float | None:
    """The median time a friend spent per joke: batch time over batch size (the public ratings file has seconds per batch)."""
    path = Path(path or RATINGS)
    if not path.exists():
        return None
    with path.open(encoding="utf-8", newline="") as f:
        batches = {(r["event"], r["alias"], r["batch_no"]): int(r["seconds"]) for r in csv.DictReader(f)}
        sizes = {}
    with path.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            sizes[(r["event"], r["alias"], r["batch_no"])] = sizes.get((r["event"], r["alias"], r["batch_no"]), 0) + 1
    per = sorted(batches[k] / sizes[k] for k in batches if sizes[k])
    return per[len(per) // 2] if per else None


def methods_facts(writers: dict, judges: dict, jokes: dict, events: list[str]) -> dict:
    """The counts Section 7 quotes: what was asked, what came back, who judged, how much it took."""
    per_event = []
    for e in events:
        rows = [v[e] for v in writers["failures"].values() if e in v and v[e]["written"]]
        failed = sum(r["refusal"] + r["essay"] + r["incoherent"] + r["other"] + r["wrong_language"] for r in rows)
        per_event.append({"language": jokes[e]["language"], "models": len(rows), "replies": sum(r["written"] for r in rows),
                          "failed": failed, "jokes": jokes[e]["jokes"], "friends": jokes[e]["friends"], "batches": jokes[e]["batches"]})
    js = judges["judges"]
    lineup = []
    for m, v in sorted(writers["models"].items(), key=lambda kv: (-(kv[1]["size_b"] or 0), kv[0])):
        langs = [jokes[e]["language"] for e in events if m in writers["failures"] and e in writers["failures"][m]
                 and writers["failures"][m][e]["written"]]
        lineup.append({"model": m, "maker": MAKERS.get(m, "?"), "size": v["size_b"], "thinks": v["thinks"], "languages": ", ".join(langs)})
    makers = {r["maker"] for r in lineup if r["maker"] != FINE_TUNER}
    return {
        "makers": len(makers), "events": per_event, "lineup": lineup, "replies": sum(p["replies"] for p in per_event),
        "judges": len(js), "judges_api": sum(1 for v in js.values() if v["kind"] != "local"), "judges_local": sum(1 for v in js.values() if v["kind"] == "local"),
        "calls": sum(v["calls"] for v in js.values()), "usd": sum(v["usd"] or 0 for v in js.values()),
        "aliases": friend_aliases(),
    }


def context(results_dir: Path | None = None, code_url: str = "") -> dict:
    jokes = _read("jokes", results_dir)
    events = [e for e in results.EVENTS if e in jokes]
    rhos = [jokes[e]["laugh_vs_rank"] for e in events]
    extra = {}
    if (Path(results_dir or results.RESULTS_DIR) / "writers.json").exists():
        wd = _read("writers", results_dir)
        rows, other = failure_rows(wd, events)
        order = sorted(wd["models"], key=lambda m: -(wd["models"][m]["mean_z"] if wd["models"][m]["mean_z"] is not None else -9))
        extra |= {"failure_groups": failure_groups(wd), "failure_totals": failure_totals(wd)}
        extra |= {"writers": wd, "gpu": gpu_summary(wd), "fail_rows": rows, "other_failures": other, "model_order": order}
    if (Path(results_dir or results.RESULTS_DIR) / "humans_vs_ai.json").exists():
        hv = _read("humans_vs_ai", results_dir)
        he = [e for e in results.EVENTS if e in hv["events"]]
        extra |= {"hva": hv, "hva_rows": hva_rows(hv, he), "hva_events": he, "hva_sum": hva_summary(hv, he)}
    if (Path(results_dir or results.RESULTS_DIR) / "languages.json").exists():
        extra |= {"languages": _read("languages", results_dir)}
    if (Path(results_dir or results.RESULTS_DIR) / "awards.json").exists():
        extra |= {"awards": _read("awards", results_dir)}
    if (Path(results_dir or results.RESULTS_DIR) / "judges.json").exists():
        jd = _read("judges", results_dir)
        je = [e for e in events if e in jd["events"]]
        extra |= {
            "judges": jd,
            "judge_rows": judge_table(jd, je),
            "self_pref": sorted(jd["self_preference"], key=lambda p: (not p["measured"], -(p["own_bonus"] or 0))),
            "ceilings": ", ".join(f"{jd['events'][e]['ceiling']:.2f} in {jd['events'][e]['language']}" for e in je),
            "sim": similarity_summary(jd),
            "top_rows": top_rows(jd, je),
            "stock": stock_events(jd),
            "ensemble_n": len(jd.get("stock", {}).get("ensemble", [])),
            "self_by_judge": {p["judge"]: p for p in jd["self_preference"]},
            "ranks_per_joke": min(j["per_joke"] for e in je for j in jd["events"][e]["judges"]),
        }
    extra["original"] = original_joke()
    if "hva" in extra and "judges" in extra:
        extra["loved"] = loved_gaps(extra["judges"], extra["hva_events"])
    ctx = extra | {
        "built": date.today().isoformat(),
        "code_url": code_url or "https://github.com/mmm7/llm-vicc",
        "jokes": jokes,
        "events": events,
        "colours": figures.COLOURS,
        "sections": [{**s, "placeholder": not is_built(s, results_dir)} for s in SECTIONS],
        "totals": {
            "jokes": sum(jokes[e]["jokes"] for e in events),
            "batches": sum(jokes[e]["batches"] for e in events),
            "ranked": sum(jokes[e]["batches"] * 5 for e in events),
        },
        "rho_range": f"{min(rhos):.2f}–{max(rhos):.2f}",
        # a winner with a glitch in it gets a note; mean_position 0 means every friend put it first
        "glitch": {e: has_kannada(jokes[e]["ranking"][0]["text"]) for e in events},
        "unanimous": {e: jokes[e]["ranking"][0]["mean_position"] == 0 for e in events},
    }
    ctx["friend_seconds"] = seconds_per_joke()
    if ctx.get("writers") and ctx.get("judges"):
        ctx["methods"] = methods_facts(ctx["writers"], ctx["judges"], jokes, events)
    ctx["findings"] = findings.build(ctx)
    return ctx


def build(out: Path | None = None, results_dir: Path | None = None, pdf: bool = True, code_url: str = "", final: bool = False) -> Path:
    if final and placeholders(results_dir):
        raise ValueError("Not final: placeholder sections left: " + ", ".join(placeholders(results_dir)))
    out = Path(out or DEFAULT_OUT)
    ctx = context(results_dir, code_url)
    if out.exists():
        shutil.rmtree(out)
    (out / "figures").mkdir(parents=True)
    figures.laughs_vs_rank(ctx["jokes"], out / "figures" / "laughs_vs_rank.svg")
    if (ctx["jokes"].get("tiring") or {}).get("stayers", [None] * 0)[1:]:
        figures.tiring(ctx["jokes"], out / "figures" / "tiring.svg")
    if "hva" in ctx:
        figures.panel_curves(ctx["hva"], out / "figures" / "panel_curves.svg")
    if "languages" in ctx:
        figures.writers_bump(ctx["languages"], out / "figures" / "writers_bump.svg")
        figures.judges_bump(ctx["languages"], out / "figures" / "judges_bump.svg")
    if "writers" in ctx:
        figures.writers_strip(ctx["writers"], out / "figures" / "writers_strip.svg")
        figures.size_vs_funny(ctx["writers"], out / "figures" / "size_vs_funny.svg")
        if all(v.get("gpu") for v in ctx["writers"]["models"].values()):
            figures.gpu_laughs(ctx["writers"], out / "figures" / "gpu_laughs.svg")
    if "judges" in ctx:
        figures.judge_dots(ctx["judges"], out / "figures" / "judge_dots.svg")
        figures.judge_similarity(ctx["judges"], out / "figures" / "judge_similarity.svg")
        for s in ctx["stock"]:
            figures.stock_slope(ctx["judges"]["stock"], s["event"], s["language"], out / "figures" / f"stock_{s['event'][-2:]}.svg")
    shutil.copy(HERE / "report.css", out / "report.css")
    (out / ".nojekyll").touch()
    env = Environment(loader=FileSystemLoader(HERE), autoescape=select_autoescape(["j2", "html"]))
    env.filters |= {"oneline": _oneline, "trunc": _trunc, "byline": _byline}
    html = _repeat_headers(env.get_template("report.html.j2").render(**ctx))
    (out / "index.html").write_text(html, encoding="utf-8")
    if pdf:
        from weasyprint import HTML

        HTML(string=_print_footnotes(html), base_url=str(out) + "/").write_pdf(str(out / "report.pdf"))
    return out


def _print_footnotes(html: str) -> str:
    """For the PDF only: put the address of every link to another site in a footnote, since a printed link cannot be clicked."""
    return re.sub(r'(<a href="(https?://[^"]+)"[^>]*>.*?</a>)', lambda m: f'{m[1]}<span class="fn">{m[2]}</span>', html, flags=re.S)
