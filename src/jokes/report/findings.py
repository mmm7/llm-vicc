"""The findings of the report: one line for the summary page, a longer text for the box under the heading of the section
where the finding belongs. Every number comes from the results files, so a rebuild keeps them right; a finding whose
data is missing is left out.
"""
from __future__ import annotations

import math
import statistics

from markupsafe import Markup, escape

from jokes import analyze

LABEL = {"jokes": "Section 1", "writers": "Section 2", "judges": "Section 3", "humans": "Section 4", "awards": "Section 5", "languages": "Section 6",
         "appendix-original": "Appendix D"}


def _f(x: float, nd: int = 2) -> str:
    return f"{x:.{nd}f}"


def ORD(k: int) -> str:
    return f"{k}{'th' if 10 <= k % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(k % 10, 'th')}"


WORDS = ["none", "one", "two", "three", "four", "five"]


def _round_hundreds(x: float) -> str:
    return f"{round(x, -2 if x >= 1000 else -1):,.0f}" if x >= 100 else f"{x:.0f}"


def build(ctx: dict) -> list[dict]:
    """Findings in the order of the summary: `kind` is "finding" or "odd"; `home` is the section whose box holds the long text."""
    out: list[dict] = []

    def add(id, kind, home, short, long, see=(), bold="", summary=True):
        # `bold` is the distinctive phrase of the one-liner, so a reader scanning the summary can find the finding they want
        text = str(escape(short))
        for phrase in ([bold] if isinstance(bold, str) else bold):
            if phrase and str(escape(phrase)) in text:
                text = text.replace(str(escape(phrase)), f"<b>{escape(phrase)}</b>", 1)
        out.append({"id": id, "kind": kind, "home": home, "summary": summary, "short": Markup(text), "long": Markup(long), "see": [LABEL[s] + "|" + s for s in see],
                    "label": LABEL[home]})

    jokes, judges, writers, awards, langs = (ctx.get(k) for k in ("jokes", "judges", "writers", "awards", "languages"))
    events = ctx.get("events", [])
    name = {e: jokes[e]["language"] for e in events} if jokes else {}

    # --- findings -------------------------------------------------------------------------------------------------
    if judges and jokes and len(events) == 3:
        rel = {e: judges["events"][e]["reliability"] for e in events}
        add("reliability", "finding", "jokes",
            f"The friends’ ranking is solid: two halves of the friends reproduce it at {_f(rel[events[0]])} in English, "
            f"{_f(rel[events[1]])} in Hungarian and {_f(rel[events[2]])} in German.",
            "<b>The friends’ ranking is the yardstick for everything else, so it matters that it holds up.</b> We split the friends "
            "into two random halves, ranked the jokes from each half and compared them; corrected for using only half the friends, "
            f"the agreement is {_f(rel[events[0]])} in English, {_f(rel[events[1]])} in Hungarian and {_f(rel[events[2]])} in German. "
            f"Hungarian is the least settled, and it also had the most jokes to put in order ({jokes[events[1]]['jokes']}).",
            see=("judges", "languages"), bold="The friends’ ranking is solid")

    if writers and writers.get("standouts", {}).get("xmas-hu") and writers["standouts"]["xmas-hu"]["chance_any_model"] < 0.01:
        s = writers["standouts"]["xmas-hu"]
        size, think = writers.get("size", {}), writers.get("thinking", {})
        extra = ""
        if size.get("rho") is not None and think:
            extra = (f" Nothing about the model explains it: across {size['models']} models, size and standing are unrelated (rank "
                     f"correlation {size['rho']:+.2f}), and the models that think before answering do no better "
                     f"({think['thinks_mean_z']:+.2f} against {think['plain_mean_z']:+.2f}).")
        add("stands-apart", "finding", "writers",
            f"In Hungarian one model, {s['model']}, stands apart: {WORDS[s['top5']]} of the five best jokes are its.",
            f"<b>{s['model']}’s {s['jokes']} Hungarian jokes hold places {', '.join(map(str, s['ranks'][:-1]))} and {s['ranks'][-1]} "
            f"of {s['of']}.</b> The best of {s['models']} models would look this good by luck less than {max(0.1, 100 * s['chance_any_model']):.1f}% "
            f"of the time, and its average is {_f(s['margin'], 1)} standard deviations above the runner-up. The jokes are long, "
            f"but length does not explain it: the five longest jokes of the other models rank {s['longest_others_ranks'][0]}th or lower.{extra} "
            "In German the same model is also on top, but with three jokes that is not more than luck; in English no model stands apart.",
            see=("languages",), bold=f"{s['model']}, stands apart")

    if ctx.get("gpu"):
        g = ctx["gpu"]
        add("gpu", "odd", "writers",
            f"The cheapest laughs come from the smallest models: {g['best']} earns about {_round_hundreds(g['best_per_hour'])} laughs "
            f"an hour of GPU time, the funniest model, {g['funniest']}, {_round_hundreds(g['funniest_per_hour'])}.",
            f"<b>A laugh costs different amounts of GPU time.</b> Counting the time each model needs for a reply and the share of "
            f"viewings that ended in a laugh, {g['best']} earns about {_round_hundreds(g['best_per_hour'])} laughs an hour. "
            f"{g['funniest']} makes the friends laugh most often ({100 * g['funniest_rate']:.0f}% of viewings, against "
            f"{100 * g['overall_rate']:.0f}% overall) but takes {g['funniest_seconds']:.0f} seconds a reply, which leaves it at "
            f"{_round_hundreds(g['funniest_per_hour'])} an hour.",
            see=(), bold="cheapest laughs")

    if judges and ctx.get("hva_sum"):
        h = ctx["hva_sum"]
        best = {e: max(judges["events"][e]["judges"], key=lambda j: j["rho"] or -1) for e in events}
        beat = [x for x in h if x["beat_all"]]
        add("judges-reach", "finding", "judges",
            "The best AI judges come close to the friends; in "
            + " and ".join(x["language"] for x in beat) + " they predict a friend as well as all the other friends together.",
            "<b>Against the friends’ ranking, the best judges are close to the ceiling.</b> " + " ".join(
                f"In {name[e]} the best, {best[e]['judge']}, agrees with the friends at {_f(best[e]['rho'])}, where "
                f"{_f(judges['events'][e]['ceiling'])} is the most any judge could reach given how noisy the friends’ ranking is."
                for e in events) + " Put differently, on the friends’ own batches of five jokes, "
            + "; ".join(f"in {x['language']} the best judge is worth {('at least all ' + str(x['others']) + ' other friends together') if x['beat_all'] else 'about ' + x['best_worth'] + ' friends'}"
                        for x in h) + ".",
            see=("humans", "languages"), bold="The best AI judges come close to the friends")

    if langs:
        wp, jp = langs["writers"]["pairs"], langs["judges"]["pairs"]
        if all(p["rho"] is not None for p in wp + jp):
            lo, hi = min(p["rho"] for p in wp), max(p["rho"] for p in wp)
            jl, jh = min(p["rho"] for p in jp), max(p["rho"] for p in jp)
            above = langs["writers"]["above_average_everywhere"]
            add("travel", "finding", "languages",
                f"A model that is funny in one language is not funny in the others (rank correlation {lo:+.2f} to {hi:+.2f}); "
                f"a judge that is good in one language is good in all ({jl:.2f} to {jh:.2f}).",
                f"<b>Humour does not travel between languages for the joke tellers, but taste does for the judges.</b> Over the "
                f"{langs['writers']['in_all']} models that wrote in all three languages, the average standing of their jokes in one "
                f"language says nothing about another (rank correlation {lo:+.2f} to {hi:+.2f}); "
                + (f"only {above[0]} is above average in all three. " if len(above) == 1 else "")
                + f"For the {langs['judges']['in_all']} judges that judged all three, agreement with the friends carries over ({jl:.2f} to {jh:.2f}).",
                see=("writers", "judges"), bold="funny in one language is not funny in the others")

    # --- odd findings ---------------------------------------------------------------------------------------------
    if jokes and "xmas-hu" in jokes:
        top = jokes["xmas-hu"]["ranking"][0]
        if any("\u0c80" <= ch <= "\u0cff" for ch in top["text"]):
            unanimous = top["mean_position"] == 0 and top["appearances"] > 1
            add("kannada", "odd", "jokes",
                "The winning Hungarian joke has a word that breaks off into Kannada" + (
                    f", and all {top['appearances']} friends who saw it ranked it first." if unanimous else "."),
                f"<b>The best Hungarian joke has a Kannada suffix in the middle of a word.</b> Written by {', '.join(top['writers'])}, it "
                "reaches for <i>tisztelettudóan</i> (“respectfully”), gets as far as <i>tiszteletud-</i>, and finishes with ರವಾಗಿ, "
                "the Kannada adverb ending, in the slot where Hungarian wanted <i>-óan</i>. "
                + (f"All {top['appearances']} friends who saw it ranked it first. " if unanimous else "")
                + "It stayed in the pool unedited, on purpose.",
                see=("languages",), bold=["Hungarian joke", "breaks off into Kannada"])

    tm = (ctx.get("hva") or {}).get("top_match")
    if tm and tm.get("twins"):
        w = tm["twins"][0]
        others = [f"{x['judge']} with {x['alias']} ({x['language']}, {x['batches']} batches)" for x in tm["twins"][1:]]
        add("twin", "odd", "humans",
            f"{w['judge']} and the friend {w['alias']} picked the same top two jokes, in the same order, in all {w['batches']} {w['language']} batches they shared.",
            f"<b>One machine and one friend agreed on the top of every batch.</b> In each of the {w['batches']} {w['language']} batches {w['alias']} ranked, "
            f"{w['judge']} put the same two jokes first and second, in the same order; in {w['exact']} of them it also ordered all five exactly as {w['alias']} did. "
            f"Across all judges and friends, matching the top two in order happens in {100 * tm['top2']:.0f}% of batches (chance is {100 * tm['top2_chance']:.0f}%), "
            f"so among {tm['triplets']:,} judge-and-friend pairs, a few going all the way is about what to expect"
            + (f". The others are {' and '.join(others)}" if others else "")
            + ". No judge ever matched a friend across a whole language, and none could: the friends do not agree with themselves that well.",
            see=("judges",), bold="picked the same top two jokes", summary=False)

    if writers:
        gp = {m: v["gpu"] for m, v in writers["models"].items() if v.get("gpu")}
        silent = [m for m, g in gp.items() if g["laughed"] == 0 and g["shown"] >= 50]
        if len(silent) == 1:
            m, g = silent[0], gp[silent[0]]
            rest = {k: v for k, v in gp.items() if k != m}
            nxt = min(rest, key=lambda k: (rest[k]["laughed"] / rest[k]["shown"]))
            tot_l, tot_s = sum(v["laughed"] for v in gp.values()), sum(v["shown"] for v in gp.values())
            odds = len(gp) * (1 - tot_l / tot_s) ** g["shown"]
            one_in = f"{int(float(f'{1 / odds:.2g}')):,}" if odds > 0 else "millions"
            places = []
            for e in events:
                rows = writers["leaderboard"].get(e, [])
                hit = [i for i, r in enumerate(rows) if r["model"] == m]
                if hit:
                    k = hit[0] + 1
                    places.append(f"{'last' if k == len(rows) else ORD(k)} of {len(rows)} in {name.get(e, e)}")
            secs = g["seconds_later"]
            fs = ctx.get("friend_seconds")
            add("silence", "odd", "writers",
                f"{m} thought for {secs:.0f} seconds before every joke and was never laughed at: no laugh in {g['shown']} viewings, "
                f"where the next-worst model got {rest[nxt]['laughed']} in {rest[nxt]['shown']}.",
                f"<b>Not one friend ever ticked “made me laugh” on a joke by {m}.</b> Its jokes were shown {g['shown']} times; "
                f"the next-worst model, {nxt}, got {rest[nxt]['laughed']} laughs in {rest[nxt]['shown']} viewings, and across all "
                f"models the friends laughed in {100 * tot_l / tot_s:.0f}% of viewings. If every viewing were an independent "
                f"{100 * tot_l / tot_s:.0f}% chance, a model with {g['shown']} viewings and no laugh would turn up about once in "
                f"{one_in:s} studies of this size (counting {len(gp)} models, not one named in advance). It was not a one-language slip, as it came "
                f"{', '.join(places)}, among the models that wrote in them. "
                f"Meanwhile it thinks for about {secs:.0f} seconds before every reply"
                + (f", which is longer than a friend spent on a joke (a median of {fs:.0f} seconds)." if fs and secs > fs else "."),
                see=(), bold="never laughed at")

    t = (jokes or {}).get("tiring")
    if t and len(t["stayers"]) >= 3 and t["stayers"][-1]["hi"] < t["stayers"][0]["lo"]:
        a, c = t["stayers"][0], t["stayers"][-1]
        ratio = c["rate"] / a["rate"] if a["rate"] else 0
        how = "half as often" if 0.4 <= ratio <= 0.6 else f"{100 * (1 - ratio):.0f}% less often"
        less = 1 - c["seconds"] / a["seconds"]
        took = "a third less" if 0.28 <= less <= 0.38 else f"{100 * less:.0f}% less"
        add("tiring", "odd", "jokes",
            f"By their third batch the friends laughed {how} and took {took} time over it, while ranking just as carefully.",
            f"<b>Friends who stayed for {t['min_batches']} batches laughed {how} in their third batch than in their first.</b> The same {t['stayer_entries']} "
            f"friend-language entries laughed at {100 * a['rate']:.0f}% of the jokes in their first batch and {100 * c['rate']:.0f}% in their third "
            f"(90% ranges {100 * a['lo']:.0f}–{100 * a['hi']:.0f}% and {100 * c['lo']:.0f}–{100 * c['hi']:.0f}%), and the median batch took "
            f"{a['seconds']:.0f} seconds, then {c['seconds']:.0f}; {t['faster']} of {t['stayer_entries']} were faster the third time. Their "
            "rankings agreed with the golden ranking as well as before. So the laugh tick is a resource that runs out, and a batch is a good joke "
            "told to a tired audience.",
            bold=f"laughed {how}")

    rep = (writers or {}).get("repeats", {}).get("xmas-en")
    if rep and rep["told_by_many"]:
        m = rep["most_told"][0]
        add("repeats", "odd", "writers",
            f"The {rep['told']} English jokes are really {rep['distinct']}: {rep['told_by_many']} jokes told by four or more models "
            f"make up {100 * rep['share_of_many']:.0f}% of them.",
            f"<b>In English the models all tell the same jokes.</b> The {rep['told']} usable English replies came down to "
            f"{rep['distinct']} different jokes. The most told was told by {m['models']} models: “{' '.join(m['text'].split())[:80]}”. "
            "In Hungarian and German no joke was told by two models (with fewer famous jokes to fall back on?).",
            see=("judges", "languages"), bold=f"{rep['told']} English jokes are really {rep['distinct']}")

    if writers and langs and langs.get("specialists"):
        sp = langs["specialists"]
        rows = writers["leaderboard"]["xmas-en"]
        rho = analyze.spearman([r["stock"] / r["jokes"] for r in rows], [r["mean_z"] for r in rows]) if len(rows) > 3 else None
        if all(m in sp for m in ("eurollm-22b", "aya-expanse-32b", "qwen-hun-27b")):
            eu, ay = sp["eurollm-22b"], sp["aya-expanse-32b"]
            add("training", "odd", "languages",
                "Training a model for Hungarian or German did not make its jokes better in it: the multilingual specialists lead "
                "English, by reciting the famous jokes, and fade elsewhere.",
                f"<b>Language coverage did not help.</b> EuroLLM-22B, built for the EU’s languages, is number {eu['xmas-en']['rank']} of "
                f"{eu['xmas-en']['of']} in English but number {eu['xmas-hu']['rank']} of {eu['xmas-hu']['of']} in Hungarian and "
                f"{eu['xmas-de']['rank']} of {eu['xmas-de']['of']} in German; Aya Expanse (23 languages) leads English and is number "
                f"{ay['xmas-hu']['rank']} of {ay['xmas-hu']['of']} in Hungarian; the Hungarian specialist qwen-hun-27b is no better than "
                f"the general model next to it. Their English strength is mostly stock jokes: in English a model’s standing follows its "
                + (f"share of stock jokes (rank correlation {rho:+.2f}). " if rho is not None else "share of stock jokes. ")
                + "In Hungarian and German there seem to be fewer to recite.",
                see=("writers", "judges"), bold="did not make its jokes better")

    if judges:
        a, b = "qwen3.6-27b", "qwen3.8-27B"
        by = {e: {j["judge"]: j["rho"] for j in judges["events"][e]["judges"]} for e in events}
        if all(a in by[e] and b in by[e] and by[e][a] is not None and by[e][b] is not None for e in events):
            worse = [e for e in events if by[e][a] > by[e][b]]
            if len(worse) >= 2:
                add("qwen", "odd", "judges", f"The newer {b} is a worse judge than {a}.",
                    f"<b>Newer is not better.</b> {a} agrees with the friends at " + ", ".join(
                        f"{_f(by[e][a])} in {name[e]}" for e in events) + f"; {b} at " + ", ".join(
                        f"{_f(by[e][b])}" for e in events) + ". We do not know why; the number of tokens a judge writes does not predict it.", bold=["newer", "worse judge"])
        sim = ctx.get("sim")
        if sim and sim["among"] > sim["with_friends"]:
            add("machines-agree", "odd", "judges",
                f"The best AI judges agree with each other ({_f(sim['among'])}) more than with the friends ({_f(sim['with_friends'])}).",
                f"<b>The machines agree with each other more than with us.</b> The {sim['n']} judges closest to the friends agree with "
                f"each other at {_f(sim['among'])} on average, and with the friends at {_f(sim['with_friends'])}. Some pairs from rival "
                "labs are nearly the same judge. Whatever they share is not what the friends share.", bold="AI judges agree with each other")

    if awards and awards.get("laugh_pairs"):
        n, inv = awards["laugh_pairs"], awards["inverted_pairs"]
        add("laugh-tick", "odd", "awards",
            f"A “made me laugh” tick is almost the same as ranking first: of {n} pairs of jokes in a batch, the one that made a friend "
            f"laugh was ranked higher in {n - inv}.",
            f"<b>The laugh tick adds almost nothing to the ranking.</b> Take every pair of jokes in a batch where one made the friend "
            f"laugh and the other did not: in {n - inv} of {n} the laugh joke was ranked higher. "
            + ("The only friend who ever did the opposite is the winner of Head over Heart, below. " if awards.get("head_over_heart") else "")
            + "Hardly anybody ranks a joke last that made them laugh, and almost all laughs go to the jokes ranked first or second.", bold="almost the same as ranking first", summary=False)

    if ctx.get("original"):
        words = len(ctx["original"]["thinking"].split())
        add("original", "odd", "appendix-original",
            f"It all began with one terrible Hungarian joke by gpt-oss-20b, produced after {words} words of thinking.",
            f"<b>The study began with a bad joke.</b> Asked in Hungarian to tell a joke, gpt-oss-20b thought for {words} words, "
            "wrote a string of failed Hungarian puns, gave up several times (“Time’s up”), and finally told one about a firefighter and a coffee. "
            "That is the joke that made us want to run the experiment.", bold="one terrible Hungarian joke", summary=False)
    out.sort(key=lambda f: f["id"] == "gpu")  # the GPU cost of a laugh is a fun fact, not a headline: last of the lot
    return out
