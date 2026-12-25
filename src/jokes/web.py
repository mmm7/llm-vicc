"""The rating page (English only so far). See DESIGN.md, "Rating system" and "Ranking page".

GET never changes anything, so mail scanners and link previews assign no jokes; a batch is
created only by a POST. Every POST answers with a redirect, so reloading is harmless.
The catalog is opened read-only.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.datastructures import FormData

from jokes import batching, db, rating
from jokes.config import DATA_DIR, Config, Event
from jokes.texts import TEXTS

TEMPLATES = Jinja2Templates(directory=Path(__file__).with_name("templates"))
STATIC = Path(__file__).with_name("static")


def static_url(name: str) -> str:
    """Changes with the file, so a phone never runs an old script against a new page."""
    return f"/static/{name}?v={int((STATIC / name).stat().st_mtime)}"


TEMPLATES.env.globals["static"] = static_url
HEADERS = {
    "Cache-Control": "no-store",  # the back button must show the current state
    "Referrer-Policy": "no-referrer",  # the URL is the friend's credential
    "X-Robots-Tag": "noindex",
}


def create_app(config: Config, catalog_path: Path | None = None, rating_path: Path | None = None, personal_path: Path | None = None) -> FastAPI:
    personal_path = Path(personal_path or DATA_DIR / "personal.json")
    catalog_path = Path(catalog_path or db.DB_PATH)
    rating_path = Path(rating_path or rating.DB_PATH)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @contextmanager
    def friend(event: str, token: str) -> Iterator[tuple[sqlite3.Connection, str, Event]]:
        """(rating db, alias, event) for a valid personal link, else 404."""
        conn = rating.connect(rating_path)
        try:
            row = conn.execute("SELECT alias FROM friends WHERE token=? AND event=?", (token, event)).fetchone()
            if row is None or event not in config.events:
                raise HTTPException(404, "Unknown link.")
            yield conn, row["alias"], config.events[event]
        finally:
            conn.close()

    @contextmanager
    def catalog() -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(f"{catalog_path.resolve().as_uri()}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def page(request: Request, name: str, status: int = 200, lang: str = "en", **context):
        context |= {"lang": lang, "t": TEXTS[lang]}
        return TEMPLATES.TemplateResponse(request, name, context, status_code=status, headers=HEADERS)

    def batch_page(request, conn, ev: Event, token: str, batch_id: int, **context):
        jokes = conn.execute(
            "SELECT joke_id, shown_text FROM batch_jokes WHERE batch_id=? ORDER BY position", (batch_id,)
        ).fetchall()
        base = f"/e/{ev.name}/{token}"
        alias = conn.execute("SELECT alias FROM batches WHERE id=?", (batch_id,)).fetchone()[0]
        with catalog() as cat:
            number, total = batching.progress(conn, cat, alias, ev.name, ev.max_share_per_friend, config.batch_size)
        progress = TEXTS[ev.language]["progress"].format(n=number, total=total)
        return page(
            request, "batch.html", lang=ev.language, alias=alias, base=base, batch_id=batch_id, jokes=jokes,
            progress=progress, **context,
        )

    def back(event: str, token: str) -> RedirectResponse:
        return RedirectResponse(f"/e/{event}/{token}", status_code=303, headers=HEADERS)

    def personal(alias: str, event: str) -> tuple[bool, dict | None]:
        """(is this friend in the report?, their summary for this language, if any). Read on every visit, so a new file needs no restart.

        Without the file the page still works: it just has no summary, and the friend is assumed to be in the report."""
        try:
            friends_ = json.loads(personal_path.read_text(encoding="utf-8"))["friends"]
        except (OSError, ValueError, KeyError):
            return True, None
        return alias in friends_, friends_.get(alias, {}).get(event)

    @app.get("/")
    def home(request: Request):
        return page(request, "home.html", report_url=config.report_url, code_url=config.code_url)

    @app.get("/report")
    @app.get("/report.pdf")
    def report(request: Request):
        """A stable address for the published report, wherever it is hosted."""
        if not config.report_url:
            raise HTTPException(404, "The report is not published yet.")
        target = config.report_url + ("/report.pdf" if request.url.path.endswith(".pdf") else "/")
        return RedirectResponse(target, status_code=302, headers=HEADERS)

    @app.get("/robots.txt")
    def robots():
        return PlainTextResponse("User-agent: *\nDisallow: /e/\n", headers=HEADERS)

    @app.get("/healthz")
    def healthz():
        """Both databases open and have their tables; for the container's health check."""
        with catalog() as cat:
            cat.execute("SELECT COUNT(*) FROM jokes").fetchone()
        rating.connect(rating_path).execute("SELECT COUNT(*) FROM friends").fetchone()
        return {"ok": True}

    @app.get("/e/{event}/{token}")
    def show(request: Request, event: str, token: str):
        with friend(event, token) as (conn, alias, ev), catalog() as cat:
            base = f"/e/{event}/{token}"
            if rating.is_closed(conn, event):
                in_report, me = personal(alias, event)
                if me and me.get("closest_judge"):
                    me = {**me, "closest_judge": {**me["closest_judge"], "judge": me["closest_judge"]["judge"].removeprefix("or-")}}
                return page(request, "closed.html", lang=ev.language, alias=alias, base=base, in_report=in_report, me=me,
                            min_batches=3, report_url=config.report_url, code_url=config.code_url)
            batch_id = batching.open_batch(conn, alias, event)
            if batch_id is not None:
                return batch_page(request, conn, ev, token, batch_id)
            started = conn.execute(
                "SELECT 1 FROM batches WHERE alias=? AND event=?", (alias, event)
            ).fetchone()
            if not started:
                return page(request, "intro.html", lang=ev.language, alias=alias, base=base)
            _, size = batching.available(conn, cat, alias, event, ev.max_share_per_friend, config.batch_size)
            if size == 0:
                return page(request, "done.html", lang=ev.language, alias=alias, base=base)
            done, total = batching.progress(conn, cat, alias, event, ev.max_share_per_friend, config.batch_size)
            progress = TEXTS[ev.language]["progress_done"].format(n=done, total=total)
            return page(request, "thanks.html", lang=ev.language, alias=alias, base=base, progress=progress)

    @app.get("/e/{event}/{token}/next")
    @app.get("/e/{event}/{token}/submit")
    def revisit(event: str, token: str):
        """A POST address opened again (history, copied link): show the rating page."""
        return back(event, token)

    @app.post("/e/{event}/{token}/next")
    def next_(event: str, token: str):
        with friend(event, token) as (conn, alias, ev), catalog() as cat:
            if not rating.is_closed(conn, event):
                batching.next_batch(conn, cat, alias, event, ev.max_share_per_friend, config.batch_size)
        return back(event, token)

    async def form_data(request: Request) -> FormData:
        return await request.form()

    @app.post("/e/{event}/{token}/submit")
    def submit(request: Request, event: str, token: str, form: FormData = Depends(form_data)):
        with friend(event, token) as (conn, alias, ev):
            try:
                batch_id = int(form["batch_id"])
                ranks = {int(k[5:]): int(v) for k, v in form.items() if k.startswith("rank_") and v}
                laughed = {int(v) for v in form.getlist("laugh")}
            except (KeyError, ValueError):
                raise HTTPException(400, "Malformed submission.")
            if rating.is_closed(conn, event):
                return back(event, token)  # shows the closing page; nothing is accepted any more
            batch = conn.execute(
                "SELECT submitted_at FROM batches WHERE id=? AND alias=? AND event=?", (batch_id, alias, event)
            ).fetchone()
            if batch is None:
                raise HTTPException(400, "That batch is not yours.")
            if batch["submitted_at"] is None:  # a re-post of a submitted batch is ignored
                ids = {r[0] for r in conn.execute("SELECT joke_id FROM batch_jokes WHERE batch_id=?", (batch_id,))}
                if set(ranks) != ids or sorted(ranks.values()) != list(range(1, len(ids) + 1)):
                    return batch_page(
                        request, conn, ev, token, batch_id, status=422, laughed=laughed,
                        error=TEXTS[ev.language]["error_incomplete"],
                    )
                try:
                    rating.submit_batch(conn, alias, event, batch_id, sorted(ranks, key=ranks.get), laughed)
                except ValueError as e:
                    raise HTTPException(400, str(e))
        return back(event, token)

    return app
