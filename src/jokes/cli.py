"""Command-line entry point: `uv run jokes --help`."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from openai import OpenAI

from jokes import config as cfg

app = typer.Typer(no_args_is_help=True, help="LLM joke study.")


def client(c: cfg.Config) -> OpenAI:
    return OpenAI(base_url=c.base_url, api_key=c.api_key, timeout=c.timeout_s)


@app.command()
def check() -> None:
    """Check the LiteLLM connection and compare its models with config.toml."""
    c = cfg.load()
    try:
        available = sorted(m.id for m in client(c).models.list())
    except Exception as e:  # noqa: BLE001 - show any connection problem plainly
        raise SystemExit(f"Could not reach LiteLLM at {c.base_url}: {e}")

    configured = list(dict.fromkeys(c.models + [m for e in c.events.values() for m in e.models]))
    typer.echo(f"LiteLLM at {c.base_url}: {len(available)} models")
    for m in available:
        mark = "✔ in config" if m in configured else ""
        typer.echo(f"  {m:40} {mark}")
    missing = [m for m in configured if m not in available]
    if missing:
        typer.echo(f"\nIn config but not served by LiteLLM: {', '.join(missing)}")
    typer.echo("\nEvents:")
    for e in c.events.values():
        typer.echo(f"  {e.name} ({e.language}): {len(e.models)} models × {e.conversations} × {e.jokes_per_conversation} jokes")


@app.command()
def generate(
    event: Annotated[list[str] | None, typer.Option("--event", "-e", help="Only these events (repeatable).")] = None,
    model: Annotated[list[str] | None, typer.Option("--model", "-m", help="Only these models (repeatable).")] = None,
    jokes: Annotated[int | None, typer.Option("--jokes", "-k", help="Jokes per conversation (overrides config).")] = None,
    conversations: Annotated[int | None, typer.Option(help="Conversations per model/event (overrides config).")] = None,
) -> None:
    """Ask each model for jokes in multi-turn conversations. Resumes where it left off."""
    from jokes import generate as gen

    c = cfg.load()
    events = [c.event(e) for e in event] if event else list(c.events.values())
    gen.run(
        c,
        client(c),
        events=events,
        models=model,
        jokes_per_conversation=jokes,
        conversations=conversations,
        echo=typer.echo,
    )
    typer.echo(f"\nLog: {gen.LOG_PATH}")


@app.command()
def clean() -> None:
    """Rebuild the generations table from the raw log and data/annotations.json."""
    from jokes import db

    conn = db.connect()
    n, orphans = db.rebuild(conn)
    total, flagged, excluded = conn.execute(
        "SELECT COUNT(*), SUM(flags != ''), SUM(excluded) FROM generations"
    ).fetchone()
    typer.echo(f"{n} generations processed → {db.DB_PATH}")
    typer.echo(f"{total} in db, {flagged or 0} auto-flagged, {excluded or 0} excluded (annotations.json)")
    for key in orphans:
        typer.echo(f"warning: annotations.json has an entry for {key!r}, which matches no generation")


@app.command()
def show(
    event: Annotated[str | None, typer.Option("--event", "-e")] = None,
    model: Annotated[str | None, typer.Option("--model", "-m")] = None,
    raw: Annotated[bool, typer.Option("--raw", help="Also print the raw reply.")] = False,
    flagged: Annotated[bool, typer.Option("--flagged", help="Only auto-flagged or excluded generations.")] = False,
    changed: Annotated[bool, typer.Option("--changed", help="Only where cleaning changed the text.")] = False,
) -> None:
    """Print cleaned generations for review (gen id, model, ordinal, flags)."""
    from jokes import db

    q, args = "SELECT * FROM generations WHERE 1=1", []
    if event:
        q += " AND rate_event=?"; args.append(event)  # the pool a generation is rated in
    if model:
        q += " AND model=?"; args.append(model)
    if flagged:
        q += " AND (flags != '' OR excluded=1)"
    q += " ORDER BY rate_event, model, ordinal"
    for row in db.connect().execute(q, args):
        if changed and row["cleaned"] == row["raw"].strip():
            continue
        marks = " ".join(filter(None, [
            f"[{row['flags']}]" if row["flags"] else "",
            f"[EXCLUDED: {row['exclude_reason']}]" if row["excluded"] else "",
            "[EDITED]" if row["override_text"] is not None else "",
            f"[RATED IN {row['rate_event']}]" if row["rate_event"] != row["event"] else "",
        ]))
        jid = f"  → joke #{row['joke_id']}" if row["joke_id"] else ""
        typer.echo(f"\ngen #{row['id']}  {row['event']}  {row['model']}  joke {row['ordinal']}{jid}  {marks}")
        if raw:
            typer.echo("  RAW:     " + row["raw"].strip().replace("\n", "\n           "))
            typer.echo("  CLEANED: " + db.final_text(row).replace("\n", "\n           "))
        else:
            typer.echo("  " + db.final_text(row).replace("\n", "\n  "))


def _keys_for(conn, ids: list[int]) -> list[str]:
    """Map generation ids (as printed by `show`) to their stable keys."""
    keys = []
    for i in ids:
        row = conn.execute("SELECT key FROM generations WHERE id=?", (i,)).fetchone()
        if row is None:
            raise SystemExit(f"No generation with id {i}.")
        keys.append(row["key"])
    return keys


@app.command()
def exclude(
    ids: Annotated[list[int], typer.Argument(help="Generation ids (from `jokes show`).")],
    reason: Annotated[str, typer.Option("--reason", "-r")] = "admin",
    undo: Annotated[bool, typer.Option("--undo", help="Include them again.")] = False,
) -> None:
    """Keep generations out of the rating pool (still counted in failure stats). Saved in annotations.json."""
    from jokes import annotations, db

    conn = db.connect()
    data = annotations.load()
    for key in _keys_for(conn, ids):
        annotations.set_excluded(data, key, None if undo else reason)
    annotations.save(data)
    db.apply_annotations(conn)
    db.build_jokes(conn)
    typer.echo(f"{'Included' if undo else 'Excluded'} {len(ids)} generations → {annotations.PATH}")


@app.command()
def move(
    ids: Annotated[list[int], typer.Argument(help="Generation ids (from `jokes show`).")],
    event: Annotated[str, typer.Option("--event", "-e", help="Event whose rating pool they join.")] = "",
    undo: Annotated[bool, typer.Option("--undo", help="Rate them in their own event again.")] = False,
) -> None:
    """Rate generations in another event's pool (e.g. Hungarian answers to an English prompt).

    They keep their own event/language for the analysis. Moving also includes them again if they
    were excluded (e.g. as "wrong language"); --undo only drops the move. Saved in annotations.json.
    """
    from jokes import annotations, db

    if undo == bool(event):
        raise SystemExit("Give exactly one of --event or --undo.")
    cfg_ = cfg.load()
    if event:
        cfg_.event(event)  # unknown event -> error listing the known ones
    conn = db.connect()
    data = annotations.load()
    for key in _keys_for(conn, ids):
        annotations.set_rate_event(data, key, None if undo else event)
        if not undo:
            annotations.set_excluded(data, key, None)
    annotations.save(data)
    db.apply_annotations(conn)
    db.build_jokes(conn)
    typer.echo(f"{'Moved back' if undo else 'Moved to ' + event}: {len(ids)} generations → {annotations.PATH}")


@app.command()
def edit(
    generation_id: int,
    text: Annotated[str | None, typer.Option("--text", "-t", help="Replacement text.")] = None,
    reset: Annotated[bool, typer.Option("--reset", help="Drop your edit, use the cleaned text again.")] = False,
) -> None:
    """Replace a generation's text by hand (e.g. keep only one of two jokes). Saved in annotations.json."""
    from jokes import annotations, db

    if reset == (text is not None):
        raise SystemExit("Give exactly one of --text or --reset.")
    conn = db.connect()
    (key,) = _keys_for(conn, [generation_id])
    data = annotations.load()
    annotations.set_text(data, key, None if reset else text)
    annotations.save(data)
    db.apply_annotations(conn)
    db.build_jokes(conn)
    typer.echo(f"Generation #{generation_id}: {'edit removed' if reset else 'text replaced'} → {annotations.PATH}")


@app.command()
def dupes(
    event: Annotated[str | None, typer.Option("--event", "-e")] = None,
    threshold: Annotated[float, typer.Option("--threshold", "-t", help="Minimum 3-gram Jaccard (whole text or last line).")] = 0.35,
) -> None:
    """List near-duplicate candidates between the current unique jokes (best first)."""
    from jokes import db
    from jokes.dupes import candidates

    conn = db.connect()
    q = "SELECT * FROM jokes" + (" WHERE event=?" if event else "") + " ORDER BY event, id"
    jokes = conn.execute(q, [event] if event else []).fetchall()
    for ev in sorted({j["event"] for j in jokes}):
        group = {j["id"]: j["canonical_text"] for j in jokes if j["event"] == ev}
        typer.echo(f"\n=== {ev}: {len(group)} unique jokes ===")
        for w, l, a, b in candidates(group, threshold):
            typer.echo(f"\nwhole {w:.2f}  last-line {l:.2f}")
            for i in (a, b):
                models = [r["model"] + "#" + str(r["ordinal"]) for r in
                          conn.execute("SELECT model, ordinal FROM generations WHERE joke_id=?", (i,))]
                typer.echo(f"  joke #{i} ({', '.join(models)})\n    " + group[i].replace("\n", "\n    "))


@app.command()
def merge(
    ids: Annotated[list[int], typer.Argument(help="Joke ids (from `jokes dupes`); the first one's wording is kept.")],
    undo: Annotated[bool, typer.Option("--undo", help="Split these jokes up again.")] = False,
) -> None:
    """Declare jokes to be the same joke. Saved as a group in annotations.json."""
    from jokes import annotations, db

    conn = db.connect()
    data = annotations.load()
    if undo:
        keys = {r["key"] for i in ids for r in conn.execute("SELECT key FROM generations WHERE joke_id=?", (i,))}
        data["groups"] = [g for g in data["groups"] if not keys & set(g)]
    else:
        keys = []
        for i in ids:
            row = conn.execute("SELECT g.key FROM jokes j JOIN generations g ON g.id=j.canonical_generation_id WHERE j.id=?", (i,)).fetchone()
            if row is None:
                raise SystemExit(f"No joke with id {i}.")
            keys.append(row["key"])
        # fold in earlier groups that touch these generations
        old = [g for g in data["groups"] if set(g) & set(keys)]
        data["groups"] = [g for g in data["groups"] if g not in old]
        merged = list(keys)
        for g in old:
            merged += [k for k in g if k not in merged]
        data["groups"].append(merged)
    annotations.save(data)
    db.build_jokes(conn)
    n = conn.execute("SELECT COUNT(*) FROM jokes").fetchone()[0]
    typer.echo(f"{'Split' if undo else 'Merged'} → {annotations.PATH}; {n} unique jokes now")


friends_app = typer.Typer(no_args_is_help=True, help="Raters and their personal links.")
app.add_typer(friends_app, name="friends")


@friends_app.command("add")
def friends_add(
    event: Annotated[list[str], typer.Option("--event", "-e", help="Events they may rate (repeatable).")],
    alias: Annotated[str | None, typer.Argument(help="Animal alias; omitted = pick an unused one.")] = None,
) -> None:
    """Add a friend, or more events for an existing one. Run `friends sync` afterwards."""
    from jokes import friends

    c = cfg.load()
    for e in event:
        c.event(e)
    data = friends.load()
    try:
        alias = friends.add(data, event, alias)
    except ValueError as e:
        raise SystemExit(str(e))
    friends.save(data)
    typer.echo(f"{alias}: {', '.join(sorted(data[alias]))} → {friends.PATH}")
    typer.echo("Run `uv run jokes friends sync` to activate the links.")


@friends_app.command("import")
def friends_import(
    path: Annotated[Path, typer.Argument(help="Private who-is-who CSV: name, languages, alias, note.")] = Path("data/people.csv"),
) -> None:
    """Give each person in the CSV an alias and a link per language. Run `friends sync` afterwards."""
    from jokes import friends, people

    c = cfg.load()
    data = friends.load()
    try:
        table = people.read(path)
        by_lang = people.events_by_language(c)
        warnings = people.import_people(table, data, by_lang)
    except (ValueError, OSError) as e:
        raise SystemExit(str(e))
    friends.save(data)
    people.write(path, table)
    for w in warnings:
        typer.echo(f"warning: {w}", err=True)
    for row in table.rows:
        typer.echo(f"{row['name']:20} {row['alias']:10} {' '.join(by_lang[l] for l in people.languages(row))}")
    typer.echo(f"{len(table.rows)} people → {friends.PATH}; aliases written back to {path}")
    typer.echo("Run `uv run jokes friends sync` to activate the links.")


@friends_app.command("remove")
def friends_remove(
    alias: Annotated[str, typer.Argument(help="Animal alias.")],
    event: Annotated[list[str] | None, typer.Option("--event", "-e", help="Only these events (repeatable).")] = None,
) -> None:
    """Remove a friend, or some of their links, from friends.json. Run `friends sync` afterwards."""
    from jokes import friends

    data = friends.load()
    try:
        gone = friends.remove(data, alias, event)
    except ValueError as e:
        raise SystemExit(str(e))
    friends.save(data)
    typer.echo(f"{alias.capitalize()}: removed {', '.join(gone)} → {friends.PATH}")
    typer.echo("Run `uv run jokes friends sync` to revoke the links.")


@friends_app.command("sync")
def friends_sync() -> None:
    """Load data/friends.json into data/rating.db (removed entries stop working)."""
    from jokes import friends, rating

    if not friends.PATH.exists():  # an empty list would revoke everybody
        raise SystemExit(f"No {friends.PATH}; refusing to sync (that would remove all links).")
    n = friends.sync(rating.connect(), friends.load())
    typer.echo(f"{n} links active → {rating.DB_PATH}")


@app.command()
def status(
    event: Annotated[list[str] | None, typer.Option("--event", "-e", help="Only these events (repeatable).")] = None,
    jokes_: Annotated[bool, typer.Option("--jokes", help="Also list the rankings per joke, fewest first.")] = False,
    brief: Annotated[bool, typer.Option("--brief", help="No per-friend table.")] = False,
) -> None:
    """How the rating is going: friends, batches and rankings per joke. Read-only."""
    import sqlite3

    from jokes import db, rating, status as st

    c = cfg.load()
    if not db.DB_PATH.exists():
        raise SystemExit(f"No catalog at {db.DB_PATH}.")
    catalog = sqlite3.connect(f"{db.DB_PATH.resolve().as_uri()}?mode=ro", uri=True)
    catalog.row_factory = sqlite3.Row
    conn = rating.connect()
    for name in event or list(c.events):
        ev = c.event(name)
        s = st.event_status(conn, catalog, ev, rating.is_closed(conn, name), c.batch_size)
        n = len(s["friends"])
        typer.echo(f"\n{name}  {'CLOSED' if s['closed'] else 'open'}  {s['pool']} jokes, cap {s['cap']:.0%}")
        typer.echo(f"  friends:  {n} with links   " + ", ".join(f"{k} {v}" for k, v in sorted(s["states"].items())))
        typer.echo(f"  batches:  {s['submitted']} submitted, {s['open']} open")
        typer.echo(
            f"  rankings per joke: min {s['min']}, median {s['median']:g}, max {s['max']};"
            f" {s['unrated']} with none, {s['thin']} with fewer than {st.FEW}"
        )
        typer.echo(f"  made me laugh: {s['laughs']} presses; {s['funny']} of {s['pool']} jokes with at least one")
        if not brief and s["friends"]:
            typer.echo(f"  {'friend':12}{'state':13}{'batches':>8}{'seen':>6}{'share':>7}  last ranking (UTC)")
            for f in s["friends"]:
                when = f["open_since"] and f"open since {f['open_since']}" or f["last"] or ""
                typer.echo(f"  {f['alias']:12}{f['state']:13}{f['batches']:>8}{f['seen']:>6}{f['share']:>7.0%}  {when}")
        if jokes_:
            typer.echo(f"  {'joke':>6}{'ranked':>8}{'open':>6}  text")
            texts = {r[0]: r[1] for r in catalog.execute("SELECT id, canonical_text FROM jokes WHERE event=?", (name,))}
            for joke_id, ranked, opened in sorted(s["jokes"], key=lambda t: (t[1], t[0])):
                typer.echo(f"  {joke_id:>6}{ranked:>8}{opened:>6}  {' '.join(texts[joke_id].split())[:60]}")


@app.command()
def phase(
    event: Annotated[str | None, typer.Argument(help="Event name; omitted = list all.")] = None,
    state: Annotated[str | None, typer.Argument(help="open or closed.")] = None,
) -> None:
    """Show, or set, whether an event still takes ratings. Takes effect at once, no restart."""
    from jokes import rating

    c = cfg.load()
    conn = rating.connect()
    if event is None:
        for name in c.events:
            typer.echo(f"{name:10} {'closed' if rating.is_closed(conn, name) else 'open'}")
        return
    c.event(event)
    if state is None:
        typer.echo("closed" if rating.is_closed(conn, event) else "open")
    elif state in ("open", "closed"):
        rating.set_closed(conn, event, state == "closed")
        typer.echo(f"{event}: {state}")
    else:
        raise SystemExit("State must be `open` or `closed`.")


@app.command("reset-ratings")
def reset_ratings(
    test_alias: Annotated[list[str], typer.Option("--test-alias", "-a", help="Friends whose batches are test data (repeatable).")],
    yes: Annotated[bool, typer.Option("--yes", help="Really delete. Without it only reports.")] = False,
) -> None:
    """Wipe test ratings (batches, ratings.jsonl, backups). Refuses if anybody else has batches."""
    from jokes import rating

    conn = rating.connect()
    try:
        counts = rating.reset(conn, {a.capitalize() for a in test_alias}, dry_run=not yes)
    except ValueError as e:
        raise SystemExit(str(e))
    total = sum(counts.values())
    typer.echo(f"{total} batches ({', '.join(f'{a}: {n}' for a, n in sorted(counts.items())) or 'none'}) in {rating.DB_PATH}")
    typer.echo("Deleted, with ratings.jsonl and backups." if yes else "Nothing deleted; add --yes to delete.")


@app.command()
def links(
    event: Annotated[str | None, typer.Option("--event", "-e")] = None,
    alias: Annotated[str | None, typer.Option("--alias", "-a")] = None,
    csv_path: Annotated[Path | None, typer.Option("--csv", help="Group by person, with names, from the who-is-who CSV.")] = None,
    message: Annotated[bool, typer.Option("--message", help="With --csv: a ready greeting per person.")] = False,
) -> None:
    """Print the personal rating links, from data/friends.json."""
    from jokes import friends, people

    c = cfg.load()
    if csv_path:
        if not c.public_url:
            raise SystemExit("Set [rating] public_url in config.toml first.")
        data, by_lang = friends.load(), people.events_by_language(c)
        for row in people.read(csv_path).rows:
            if alias and row.get("alias", "").lower() != alias.lower():
                continue
            found = people.links(row, data, by_lang, c.public_url)
            if message:
                typer.echo(people.greeting(row["name"], row.get("alias", ""), found) or f"# {row['name']}: no links yet, run `friends import`")
                typer.echo("\n" + "-" * 60 + "\n")
            else:
                typer.echo(f"{row['name']} ({row.get('alias') or 'no alias yet'})")
                for lang, url in found:
                    typer.echo(f"  {lang}  {url or 'missing: run `friends import`'}")
        return
    if event:
        c.event(event)
    if not c.public_url:
        typer.echo("warning: [rating] public_url is not set in config.toml; printing paths only", err=True)
    for name, tokens in sorted(friends.load().items()):
        for ev, token in sorted(tokens.items()):
            if (event is None or ev == event) and (alias is None or name == alias.capitalize()):
                typer.echo(f"{name:10} {ev:10} {c.public_url}/e/{ev}/{token}")


@app.command()
def serve(
    host: Annotated[str, typer.Option(help="0.0.0.0 to reach it from other devices.")] = "127.0.0.1",
    port: Annotated[int, typer.Option()] = 8000,
) -> None:
    """Run the rating page. Needs `jokes friends sync` first."""
    import uvicorn

    from jokes import db
    from jokes.web import create_app

    if not db.DB_PATH.exists():
        raise SystemExit(f"No catalog at {db.DB_PATH}; run `uv run jokes clean`.")
    # Behind the reverse proxies: trust their forwarding headers, and keep the personal links
    # out of this process's access log.
    uvicorn.run(create_app(cfg.load()), host=host, port=port, proxy_headers=True,
                forwarded_allow_ips="*", access_log=False)


@app.command()
def backup(
    keep: Annotated[int | None, typer.Option(min=1, help="Keep only the newest N copies (default: keep all).")] = None,
) -> None:
    """Copy rating.db and ratings.jsonl to data/backups (safe while the site runs)."""
    from jokes import rating

    typer.echo(f"{rating.backup(rating.connect(), keep)}")


@app.command()
def simulate(
    event: Annotated[list[str] | None, typer.Option("--event", "-e")] = None,
    raters: Annotated[list[int] | None, typer.Option("--raters", "-n", help="Repeatable.")] = None,
    runs: Annotated[int, typer.Option(help="Random repetitions to average over.")] = 50,
    casual: Annotated[bool, typer.Option("--casual", help="Friends stop after a random number of batches.")] = False,
    lam: Annotated[float | None, typer.Option("--lambda", help="Try another diversity penalty.")] = None,
    exponent: Annotated[float | None, typer.Option("--exponent", help="Try another popularity exponent.")] = None,
) -> None:
    """Simulate friends rating the real catalog, to tune batching. Writes nothing."""
    from jokes import batching, simulate as sim

    if lam is not None:
        batching.DIVERSITY_LAMBDA = lam
    if exponent is not None:
        batching.POPULARITY_EXPONENT = exponent
    c = cfg.load()
    catalog = sim.load_catalog()
    typer.echo(f"lambda={batching.DIVERSITY_LAMBDA} exponent={batching.POPULARITY_EXPONENT} "
               f"runs={runs} {'casual' if casual else 'until the cap'}")
    typer.echo(f"{'event':8} {'raters':>6} {'jokes':>5} {'batches':>7} {'ratings/joke: mean':>19} "
               f"{'min':>4} {'max':>4} {'unrated':>7} {'popular':>7} {'clash%':>6}")
    for e in [c.event(n) for n in event] if event else c.events.values():
        for n in raters or [3, 5, 10]:
            r = sim.simulate(catalog, e, n, c.batch_size, runs, casual)
            typer.echo(f"{e.name:8} {n:6} {r['jokes']:5.0f} {r['batches']:7.1f} {r['mean']:19.1f} "
                       f"{r['min']:4.1f} {r['max']:4.1f} {r['unrated']:7.1f} {r['popular']:7.2f} {r['clash']:6.0f}")


if __name__ == "__main__":
    app()


judge_app = typer.Typer(no_args_is_help=True, help="LLMs as raters: the same task as the friends, stored apart.")
app.add_typer(judge_app, name="judge")


def _judge_events(c: cfg.Config, names: list[str] | None, design: dict | None = None) -> dict[str, str]:
    """event -> language: the named ones, else every event that has a judging prompt (and a design)."""
    from jokes import judge

    if names:
        chosen = [c.event(n) for n in names]
    else:
        chosen = [e for e in c.events.values() if e.language in judge.PROMPTS and (design is None or e.name in design)]
    return {e.name: e.language for e in chosen}


@judge_app.command("design")
def judge_design(
    event: Annotated[list[str] | None, typer.Option("--event", "-e", help="Default: en, hu, de.")] = None,
    k: Annotated[int, typer.Option("-k", help="Appearances of each joke.")] = 20,
    add_k: Annotated[int | None, typer.Option("--add-k", help="Add batches so that every joke appears this many more times; nothing already judged changes.")] = None,
    seed: Annotated[int, typer.Option(help="Random seed.")] = 1,
    force: Annotated[bool, typer.Option("--force", help="Replace an existing design (its judgments become stale).")] = False,
) -> None:
    """Draw the batches every judge will see: each joke K times, never twice in a batch."""
    from jokes import db, judge

    c = cfg.load()
    if add_k is not None:
        if force:
            raise SystemExit("--add-k and --force don't go together: --add-k keeps what exists.")
        for name in _judge_events(c, event, judge.load_design()):
            try:
                d = judge.extend_design(name, add_k)
            except ValueError as e:
                raise SystemExit(str(e))
            typer.echo(f"{name}: +{add_k} appearances of each of {len(d['jokes'])} jokes → {len(d['batches'])} batches, k={d['k']}")
        typer.echo(f"Saved in {judge.DESIGN_PATH}")
        return
    catalog = judge.open_catalog(db.DB_PATH)
    for name, language in _judge_events(c, event).items():
        if language not in judge.PROMPTS:
            raise SystemExit(f"No judging prompt for {language!r} ({name}).")
        try:
            d = judge.make_design(catalog, name, k, c.batch_size, seed, force=force)
        except ValueError as e:
            raise SystemExit(str(e))
        typer.echo(f"{name}: {len(d['jokes'])} jokes × {k} → {len(d['batches'])} batches of {c.batch_size}")
    typer.echo(f"Saved in {judge.DESIGN_PATH}")


@judge_app.command("friends-design")
def judge_friends_design(
    ratings: Annotated[Path, typer.Option(help="The friends' public ratings.")] = Path("data/human_ratings.csv"),
    force: Annotated[bool, typer.Option("--force", help="Replace an existing file (makes its judgments stale).")] = False,
) -> None:
    """Write the batches the friends saw, as a design, so the judges can rank the same ones."""
    from jokes import judge, rating

    if judge.FRIENDS_DESIGN_PATH.exists() and not force:
        raise SystemExit(f"{judge.FRIENDS_DESIGN_PATH} exists; --force replaces it and makes its judgments stale.")
    d = judge.friends_design(rating.read_public_csv(ratings), judge.load_design())
    judge.save_design(d, judge.FRIENDS_DESIGN_PATH)
    for e, v in d.items():
        typer.echo(f"{e}: {len(v['batches'])} batches")
    typer.echo(f"Saved in {judge.FRIENDS_DESIGN_PATH}")


@judge_app.command("run")
def judge_run(
    model: Annotated[list[str], typer.Option("--model", "-m", help="Judge (repeatable); runs one after the other.")],
    event: Annotated[list[str] | None, typer.Option("--event", "-e", help="Default: every designed event.")] = None,
    repeats: Annotated[int, typer.Option(help="Run every batch this many times (to measure self-consistency).")] = 1,
    workers: Annotated[int, typer.Option(help="Parallel calls per judge. 1 for local models, more for APIs.")] = 1,
    limit: Annotated[int | None, typer.Option(help="Stop after this many new judgments (a spending cap).")] = None,
    retry_failed: Annotated[bool, typer.Option("--retry-failed", help="Ask again where the answer could not be read.")] = False,
    design_path: Annotated[Path | None, typer.Option("--design", help="Another design, e.g. data/judge_batches_friends.json.")] = None,
    log: Annotated[Path | None, typer.Option(help="Another log file (use one per running process).")] = None,
) -> None:
    """Show the designed batches to a model and log its rankings. Resumable."""
    from jokes import judge

    c = cfg.load()
    design = judge.load_design(design_path)
    events = _judge_events(c, event, design)
    missing = [e for e in events if e not in design]
    if missing or not events:
        raise SystemExit(f"No design for {', '.join(missing) or 'any event'}; run `jokes judge design` first.")
    try:
        added = judge.run(
            client(c), model, events, design, repeats=repeats, workers=workers, limit=limit,
            retry_failed=retry_failed, log_path=log, echo=typer.echo,
        )
    except RuntimeError as e:
        raise SystemExit(str(e))
    typer.echo(f"\n{added} judgments added to {log or judge.LOG_PATH}")


@judge_app.command("strip")
def judge_strip(
    src: Annotated[Path, typer.Option(help="The full log, with reasoning.")] = Path("data/judgments.full.jsonl"),
    dst: Annotated[Path, typer.Option(help="The copy without reasoning, the one that is committed.")] = Path("data/judgments.jsonl"),
) -> None:
    """Write the judgment log without the models' reasoning (about half its size), for committing."""
    from jokes import judge

    if not src.exists():
        raise SystemExit(f"{src} does not exist.")
    if src.resolve() == dst.resolve():
        raise SystemExit("src and dst are the same file: keep the full log under another name first.")
    r = judge.strip_reasoning(src, dst)
    typer.echo(f"{r['records']} records → {dst}: {r['size_bytes'] / 1e6:.1f} MB, {r['dropped_bytes'] / 1e6:.1f} MB of reasoning left out.")


@judge_app.command("status")
def judge_status(
    design_path: Annotated[Path | None, typer.Option("--design", help="Another design.")] = None,
    log: Annotated[list[Path] | None, typer.Option(help="Log file(s) to read (repeatable).")] = None,
) -> None:
    """Progress per judge and event, and the numbers to watch: unreadable answers, laugh rate, position bias."""
    from jokes import judge

    records = [r for p in log for r in judge.read_log(p)] if log else judge.read_log()
    rows = judge.status(judge.load_design(design_path), records)
    if not rows:
        typer.echo("No judgments yet.")
        return
    typer.echo(f"{'judge':22}{'event':9}{'done':>12}{'unread.':>8}{'stale':>6}{'laughs':>8}{'1st→top':>9}{'sec':>7}{'tokens':>9}")
    for r in rows:
        typer.echo(
            f"{r['judge']:22}{r['event']:9}{f'{r['ok']}/{r['total']}':>12}{r['failed']:>8}{r['stale']:>6}"
            f"{r['laugh_rate']:>8.0%}{r['first_on_top']:>9.0%}{r['latency']:>7.1f}{r['tokens']:>9}"
        )
    typer.echo("\n1st→top: how often the joke shown first was ranked first; chance is 20%.")


analyze_app = typer.Typer(no_args_is_help=True, help="Analysis of the results (read-only).")
app.add_typer(analyze_app, name="analyze")


@analyze_app.command("judges")
def analyze_judges(
    event: Annotated[list[str] | None, typer.Option("--event", "-e", help="Default: every designed event.")] = None,
    rounds: Annotated[int, typer.Option(help="Random splits and bootstrap resamples.")] = 100,
    ratings: Annotated[Path | None, typer.Option(help="The friends' ratings: the database or the public CSV. Default: data/rating.db if it exists, else data/human_ratings.csv.")] = None,
    markdown: Annotated[Path | None, typer.Option("--markdown", help="Also write the tables here, as markdown.")] = None,
) -> None:
    """Do the judges agree with the friends? Rank correlation of Plackett-Luce strengths, per judge."""
    import sqlite3

    from jokes import analyze, judge, rating

    path = Path(ratings or (rating.DB_PATH if rating.DB_PATH.exists() else rating.PUBLIC_CSV))
    if path.suffix == ".csv":
        conn = path
    else:
        conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    design, records = judge.load_design(), judge.read_log()
    reports: list[str] = []
    for name in event or list(design):
        try:
            r = analyze.compare(conn, design, records, name, rounds)
        except ValueError as e:
            typer.echo(f"{name}: {e}")
            continue
        typer.echo("\n" + analyze.render(r))
        reports.append(analyze.render(r, markdown=True))
    typer.echo(
        "rho: Spearman of the judge's Plackett-Luce strengths with the friends' (their split-half r is the practical ceiling). "
        "rho better half: the same within the friends' better half of the jokes. top-5/10: how many of the friends' top 5/10 are in the "
        "judge's. self tau: agreement between a judge's two passes. first-place bias: the shown position it picks first most often "
        "(20% is neutral; ! = above 40%, the judge is not reading the jokes)."
    )
    if markdown:
        markdown.write_text("\n".join(reports), encoding="utf-8")
        typer.echo(f"Markdown written to {markdown}")


@app.command("export-ratings")
def export_ratings(
    event: Annotated[list[str] | None, typer.Option("--event", "-e", help="Default: xmas-en, xmas-hu, xmas-de.")] = None,
    ratings: Annotated[Path | None, typer.Option(help="The rating database; default data/rating.db.")] = None,
    out: Annotated[Path | None, typer.Option(help="Where to write the CSV; default data/human_ratings.csv.")] = None,
) -> None:
    """Write the friends' rankings as a CSV that can be published: aliases only, no tokens, no clock times."""
    import sqlite3

    from jokes import rating

    out = out or rating.PUBLIC_CSV

    path = Path(ratings or rating.DB_PATH)
    if not path.exists():
        raise SystemExit(f"{path} does not exist.")
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    events = tuple(event or rating.PUBLIC_EVENTS)
    rows = rating.public_rows(conn, events)
    rating.write_public_csv(rows, out)
    friends_n = len({(r["event"], r["alias"]) for r in rows})
    typer.echo(f"{len(rows)} ranked jokes from {friends_n} friends in {', '.join(events)} → {out}")


results_app = typer.Typer(no_args_is_help=True, help="Compute the numbers of a report section into results/.")
app.add_typer(results_app, name="results")


@results_app.command("jokes")
def results_jokes(
    ratings: Annotated[Path | None, typer.Option(help="The friends' ratings CSV; default data/human_ratings.csv.")] = None,
) -> None:
    """Section 1: the golden ranking and the headline jokes, from the public CSV (no private data)."""
    from jokes import results

    typer.echo(f"wrote {results.build_jokes(ratings)}")


@results_app.command("writers")
def results_writers() -> None:
    """Section 2: how each model failed and how the friends ranked its jokes (needs results/jokes.json)."""
    from jokes import results

    typer.echo(f"wrote {results.build_writers()}")


@results_app.command("awards")
def results_awards() -> None:
    """Section 4: the awards, from the friends' public ratings alone."""
    from jokes import results

    typer.echo(f"wrote {results.build_awards()}")


@results_app.command("humans-vs-ai")
def results_humans_vs_ai() -> None:
    """Section 5: the judges against the friends on the friends' own batches (about a minute per language)."""
    from jokes import results

    typer.echo(f"wrote {results.build_humans_vs_ai()}")


@results_app.command("personal")
def results_personal() -> None:
    """The closing pages: data/personal.json, one summary per friend and language. Private (git-ignored); deploy.sh copies it."""
    from jokes import results

    typer.echo(f"wrote {results.build_personal()}")


@results_app.command("languages")
def results_languages() -> None:
    """Section 6: the three languages side by side (needs results/jokes.json, writers.json and judges.json)."""
    from jokes import results

    typer.echo(f"wrote {results.build_languages()}")


@results_app.command("judges")
def results_judges(
    ratings: Annotated[Path | None, typer.Option(help="The friends' ratings CSV; default data/human_ratings.csv.")] = None,
    rounds: Annotated[int, typer.Option(help="Bootstrap rounds for the intervals (about 8 minutes at 100).")] = 100,
) -> None:
    """Section 3: every judge against the friends, per language, with costs, noise, self-preference and similarity."""
    from jokes import results

    typer.echo(f"wrote {results.build_judges(ratings, rounds)}")


@app.command("report")
def report_cmd(
    out: Annotated[Path | None, typer.Option(help="Output folder; default build/report.")] = None,
    pdf: Annotated[bool, typer.Option("--pdf/--no-pdf", help="Also write report.pdf.")] = True,
    final: Annotated[bool, typer.Option("--final", help="Refuse to build while any section is still a placeholder.")] = False,
) -> None:
    """Build the report (HTML, figures, PDF) from the files in results/. Computes nothing."""
    from jokes.report import build

    try:
        typer.echo(f"built {build.build(out, pdf=pdf, final=final)}")
    except ValueError as err:
        raise SystemExit(str(err)) from err
