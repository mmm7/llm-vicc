"""Build the report: results/*.json -> figures -> HTML -> PDF. Reads only the results files."""

from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from jokes import results
from jokes.report import figures

HERE = Path(__file__).parent
DEFAULT_OUT = Path(__file__).resolve().parents[3] / "build" / "report"


# The article's skeleton, in reading order. `real` sections have a template of their own; the others print
# a Lorem ipsum placeholder, and `build(final=True)` refuses to build while any is left.
SECTIONS = [
    {"id": "abstract", "title": "Abstract", "real": False},
    {"id": "jokes", "title": "1. The jokes themselves", "real": True},
    {"id": "writers", "title": "2. The models as joke tellers", "real": False},
    {"id": "judges", "title": "3. The models as judges", "real": False},
    {"id": "awards", "title": "4. Human awards", "real": False},
    {"id": "humans-vs-ai", "title": "5. Humans against AIs", "real": False},
    {"id": "languages", "title": "6. Languages", "real": False},
    {"id": "methods", "title": "7. Methods, limitations and thanks", "real": False},
    {"id": "appendix", "title": "Appendix A. Every joke, ranked", "real": True},
]


def placeholders() -> list[str]:
    return [s["id"] for s in SECTIONS if not s["real"]]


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


def context(results_dir: Path | None = None, code_url: str = "") -> dict:
    jokes = results.read("jokes", results_dir)
    events = [e for e in results.EVENTS if e in jokes]
    rhos = [jokes[e]["laugh_vs_rank"] for e in events]
    return {
        "built": date.today().isoformat(),
        "code_url": code_url or "https://github.com/mmm7/llm-vicc",
        "jokes": jokes,
        "events": events,
        "colours": figures.COLOURS,
        "sections": [{**s, "placeholder": not s["real"]} for s in SECTIONS],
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


def build(out: Path | None = None, results_dir: Path | None = None, pdf: bool = True, code_url: str = "", final: bool = False) -> Path:
    if final and placeholders():
        raise ValueError("Not final: placeholder sections left: " + ", ".join(placeholders()))
    out = Path(out or DEFAULT_OUT)
    ctx = context(results_dir, code_url)
    if out.exists():
        shutil.rmtree(out)
    (out / "figures").mkdir(parents=True)
    figures.laughs_vs_rank(ctx["jokes"], out / "figures" / "laughs_vs_rank.svg")
    shutil.copy(HERE / "report.css", out / "report.css")
    (out / ".nojekyll").touch()
    env = Environment(loader=FileSystemLoader(HERE), autoescape=select_autoescape(["j2", "html"]))
    env.filters |= {"oneline": _oneline, "trunc": _trunc, "byline": _byline}
    html = env.get_template("report.html.j2").render(**ctx)
    (out / "index.html").write_text(html, encoding="utf-8")
    if pdf:
        from weasyprint import HTML

        HTML(filename=str(out / "index.html")).write_pdf(str(out / "report.pdf"))
    return out
