"""Figures for the report: matplotlib SVG, one function per figure, fed only by the results files."""

from __future__ import annotations

import math
from pathlib import Path

import matplotlib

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
