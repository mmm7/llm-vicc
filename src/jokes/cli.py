"""Command-line entry point: `uv run jokes --help`."""

from __future__ import annotations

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

    typer.echo(f"LiteLLM at {c.base_url}: {len(available)} models")
    for m in available:
        mark = "✔ in config" if m in c.models else ""
        typer.echo(f"  {m:40} {mark}")
    missing = [m for m in c.models if m not in available]
    if missing:
        typer.echo(f"\nIn config but not served by LiteLLM: {', '.join(missing)}")
    typer.echo(f"\nEvents: {', '.join(f'{e.name} ({e.language})' for e in c.events.values())}")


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
    models = model or c.models
    events = [c.event(e) for e in event] if event else list(c.events.values())
    gen.run(
        c,
        client(c),
        models=models,
        events=events,
        jokes_per_conversation=jokes or c.jokes_per_conversation,
        conversations=conversations or c.conversations,
        echo=typer.echo,
    )
    typer.echo(f"\nLog: {gen.LOG_PATH}")


if __name__ == "__main__":
    app()
