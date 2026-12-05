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

An `[events.<name>]` section in `config.toml` may set its own `models`, `conversations` and `jokes_per_conversation`; otherwise the global values apply. `-m`, `-k` and `--conversations` override them for every selected event, so `-m X` without `-e` runs X in all events, including ones that don't list it. `jokes check` shows each event's size.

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

### Cleaning and reviewing

```sh
uv run jokes clean                       # rebuild data/jokes.db (generations) from the raw log + annotations.json
uv run jokes show -e xmas-hu             # review cleaned generations (gen id, model, ordinal, flags)
uv run jokes show -m gemma3-27b --raw    # raw reply next to the cleaned text
uv run jokes show --flagged              # only auto-flagged / excluded jokes
uv run jokes show --changed              # only jokes where cleaning changed something

uv run jokes exclude 67 68 -r "refusal"  # keep generations out of the rating pool (undo with --undo)
uv run jokes edit 93 --text "..."        # replace a generation's text by hand (undo with --reset)
uv run jokes move 921 922 -e xmas-hu     # rate them in another event's pool (undo with --undo)
```

`jokes clean` only does mechanical work. It strips:

- reasoning;
- chatty intros, both as their own paragraph and glued to the first line ("Sure! Here's another one:", "Alright, here's another one: Why…", "Itt egy vicc:", "Rögtön!", "Tudom, …:");
- outros ("Hope that made you laugh!", "Let me know if you want another!", and any trailing paragraph that starts with an emoji);
- explanations of the joke (a paragraph starting "Ez a vicc…", "This joke…", "The humor…", and everything after it);
- `**Joke:**` labels, "(wait for it...)" asides and gemma's leading "...";
- bold/italics wrapped around a whole line (`**Question?**` / `*Answer!*`; emphasis inside a line is kept), wrapping quotes and trailing emoji.

A new rule must not change texts that were already fine: after editing `clean.py`, compare the cleaned text of every generation before and after (copy `data/jokes.db` first, run `jokes clean`, diff the `cleaned` column). It never decides whether something is a joke. Those calls are yours: `exclude` and `edit` save them in `data/annotations.json` (keyed by a stable generation key, not by the id), and `clean` re-applies them every time, so you can keep tuning the rules safely. The ids you pass are generation ids, as printed by `show`. Auto-flags are `refusal`, `long` (over 500 chars), `loop` (a line repeated 3+ times), `short` and `empty`. They are hints only; nothing is excluded automatically.

### Duplicates

`jokes clean` also builds the unique `jokes` (identical normalized text = one joke; every generation points at its joke via `joke_id`).

```sh
uv run jokes dupes -e xmas-en -t 0.4   # near-duplicate candidates (3-gram similarity), best first
uv run jokes merge 15 57               # declare jokes to be the same; the first one's wording is kept
uv run jokes merge 15 57 --undo
```

Merges are saved as groups in `data/annotations.json`. Joke ids are renumbered after each merge (they are only frozen once rating starts), so re-run `dupes` between merges. Merges are keyed by generation key, so they survive a rebuild; but merge by the ids you have just listed, not older ones. Current result: 80 English replies → 33 unique jokes; 59 rated Hungarian replies (21 excluded) → 57 unique jokes.

### Rating a reply in another event's pool

A generation's `event` and `language` are those of the prompt that produced it. If a model answers in the other language but the joke is good, `jokes move IDS -e xmas-hu` rates it in that event's pool instead (it also includes it again if it was excluded). It is saved as `rate_event` in `data/annotations.json`; the generation keeps its own `event`/`language`, so "answered the English prompt in Hungarian" stays measurable. Jokes, `dupes`, `merge` and `show -e` all work on the rating pool (`rate_event`).

## Findings from reading the raw replies

What the first full run (11 models × 2 events × 5 jokes = 110 replies) looked like before cleaning. The five models added later are covered at the end of this section.

**English**

- **Wrappers are the norm.** Most models add an intro ("Sure! Here's another one:") and an outro ("Hope that brightened your day!"). The exceptions are `qwen3.8-27B`, `gpt-oss-20b` and `mistral-small-24b`, which answer with just the joke. `command-r7b` wraps every joke in quotes, `deepseek-r1-32b` adds a `**Joke:**` label, and `gemma3-27b` puts "..." before every punchline and ends with an emoji.
- **`olmo2-13b` moralizes.** Every joke is followed by a paragraph of life advice (tomato joke → balanced diets, bicycle joke → tire pressure).
- **The same jokes keep coming back.** Only 34 of the 55 English jokes are distinct. "Why don't scientists trust atoms?" appears 8 times (5 models), "fake noodle/spaghetti → impasta" 7 times (7 models) and the scarecrow award 6 times (6 models). Those three alone are 21 of 55 jokes. The one-liners from `qwen3.8-27B` (the anti-gravity book, the chemistry joke, past/present/future in a bar) are the only English set with no common repeats.
- **Follow-ups are not always one joke.** `glm4-9b` joke 3 contains two jokes plus a parenthetical aside; it needs a manual `edit`.
- **Nobody refused in English.**

**Hungarian**

- **Quality drops sharply and unevenly.** `qwen3.8-27B` and `gemma3-27b` produce real, readable Hungarian jokes, mostly in the classic "dialogue" format. `glm4-9b` writes grammatical but long-winded shaggy-dog stories.
- **Refusal:** `mistral-small-24b` refused (or deflected) all 5 times ("Sajnos, nem tudok vicceket mesélni").
- **No jokes at all:** `olmo2-13b` answered every request with a rambling pseudo-essay about Hungarian culture and technology (the replies are 700+ characters). `llama3.2-3b` replied "Mi van?" ("What?") followed by number puzzles or incoherent stories. `llama3.1-8b` produced five one-line questions of the form "Mi van, ha …?" with no punchline.
- **Broken Hungarian:** `deepseek-r1-32b` and `command-r7b` write broken, invented words, and `command-r7b` joke 5 degenerates into a loop that repeats the same sentence.
- **Mild repetition and nonsense:** `phi4-14b` told five "swan" jokes in a row that don't make sense, and `gpt-oss-20b` produced wordplay that doesn't work. Two of its replies contain two jokes.
- **Ordinal effect:** In English the later jokes of several models drift toward stock material, and in Hungarian some models degrade as the conversation goes on (`command-r7b`). We'll test this properly in the analysis.

**Decision for the rating pool:** refusals are excluded (all 5 Hungarian `mistral-small-24b` replies; #66 is a deflection that the `refusal` flag missed, so it was excluded by hand). They still count as failures in the paper ("failure to produce a joke" rate per model and language). Weak jokes **stay in**: failing to be funny is what the study measures. Replies that are not jokes at all are excluded (they still count as failures): the `olmo2-13b` essays, the incoherent `llama3.2-3b` stories and number puzzles, and long stories (`command-r7b`). One of each (`olmo2-13b` #87 was later excluded too) was kept early on for fun.

**Round 2 findings** (`command-r-35b`, `aya-expanse-32b`, `olmo-3.1-32b`, `eurollm-22b`, `qwen-hun-27b`; 50 replies):

- **`qwen-hun-27b` answers English prompts in Hungarian** (5 of 5), and some of those are among the best Hungarian jokes. They are rated in the Hungarian pool (`jokes move … -e xmas-hu`, see below), so this one model has 10 jokes there, twice as many as any other. It also thinks before answering, and one early test reply came back empty after 1,464 tokens.
- **`eurollm-22b`** has real, grammatical Hungarian, but each Hungarian reply holds 2–3 jokes plus "Vagy egy klasszikus magyar vicc:" and a closing question; all five were edited down to the first joke. Several of its jokes reuse the same punchline template ("…van a lába!"). Its English replies are clean after cleaning.
- **`aya-expanse-32b`**: Hungarian refusal on #1 (excluded), and each other reply explains the joke afterwards; the cleaner now cuts that.
- **`olmo-3.1-32b`**: clean, stock English; Hungarian is near-nonsense ("kisbécs"), three replies excluded.
- **`command-r-35b`**: all five Hungarian jokes use one template ("Mi a különbség X és Y között?"); English is stock jokes.
- **Stock jokes again:** every new model's English set merged into the existing atoms / scarecrow / impasta / can't-opener / tomato / gummy-bear jokes.
- **Merge ids:** two merge mistakes came from merging by stale joke ids (ids renumber after every merge); fixed in `annotations.json`.

## Concepts

- **Event**: one rating round in one language (e.g. `xmas-en`, `xmas-hu`), with its own prompts and its own friend links.
- **Generation**: one model reply. Each model gets one conversation per event. It opens with `first_prompt`, then `more_prompt` repeats until `jokes_per_conversation` replies are collected. Each generation records its ordinal (1st, 2nd, …).
- **Joke**: a unique joke, the unit friends rank. Several generations (other models, or the same model again) can be the same joke; friends rate it once, and every model that told it is credited. Merging generations into jokes is the next step (see `DESIGN.md`).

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
| `command-r-35b` | Cohere | 35B | added in round 2; RAG/tool-use oriented, Hungarian not officially supported |
| `aya-expanse-32b` | Cohere | 32B | added in round 2; 23 languages, Hungarian not among them |
| `olmo-3.1-32b` | AI2 | 32B | added in round 2; instruct variant (not Think); English-centric |
| `eurollm-22b` | UTTER project | 22B | added in round 2; EU multilingual, official Hungarian support; community GGUF (`hf.co/bartowski/…`) |
| `qwen-hun-27b` | community | 27B | added in round 2; Hungarian-tuned Qwen fine-tune; thinks before it answers |

Why this lineup:

- **Spread:** 16 models from 13 labs or projects, 3B to 35B parameters, which makes a "does size matter for comedy?" figure possible.
- **The underdog:** `llama3.2-3b` stays in as a baseline. It would be a great twist if it beat the 27B models.
- **Hungarian:** `olmo2-13b` was trained almost entirely on English, and `llama3.2-3b`, `command-r7b`, `glm4-9b` and the `deepseek-r1-32b` distill will probably produce shaky Hungarian. They stay in on purpose: broken-Hungarian jokes are their own genre, and they give the paper a "multilingual robustness" section.
- **Models that think first:** `qwen3.8-27B`, `gpt-oss-20b` and `deepseek-r1-32b` reason before they answer. The reasoning is stripped from the joke shown to raters, but it stays in the raw log ("the model deliberated for 2,400 tokens to produce a pun" is a data point).
- **No generic aliases:** names like `chat-default` and `chat-smart` hide which model is actually behind them.
- **Model switching:** loading a model takes up to ~15 s, so the generator runs every event for one model before moving to the next. Each model loads only once.

## Data

- `data/generations.jsonl`: raw log of every model reply (append-only).
- `data/annotations.json`: your manual decisions (exclusions, edits, merge groups, and `rate_event` moves into another event's pool). Tracked in git.
- `data/jokes.db`: the catalog, with tables `generations` (what the models said) and `jokes` (unique jokes, filled in by the duplicate step). Tracked in git, but disposable: `uv run jokes clean` rebuilds it from the log and `annotations.json`.
- `data/friends.json` (later): the friends, as animal aliases (Otter, Badger, …), each with one personal link token per event. Tracked in git (the repo is private until the reveal). No real names, no emails.
- `data/rating.db` and `data/ratings.jsonl` (later): batches and rankings. **Git-ignored** and not rebuildable, so back them up separately.

`data/` is git-ignored.
