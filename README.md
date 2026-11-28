# LLM Joke Study

A double-blind study of jokes told by local open-weight LLMs. The models are served by Ollama behind LiteLLM. Friends rank the jokes in batches without knowing which model wrote what. The results are revealed as a very serious-looking paper.

## Setup

1. Install [uv](https://docs.astral.sh/uv/). It also downloads and manages Python 3.12 for this project, so no system Python is needed:

   ```sh
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

   This installs into `~/.local/bin`; make sure that directory is on your `PATH`.

2. Install the project dependencies:

   ```sh
   uv sync
   ```

3. Edit `config.toml`: set the LiteLLM `base_url`, the `models` to include, and the prompts for each event. If your LiteLLM needs a key:

   ```sh
   export LITELLM_API_KEY=sk-...
   ```

4. Check the connection and see which models LiteLLM serves:

   ```sh
   uv run jokes check
   ```

## Concepts

- **Event**: one rating round in one language (e.g. `xmas-en`, `xmas-hu`), with its own prompts and its own friend links.
- **Generation**: each model gets one conversation per event. It opens with `first_prompt`, then `more_prompt` repeats until `jokes_per_conversation` jokes are collected. Each joke records its ordinal (1st, 2nd, …).

## Data

- `data/generations.jsonl`: raw log of every model reply (append-only).
- `data/jokes.db`: SQLite database with cleaned jokes, friends, links and rankings.

`data/` is git-ignored.
