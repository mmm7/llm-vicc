"""Command-line entry point: `uv run jokes --help`."""

from __future__ import annotations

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
def generate() -> None:
    """Ask each model for jokes in a multi-turn conversation (step 1c)."""
    raise SystemExit("Not implemented yet.")


if __name__ == "__main__":
    app()
