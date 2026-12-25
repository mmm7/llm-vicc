"""Figures for the report: matplotlib SVG, one function per figure, fed only by the results files."""

from __future__ import annotations

import math
from pathlib import Path

import matplotlib
import matplotlib.ticker

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "svg.fonttype": "none",
    "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#999999",
    "axes.labelcolor": "#444444", "xtick.color": "#666666", "ytick.color": "#666666",
    "axes.grid": True, "grid.color": "#e6e6e6", "grid.linewidth": 0.8, "axes.axisbelow": True,
})
INK = "#191919"
# One colour per language, fixed order (validated blue / orange / aqua slots).
COLOURS = {"xmas-en": "#257de0", "xmas-hu": "#f47230", "xmas-de": "#00b894"}


def laughs_vs_rank(jokes: dict, path: Path) -> Path:
    """Every joke: how strongly the friends preferred it against how often it made them laugh."""
    events = [e for e in COLOURS if e in jokes]
    fig, axes = plt.subplots(1, len(events), figsize=(9.2, 3.3), sharey=True, squeeze=False)
    axes = axes[0]
    for ax, ev in zip(axes, events):
        rows = [r for r in jokes[ev]["ranking"] if r["laugh_rate"] is not None]
        x = [math.log(r["strength"]) for r in rows]
        y = [100 * r["laugh_rate"] for r in rows]
        ax.scatter(x, y, s=34, color=COLOURS[ev], edgecolor="white", linewidth=1.2, zorder=3)
        ax.set_title(f'{jokes[ev]["language"]} ({jokes[ev]["jokes"]} jokes)', loc="left", fontsize=10.5, color=INK)
        ax.set_xlabel("Friends' preference  →")
        ax.set_xticks([])
        best = rows[0]
        ax.annotate("the winner", (math.log(best["strength"]), 100 * best["laugh_rate"]), xytext=(-8, -22),
                    textcoords="offset points", ha="right", fontsize=8.5, color="#444444",
                    arrowprops={"arrowstyle": "-", "color": "#999999", "lw": 0.8})
    axes[0].set_ylabel("Laughed (% of friends who saw it)")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return path


def tiring(jokes: dict, path: Path) -> Path:
    """Laughs, time and agreement with the golden ranking by the number of the batch a friend is on."""
    t = jokes["tiring"]
    panels = [("rate", "Laughed (% of jokes)", 100), ("seconds", "Median seconds per batch", 1), ("agreement", "Agreement with the golden ranking", 1)]
    fig, axes = plt.subplots(1, 3, figsize=(9.2, 3.0))
    for ax, (key, label, scale) in zip(axes, panels):
        for series, colour, width, size in (("all", "#b5b5b5", 1.2, 4), ("stayers", INK, 2.0, 6)):
            pts = [p for p in t[series] if p[key] is not None]
            x = [p["batch"] for p in pts]
            y = [scale * p[key] for p in pts]
            ax.plot(x, y, "-o", color=colour, lw=width, ms=size, zorder=3 if series == "stayers" else 2)
            if key == "rate" and series == "stayers":
                ax.vlines(x, [100 * p["lo"] for p in pts], [100 * p["hi"] for p in pts], color=colour, lw=1.2, zorder=2)
        ax.set_title(label, loc="left", fontsize=10, color=INK)
        ax.set_xlabel("Batch a friend is on")
        ax.set_xticks(range(1, 6))
        ax.set_ylim(0, 1) if key == "agreement" else ax.set_ylim(bottom=0)
    axes[1].annotate("every friend", (5, t["all"][-1]["seconds"]), xytext=(0, 16), textcoords="offset points", ha="center", fontsize=8.5, color="#8a8a8a")
    axes[1].annotate("friends who did 3 or more", (2, t["stayers"][1]["seconds"]), xytext=(4, -26), textcoords="offset points", ha="left", fontsize=8.5, color=INK)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return path


def judge_dots(judges: dict, path: Path) -> Path:
    """Every judge's agreement with the friends, one dot per language, against what even a perfect judge could reach."""
    events = [e for e in COLOURS if e in judges["events"]]
    names: dict[str, dict] = {}
    for ev in events:
        for j in judges["events"][ev]["judges"]:
            names.setdefault(j["judge"], {})[ev] = j
    mean = lambda d: sum(j["rho"] for j in d.values() if j["rho"] is not None) / max(1, sum(j["rho"] is not None for j in d.values()))
    order = sorted(names, key=lambda n: -mean(names[n]))
    fig, ax = plt.subplots(figsize=(8.6, 0.27 * len(order) + 1.6))
    ys = list(range(len(order)))[::-1]
    for ev in events:
        ceiling = judges["events"][ev]["ceiling"]
        ax.axvline(ceiling, color=COLOURS[ev], lw=1.1, ls=(0, (4, 3)), alpha=.8, zorder=1)
    ax.axvline(0, color="#999999", lw=1, zorder=1)
    # name each ceiling above the plot, right-aligned on its own line and staggered so the labels never touch
    for level, ev in enumerate(sorted(events, key=lambda e: judges["events"][e]["ceiling"])):
        c = judges["events"][ev]["ceiling"]
        ax.annotate(f'{judges["events"][ev]["language"]} ceiling {c:.2f}', xy=(c, 1), xycoords=("data", "axes fraction"),
                    xytext=(-2, 3 + 10 * level), textcoords="offset points", ha="right", va="bottom", fontsize=8, color=COLOURS[ev])
    for y, n in zip(ys, order):
        for k, ev in enumerate(events):
            j = names[n].get(ev)
            if not j or j["rho"] is None:
                continue
            yy = y + (1 - k) * 0.17
            ax.plot([j["lo"], j["hi"]], [yy, yy], color=COLOURS[ev], lw=1.3, alpha=.55, solid_capstyle="round", zorder=2)
            ax.scatter([j["rho"]], [yy], s=26, color=COLOURS[ev], edgecolor="white", linewidth=.9, zorder=3)
    labels = []
    for n in order:
        flagged = any(j["bias_share"] is not None and j["bias_share"] > judges["bias_flag"] for j in names[n].values())
        labels.append(n + (" †" if flagged else ""))
    ax.set_yticks(ys, labels, fontsize=8.6)
    ax.tick_params(axis="y", length=0)
    ax.grid(axis="y", visible=False)
    ax.set_xlim(-0.35, 1.0)
    ax.set_ylim(-0.7, len(order) - 0.3)
    ax.set_xlabel("Agreement with the friends' ranking (Spearman ρ); dashed lines: the most a judge could reach")
    handles = [plt.Line2D([], [], marker="o", ls="", color=COLOURS[e], label=judges["events"][e]["language"]) for e in events]
    ax.legend(handles=handles, loc="lower right", frameon=False, fontsize=9)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return path


SIMILARITY_FLOOR = 0.6  # the colour scale starts here: every pair shown agrees at least this much


def closest_to_friends(judges: dict, top: int = 12) -> list[str]:
    """The friends, then the judges whose rankings are closest to theirs."""
    sim = judges["similarity"]
    names, matrix = sim["names"], sim["matrix"]
    idx = {n: i for i, n in enumerate(names)}
    score = {n: matrix[idx[n]][idx["friends"]] for n in names if n != "friends" and matrix[idx[n]][idx["friends"]] is not None}
    return ["friends"] + sorted(score, key=lambda n: -score[n])[:top]


def similarity_floor(judges: dict, top: int = 12) -> float:
    """Where the colour scale starts: 0.6, or lower (in steps of 0.1) if some pair shown agrees less than that."""
    sim = judges["similarity"]
    idx = {n: i for i, n in enumerate(sim["names"])}
    chosen = closest_to_friends(judges, top)
    low = min(sim["matrix"][idx[a]][idx[b]] for a in chosen for b in chosen if sim["matrix"][idx[a]][idx[b]] is not None)
    return min(SIMILARITY_FLOOR, math.floor(low * 10) / 10)


def judge_similarity(judges: dict, path: Path, top: int = 12) -> Path:
    """Which judges rank the jokes alike: the friends and the twelve judges closest to them."""
    sim = judges["similarity"]
    names, matrix = sim["names"], sim["matrix"]
    idx = {n: i for i, n in enumerate(names)}
    chosen = closest_to_friends(judges, top)
    m = [[matrix[idx[a]][idx[b]] for b in chosen] for a in chosen]
    fig, ax = plt.subplots(figsize=(7.6, 6.6))
    shown = [[(v if v is not None else float("nan")) for v in row] for row in m]
    floor = similarity_floor(judges, top)
    im = ax.imshow(shown, cmap="Blues", vmin=floor, vmax=1)
    ax.set_xticks(range(len(chosen)), chosen, rotation=60, ha="right", fontsize=8.5)
    ax.set_yticks(range(len(chosen)), chosen, fontsize=8.5)
    ax.grid(False)
    for i, row in enumerate(m):
        for j, v in enumerate(row):
            if v is not None:
                ax.text(j, i, f"{v:.2f}".lstrip("0") if v < 1 else "1", ha="center", va="center", fontsize=7.2,
                        color="white" if v > 0.82 else INK)
    for s in ax.spines.values():
        s.set_visible(False)
    fig.colorbar(im, ax=ax, shrink=.7, label="Agreement (Spearman ρ)")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return path


def _short(text: str, n: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def stock_slope(stock: dict, event: str, language: str, path: Path, label_top: int = 5) -> Path:
    """Each joke's rank among the friends against its rank among the good judges; jokes many models told are highlighted."""
    data = stock["events"][event]
    rows = data["jokes"]
    n = len(rows)
    colour = COLOURS.get(event, "#257de0")
    fig, ax = plt.subplots(figsize=(8.4, 0.155 * n + 1.1))
    for r in rows:
        hot = r["writers"] >= 4
        ax.plot([0, 1], [r["friends_rank"], r["ensemble_rank"]], color=colour if hot else "#c9c9c9",
                lw=2.2 if hot else 0.9, alpha=1 if hot else 0.9, zorder=3 if hot else 2, solid_capstyle="round")
        ax.scatter([0, 1], [r["friends_rank"], r["ensemble_rank"]], s=22 if hot else 9, color=colour if hot else "#b0b0b0",
                   edgecolor="white", linewidth=.7, zorder=4 if hot else 3)
        if hot:
            ax.text(-0.04, r["friends_rank"], f'{_short(r["text"], 34)}  ×{r["writers"]}   #{r["friends_rank"]}', ha="right", va="center", fontsize=8, color=INK)
            ax.text(1.04, r["ensemble_rank"], f'#{r["ensemble_rank"]}', ha="left", va="center", fontsize=8, color=colour)
        elif r["ensemble_rank"] <= label_top:
            ax.text(1.04, r["ensemble_rank"], f'#{r["ensemble_rank"]}  {_short(r["text"], 34)}', ha="left", va="center", fontsize=8, color="#555555")
    ax.set_xlim(-1.45, 2.35)
    ax.set_ylim(n + 0.8, 0.2)
    ax.set_xticks([0, 1], ["Friends' rank", "Good judges' rank"], fontsize=9.5)
    ax.xaxis.tick_top()
    ax.set_yticks([])
    ax.tick_params(axis="x", length=0)
    ax.grid(False)
    for s in ax.spines.values():
        s.set_visible(False)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return path


def writers_strip(writers: dict, path: Path) -> Path:
    """Every joke of every model as a dot (its place among the language's jokes); the bar is the model's average."""
    events = [e for e in COLOURS if e in writers["leaderboard"]]
    rows = max(len(writers["leaderboard"][e]) for e in events)
    fig, axes = plt.subplots(1, len(events), figsize=(10.4, 0.27 * rows + 1.5), squeeze=False)
    for ax, ev in zip(axes[0], events):
        board = writers["leaderboard"][ev]
        ys = list(range(len(board)))[::-1]
        ax.axvline(0, color="#999999", lw=1, zorder=1)
        for y, r in zip(ys, board):
            zs = r["z"]
            offs = [(k - (len(zs) - 1) / 2) * 0.11 for k in range(len(zs))]
            ax.scatter(zs, [y + o for o in offs], s=26, color=COLOURS[ev], alpha=.7, edgecolor="white", linewidth=.5, zorder=2)
            ax.plot([r["mean_z"]] * 2, [y - 0.38, y + 0.38], color=INK, lw=2.2, solid_capstyle="butt", zorder=3)
        ax.set_yticks(ys, [f'{r["model"]} ({r["jokes"]})' for r in board], fontsize=8.8)
        ax.tick_params(axis="y", length=0)
        ax.grid(axis="y", visible=False)
        ax.set_ylim(-0.7, len(board) - 0.3)
        ax.set_title(writers_title(ev, writers), loc="left", fontsize=10, color=INK)
        ax.set_xlabel("← worse    better →", fontsize=8.5)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return path


def writers_title(ev: str, writers: dict) -> str:
    return {"xmas-en": "English", "xmas-hu": "Hungarian", "xmas-de": "German"}.get(ev, ev)


def size_vs_funny(writers: dict, path: Path) -> Path:
    """Model size against the average standing of its jokes; filled dots are models that think before answering."""
    fig, ax = plt.subplots(figsize=(7.4, 4.6))
    pts = [(m, v) for m, v in writers["models"].items() if v["size_b"] and v["mean_z"] is not None]
    for m, v in pts:
        ax.scatter([v["size_b"]], [v["mean_z"]], s=48, facecolor=INK if v["thinks"] else "white", edgecolor=INK, linewidth=1.3, zorder=3)
    ax.axhline(0, color="#999999", lw=1, zorder=1)
    ax.set_xscale("log")
    ax.set_xticks([3, 5, 10, 20, 35], ["3", "5", "10", "20", "35"])
    ax.xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    taken = [ax.transData.transform((v["size_b"], v["mean_z"])) for _, v in pts]  # the dots themselves are in the way too
    boxes = [(x - 6, y - 6, x + 6, y + 6) for x, y in taken]
    overlaps = lambda a, b: not (a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1])
    for m, v in sorted(pts, key=lambda p: (-p[1]["mean_z"], p[1]["size_b"])):
        for dx, dy, ha in [(7, 3, "left"), (7, -11, "left"), (-7, 3, "right"), (-7, -11, "right"), (7, 15, "left"), (-7, 15, "right"),
                           (7, -25, "left"), (-7, -25, "right"), (7, 27, "left"), (-7, 27, "right")]:
            t = ax.annotate(m, (v["size_b"], v["mean_z"]), xytext=(dx, dy), textcoords="offset points", ha=ha, fontsize=7.6, color="#444444")
            bb = t.get_window_extent(renderer)
            box = (bb.x0, bb.y0, bb.x1, bb.y1)
            if not any(overlaps(box, o) for o in boxes):
                boxes.append(box)
                break
            t.remove()
        else:  # nowhere free: take the first position anyway
            t = ax.annotate(m, (v["size_b"], v["mean_z"]), xytext=(7, 3), textcoords="offset points", fontsize=7.6, color="#444444")
            bb = t.get_window_extent(renderer)
            boxes.append((bb.x0, bb.y0, bb.x1, bb.y1))
    ax.set_xlabel("Parameters, billions (from the model's name, log scale)")
    ax.set_ylabel("Average standing of its jokes (z-score)")
    ax.legend(handles=[plt.Line2D([], [], marker="o", ls="", markerfacecolor=INK, markeredgecolor=INK, label="thinks before answering"),
                       plt.Line2D([], [], marker="o", ls="", markerfacecolor="white", markeredgecolor=INK, label="answers straight away")],
              loc="upper center", bbox_to_anchor=(0.5, -0.17), ncol=2, frameon=False, fontsize=9)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return path


def gpu_laughs(writers: dict, path: Path) -> Path:
    """Laughs per hour of GPU time, per model, if each joke were told once to one person; the line is a 90% range."""
    rows = [(m, v["gpu"]) for m, v in writers["models"].items() if v.get("gpu")]
    rows.sort(key=lambda r: r[1]["laughs_per_hour"])
    fig, ax = plt.subplots(figsize=(8.2, 0.3 * len(rows) + 1.5))
    floor = min([g["per_hour_lo"] for _, g in rows if g["per_hour_lo"] > 0] + [g["per_hour_hi"] for _, g in rows if g["laughs_per_hour"] == 0]) / 1.6
    for y, (m, g) in enumerate(rows):
        thinks = writers["models"][m]["thinks"]
        if g["laughs_per_hour"] > 0:
            ax.plot([max(g["per_hour_lo"], floor), g["per_hour_hi"]], [y, y], color="#999999", lw=1.6, solid_capstyle="round", zorder=2)
            ax.scatter([g["laughs_per_hour"]], [y], s=46, facecolor=INK if thinks else "white", edgecolor=INK, linewidth=1.3, zorder=3)
            ax.text(g["per_hour_hi"] * 1.12, y, f'{g["laughs_per_hour"]:.0f}', va="center", fontsize=8, color="#555555")
        else:  # no laugh at all: say so where the dot would be
            ax.plot([floor, g["per_hour_hi"]], [y, y], color="#999999", lw=1.6, solid_capstyle="round", zorder=2)
            ax.text(g["per_hour_hi"] * 1.12, y, f'0 laughs in {g["shown"]} viewings', va="center", fontsize=8, color="#555555")
    ax.set_xscale("log")
    ax.set_yticks(range(len(rows)), [m for m, _ in rows], fontsize=8.8)
    ax.tick_params(axis="y", length=0)
    ax.grid(axis="y", visible=False)
    ax.set_xlim(floor, max(g["per_hour_hi"] for _, g in rows) * 4)
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}"))
    ax.xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    ax.set_xlabel("Laughs per hour of GPU time (log scale)")
    ax.legend(handles=[plt.Line2D([], [], marker="o", ls="", markerfacecolor=INK, markeredgecolor=INK, label="thinks before answering"),
                       plt.Line2D([], [], marker="o", ls="", markerfacecolor="white", markeredgecolor=INK, label="answers straight away")],
              loc="lower right", frameon=False, fontsize=9)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return path


def _spread(ys: list[float], gap: float) -> list[float]:
    """Move label heights apart until none is closer than `gap`, disturbing each as little as it can."""
    order = sorted(range(len(ys)), key=lambda k: ys[k])
    pos = [ys[k] for k in order]
    for _ in range(400):
        moved = False
        for a in range(len(pos) - 1):
            over = gap - (pos[a + 1] - pos[a])
            if over > 1e-9:
                pos[a] -= over / 2
                pos[a + 1] += over / 2
                moved = True
        if not moved:
            break
    out = [0.0] * len(ys)
    for k, p in zip(order, pos):
        out[k] = p
    return out


def _slope(points: list[dict], key: str, path: Path, mark: set[str], axis: str, zero: str, ceilings: dict | None = None) -> Path:
    """A score in each language, one line per item, on one vertical scale: height is the score itself.

    Names stand at both ends, nudged apart and tied to their dot by a thin line. `mark` are dark and bold, the rest grey.
    `ceilings` draws a dashed tick per language, the most any item could score.
    """
    evs = list(COLOURS)
    vals = [p[e] for p in points for e in evs] + [v for v in (ceilings or {}).values()] + [0.0]
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * .04
    n = len(points)
    fig, ax = plt.subplots(figsize=(8.0, 0.30 * n + 3.0 if n > 10 else 5.4))
    ax.axhline(0, color="#999999", lw=.9, zorder=1)
    ax.text(3.47, 0, zero, fontsize=7.6, color="#888888", va="bottom", ha="right")
    for x, ev in enumerate(evs):
        ax.axvline(x, color="#e4e4e4", lw=1, zorder=0)
        if ceilings and ev in ceilings:
            ax.plot([x - .12, x + .12], [ceilings[ev]] * 2, color=COLOURS[ev], lw=2.2, ls=(0, (2, 1.5)), zorder=2)
    for p in points:
        hot = p[key] in mark
        ax.plot(range(3), [p[e] for e in evs], color=INK if hot else "#9aa5b8", lw=2.4 if hot else 1.3, alpha=1 if hot else .85, zorder=3 if hot else 2, solid_capstyle="round")
        ax.scatter(range(3), [p[e] for e in evs], s=36 if hot else 20, color=INK if hot else "#9aa5b8", edgecolor="white", linewidth=.8, zorder=4)
    gap = (hi - lo) * (0.034 if n > 10 else 0.05)
    for x, ev, ha, dx in ((0, evs[0], "right", -.09), (2, evs[2], "left", .09)):
        ys = [p[ev] for p in points]
        for p, y, ty in zip(points, ys, _spread(ys, gap)):
            hot = p[key] in mark
            ax.plot([x + dx * .35, x + dx * .85], [y, ty], color="#c3c3c3", lw=.6, zorder=1)
            ax.text(x + dx, ty, p[key], ha=ha, va="center", fontsize=8.6, color=INK if hot else "#555555", fontweight="bold" if hot else "normal")
    ax.set_ylim(lo - pad, hi + pad * 3)
    ax.set_xlim(-1.4, 3.5)
    ax.set_xticks(range(3), ["English", "Hungarian", "German"], fontsize=10.5)
    for tick, ev in zip(ax.get_xticklabels(), evs):
        tick.set_color(COLOURS[ev]), tick.set_fontweight("bold")
    ax.xaxis.tick_top()
    ax.tick_params(axis="x", length=0, pad=6)
    ax.set_yticks([])
    for sp in ("left", "right", "bottom", "top"):
        ax.spines[sp].set_visible(False)
    ax.grid(False)
    ax.set_xlabel(axis, fontsize=8.8, color="#777777")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return path


def writers_bump(languages: dict, path: Path) -> Path:
    """The models that wrote jokes in all three languages, at the average standing of their jokes in each."""
    pts = [{"model": p["model"], **{e: p[e] for e in COLOURS}} for p in languages["writers"]["points"]]
    return _slope(pts, "model", path, set(languages["writers"]["above_average_everywhere"]),
                  "height: the average standing of the model’s jokes in that language, in standard deviations", "the middle joke")


def judges_bump(languages: dict, path: Path, label: int = 3) -> Path:
    """The judges that judged all three languages, at their agreement with the friends in each."""
    pts = [{"judge": p["judge"], **{e: p[e] for e in COLOURS}} for p in languages["judges"]["points"]]
    ranked = sorted(pts, key=lambda p: -sum(p[e] for e in COLOURS))
    mark = {p["judge"] for p in ranked[:label]} | {p["judge"] for p in ranked[-2:]}
    ceil = {e: v["ceiling"] for e, v in languages["events"].items()}
    return _slope(pts, "judge", path, mark, "height: the judge’s agreement with the friends; dashes: the most a judge could reach", "no agreement", ceil)


def panel_curves(hva: dict, path: Path) -> Path:
    """How well a panel of N friends predicts one more friend, with the number of friends on a log scale."""
    fig, ax = plt.subplots(figsize=(7.4, 4.2))
    for ev, v in hva["events"].items():
        xs = [p["friends"] for p in v["curve"]]
        ax.fill_between(xs, [p["lo"] for p in v["curve"]], [p["hi"] for p in v["curve"]], color=COLOURS[ev], alpha=.14, linewidth=0)
        ax.plot(xs, [p["mean"] for p in v["curve"]], color=COLOURS[ev], lw=2, marker="o", ms=4.5, label=v["language"])
    ax.set_xscale("log")
    ax.set_xticks([1, 2, 3, 5, 8, 13, 21, 31], ["1", "2", "3", "5", "8", "13", "21", "31"])
    ax.xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    ax.set_xlabel("Friends in the panel (log scale)")
    ax.set_ylabel("Agreement with one more friend")
    ax.set_ylim(0, None)
    ax.legend(frameon=False, loc="lower right", fontsize=9)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return path
