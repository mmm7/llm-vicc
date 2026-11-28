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

## Usage

### Generating jokes

```sh
# Full run: every model × every event, with settings from config.toml
uv run jokes generate

# Small test: one model, one event, 2 jokes
uv run jokes generate -m llama3.1-8b -e xmas-en -k 2

# Resume / extend: the same conversation continues at joke #3 (it doesn't restart)
uv run jokes generate -m llama3.1-8b -e xmas-en -k 3

# A model that thinks before answering, in Hungarian
uv run jokes generate -m gpt-oss-20b -e xmas-hu -k 2
```

`-m` and `-e` can be repeated. Generation is resumable: interrupt it with Ctrl-C and run the same command again. Each conversation picks up from its last logged joke. Raising `-k` later lengthens existing conversations instead of starting new ones.

Inspect the raw log:

```sh
uv run python -c "
import json
for l in open('data/generations.jsonl'):
    r = json.loads(l)
    print(r['conversation'], r['ordinal'], r['latency_s'], r['finish_reason'],
          'reasoning:', len(r['reasoning'] or ''), 'chars', r['usage'])"
```

## Concepts

- **Event**: one rating round in one language (e.g. `xmas-en`, `xmas-hu`), with its own prompts and its own friend links.
- **Generation**: each model gets one conversation per event. It opens with `first_prompt`, then `more_prompt` repeats until `jokes_per_conversation` jokes are collected. Each joke records its ordinal (1st, 2nd, …).

## The model lineup

`config.toml` uses LiteLLM's aliases (e.g. `gemma3-27b`), not the Ollama backend names (`ollama_chat/gemma3:27b`). `uv run jokes check` shows which aliases exist.

| Model | Lab | Size | Notes |
|---|---|---|---|
| `qwen3.8-27B` | Alibaba | 27B | thinks before it answers; alias for `qwen3.8:27b-64k` |
| `gpt-oss-20b` | OpenAI | 20B | thinks before it answers |
| `gemma3-27b` | Google | 27B | likely the strongest in Hungarian |
| `deepseek-r1-32b` | DeepSeek | 32B | thinks before it answers; slow; Qwen-based distill |
| `llama3.1-8b` | Meta | 8B | |
| `llama3.2-3b` | Meta | 3B | the underdog baseline |
| `mistral-small-24b` | Mistral | 24B | |
| `phi4-14b` | Microsoft | 14B | |
| `olmo2-13b` | AI2 | 13B | trained almost entirely on English |
| `glm4-9b` | Zhipu | 9B | |
| `command-r7b` | Cohere | 7B | |

Why this lineup:

- **Spread:** 11 models from 10 labs, 3B to 32B parameters, which makes a "does size matter for comedy?" figure possible.
- **The underdog:** `llama3.2-3b` stays in as a baseline. It would be a great twist if it beat the 27B models.
- **Hungarian:** `olmo2-13b` was trained almost entirely on English, and `llama3.2-3b`, `command-r7b`, `glm4-9b` and the `deepseek-r1-32b` distill will probably produce shaky Hungarian. They stay in on purpose: broken-Hungarian jokes are their own genre, and they give the paper a "multilingual robustness" section.
- **Models that think first:** `qwen3.8-27B`, `gpt-oss-20b` and `deepseek-r1-32b` reason before they answer. The reasoning is stripped from the joke shown to raters, but it stays in the raw log ("the model deliberated for 2,400 tokens to produce a pun" is a data point).
- **No generic aliases:** names like `chat-default` and `chat-smart` hide which model is actually behind them.
- **Model switching:** loading a model takes up to ~15 s, so the generator runs every event for one model before moving to the next. Each model loads only once.

## Data

- `data/generations.jsonl`: raw log of every model reply (append-only).
- `data/jokes.db`: SQLite database with cleaned jokes, friends, links and rankings.

`data/` is git-ignored.
