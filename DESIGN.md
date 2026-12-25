# Design: a double-blind study of LLM-generated jokes

## Goal

A fun project, and a way to learn Claude Code. A chosen set of local open-weight models (Ollama behind LiteLLM, on an RTX 3090) is asked for jokes in several languages. Friends rank the jokes in small batches without knowing which model wrote which. At the "grand reveal" (Christmas) everyone gets a PDF report written in the deadpan tone of a serious journal article.

## Concepts

- **Event**: one rating round with one language, its own prompts and its own friend links (e.g. `xmas-en`, `xmas-hu`). More languages mean more events; nothing is hard-coded to English and Hungarian.
- **Generation**: one model reply. Each model gets one multi-turn conversation per event: `first_prompt`, then `more_prompt` ("One more!") until it has told K jokes. Every generation records its **ordinal** (1st, 2nd, … joke in the conversation), which allows a "do jokes get worse as the model runs out of material?" analysis.
- **Joke**: the unit friends rate: a unique joke, which can be linked to many generations (several models, or the same model more than once). See "Generations and jokes".
- **Phases**: generate → clean/review → rate (blind for friends) → close → analyze → reveal. The admin can see everything at any time. Friends see nothing about results until the reveal.

## Tech stack

| Part | Choice | Why |
|---|---|---|
| Language / tooling | Python 3.12, `uv` | One tool for Python versions, venv and locking |
| CLI | `typer` | `jokes generate / clean / show / …` |
| LLM access | `openai` client → LiteLLM `/v1` | LiteLLM is OpenAI-compatible; models are addressed by LiteLLM alias |
| Storage | JSONL log + `annotations.json` + SQLite | Log and annotations are the truth; the catalog DB is rebuildable from them |
| Web (rating) | FastAPI + Jinja2, plain HTML + vendored SortableJS | Small, no JS build step; drag-to-rank |
| Analysis | `choix` (Plackett-Luce), numpy/pandas, matplotlib | Combines many partial rankings into global scores |
| Report | Typst template + `results.json` + figures → PDF | Single binary, academic look, far easier than LaTeX |

The web app runs behind the user's existing public reverse proxy (the server is already reachable from the internet).

## Configuration (`config.toml`)

- `models`: LiteLLM aliases; see the README for the lineup.
- `[litellm]`: `base_url`, `api_key_env` (the key comes from the environment, never from a file), `timeout_s`.
- `[generation]`: `conversations` per (model, event), `jokes_per_conversation`.
- `[rating]`: `batch_size = 5`, `max_share_per_friend` (default 0.5).
- `[events.<name>]`: `language`, `first_prompt`, `more_prompt`; may override `models`, `conversations`, `jokes_per_conversation` and `max_share_per_friend`. The `generate` flags override the config.

## Data and storage

- `data/generations.jsonl` (tracked): append-only log of every model turn: event, model, conversation, ordinal, prompt, raw response, reasoning, finish reason, token usage, latency, timestamp. The source of truth; makes generation resumable. (`generations.test01.jsonl` is an early test run.)
- `data/annotations.json` (tracked): all manual decisions: exclusions with reasons, text edits, `rate_event` moves, merge groups. Keyed by the stable generation key (`<conversation>#<ordinal>`), never by a database id. Sorted keys keep git diffs readable.
- `data/jokes.db` (SQLite, tracked): the **catalog**, tables `generations` and `jokes`. Rebuilt from the log + annotations; nothing is stored only here. Ids are reproducible: generation id = line number in the log; joke id = lowest generation id among its members, so a change only affects the jokes it touches.
- `data/friends.json` (**git-ignored**, never committed: the tokens are credentials; keep a private copy): who may rate, as `{"<alias>": {"<event>": "<token>"}}`: one random token per friend per event. **Aliases are animals** (Otter, Badger, …), never real names, and no email addresses are stored; the who-is-who lives in the git-ignored `data/people.csv` (`jokes friends import` fills `friends.json` from it), and each friend gets their links by hand. Because neither file is ever committed, the repo can be published after the reveal as it is.
- `results/*.json` (**tracked**): the numbers of each report section, with a header naming the inputs; `build/` (git-ignored): the built report.
- `data/rating.db` (SQLite, **git-ignored**; backups are not built yet): the **rating data**: batches, rankings, laugh flags, and a `friends` table that is a copy of `friends.json` (loaded by `jokes friends sync`, because the web app needs fast token lookups). Rankings refer to a friend by alias. `jokes export-ratings` writes `data/human_ratings.csv` from it (**tracked, public**): one row per ranked joke with the alias, batch number, position, joke keys, rank, laugh flag and how many seconds the batch took, for English, Hungarian and German; no tokens, no clock times, no friend who never submitted. `jokes analyze` reads it when `rating.db` is absent. Rankings cannot be rebuilt, so they get backups, and every submission is also appended to a git-ignored `data/ratings.jsonl`. They stay out of git because the file changes on every submission and "which alias ranked what" should stay between the admin and the friend. It refers to joke ids from the catalog, and the two files can be queried together with SQLite `ATTACH`.
- **The catalog must be frozen when rating opens**: rated jokes may not be renumbered or deleted. Joke ids can still change if a joke is merged or loses its lowest member, so `rating.db` also stores, per assigned joke, the key of the wording shown, the keys of all its generations and the exact text shown. A rating follows the shown key to today's joke, or another member if that one was excluded.

## Generation (`jokes generate`)

- One multi-turn conversation per (model, event, conversation #). No system prompt, model default sampling.
- Earlier replies go back into the history without reasoning; raw reply and reasoning are both logged.
- Model-major order, so each model is loaded once.
- Resumable; a higher `-k` extends existing conversations.

## Cleaning and review (`jokes clean / show / exclude / edit / move`)

- `clean` is deterministic and mechanical (see README); it writes `cleaned` text and advisory flags. Nothing is excluded automatically. Rule changes are checked by diffing all cleaned texts.
- `exclude`, `edit` and `move` take generation ids, write to `annotations.json` and update the DB. An annotation matching no generation produces a warning.
- Policy: weak jokes stay in (failing to be funny is what is measured); refusals and clear non-jokes are excluded and count as failures.

## Generations and jokes

Models repeat each other (80 English replies are 33 unique jokes), so what was *said* and what gets *rated* are separate tables.

- `generations`: one row per reply, with raw and cleaned text, flags, exclusion, `rate_event` and `joke_id`.
- `jokes`: one row per unique joke: pool, canonical text and the generation it came from. The only thing friends rate.

Rules:

1. A friend rates a unique joke at most once and never sees two versions of it.
2. Every model is credited for every generation: its scores are computed over its generations through `joke_id`. Repeats also count against originality.
3. Excluded generations have no joke and count only in the failure statistics.

## Finding duplicates

Only within one rating pool, i.e. one language. The pool is `generations.rate_event`: the prompt's event unless `jokes move` changed it. `event` and `language` keep the prompt's values for the analysis.

1. **Exact:** texts equal after normalization (case, punctuation, quotes, markdown, whitespace, accents) merge automatically.
2. **Candidates:** `jokes dupes` lists pairs by character 3-gram similarity of the whole text and of the last line. It only suggests.
3. **Decision:** the admin merges with `jokes merge`. Same setup and same punchline idea = same joke; a different punchline stays separate.

The canonical text is the first id given to `merge`, otherwise the shortest wording.

An LLM pass (proposing groups, classifying replies as joke / refusal / essay / nonsense, splitting multi-joke replies verbatim) was designed but not built; so far this is done by hand.

## Rating system (database, friends and batch logic done; web page built in English; translations not yet)

- `jokes friends add [alias] -e <event> …` creates a friend with one random token per listed event and writes `data/friends.json`; without an alias it picks an unused animal. `jokes friends sync` loads the file into `rating.db`. `jokes links [--event xmas-hu]` prints the personal URLs (`/e/<event>/<token>`) to paste into the emails. The token is the identity; no login. Per-event tokens mean a leaked link affects one event only, and closing an event disables its links.
- **Intro screen**, shown while the friend has no batches for that event (no extra flag or cookie; each event has its own, in its language). Its "OK, let's rate" button is a form **POST**, which creates the first batch, so mail scanners and link previews that only open the URL assign nothing. A "How does this work?" link on the rating page shows it again. A closed event shows "results revealed soon" instead. Content, briefly: AI models wrote the jokes and which one is secret until the reveal; drag from funniest to least funny, tick "😂" only if actually laughed; many jokes are bad or in broken language, rank them as they are; stop any time and return with the same link; ratings are stored under an animal alias and raters are anonymous in the report. German, Dutch and Czech texts need a native check.
- The page shows a batch of 5 jokes (see "Ranking page"). The friend orders them from funniest to least funny, can tick an optional **"😂 made me laugh"** per joke (an absolute signal; rankings are only relative), and submits. Then "Another batch" or "I'm done". Model names are never shown.
- **Batching** picks 5 unique jokes the friend hasn't been shown:
  - *Priority* = `√(generations the joke represents) ÷ (ratings so far + 1)`, where "ratings so far" includes jokes waiting in open batches,, drawn by weighted random (not top-score). The boost for often-told jokes is small: a single draw favours a joke told 8 times by ~2.8×, but "fewer ratings first" evens that out, and over a whole rating period jokes told 4+ times get only about 1.1× the ratings of one-offs (simulated).
  - *Diversity*: after the first pick, each candidate is multiplied by `1 ÷ (1 + λ·overlap)` (`λ = 2`), where overlap is the number of models it shares with jokes already chosen. A soft nudge towards batches with many different models.
  - *Hard rules*: never a joke the friend has already been shown. Display order is shuffled at the end.
  - *Size*: 5; but with fewer than 10 unseen jokes left (and more than 5), half of them, rounded up (6 → 3 + 3), so no unrankable remainder is stranded.
  - With fewer than 3 eligible jokes left the friend is done (a batch that small carries almost no ranking information).
  - `λ` = 2 and exponent 0.5 were chosen with `jokes simulate`: `λ` mixes models better without affecting coverage. With the expected raters (English and Hungarian 15–20, German 5–10, Dutch 3), practically no joke stays unrated with 5+ raters; German ratings will be thin (about 3 per joke with 5 raters).
- **Per-friend cap**: `max_share_per_friend` (default 0.5; Hungarian 0.35, German 0.6, Dutch 1.0, Czech 0.75) of an event's unique jokes, so one enthusiastic rater doesn't dominate. It is a threshold, not a ceiling: a friend who has been shown fewer than `share × pool` jokes gets a **full batch**, even if that passes the cap. After that: "you've done your share, thank you!".
- **A batch is saved when it is assigned, not when it is submitted.** The intro button, and later "Another batch?", creates a `batches` row (friend, joke ids, status `open`) in `rating.db`. Reloading, or opening the link on another device, returns the same open batch; a new batch is only created after the open one is submitted. The cap counts *assigned* jokes, so refreshing cannot be used to browse the pool. On submit the server checks that the ranking contains exactly the assigned jokes, and a batch can be submitted only once (re-posting is ignored).
- **Coming back**: links are permanent and state is server-side; friends can return later and continue with their open batch or request the next one.
- **Per-event phase** (`rating` / `closed`): `jokes phase xmas-hu closed`; a closed event shows "results revealed soon".
- Every page behind a personal link shows the friend's alias: the English animal name in every language (as in the invitation message), no emoji: small in the corner, and also large on the welcome, thank-you, done and closed pages.
- **Admin view**: `jokes status` shows full progress and live standings (the admin is not blinded). An optional `/admin` page can mirror it.
- Stored per submission: friend, batch id, joke ids in ranked order, laugh flags, timestamp. Re-submitting is idempotent.

## Ranking page (built from the mock)

The spec is `mocks/drag-collapsible.html` (mocks have no server and store nothing). The other two mocks, tap-to-rank and plain drag, were not chosen. Most friends are expected on a phone, and some Hungarian jokes are long (up to about 1000 characters).

- **Layout:** a title and a one-line instruction, then one column of tiles between two full-width markers, "▲ Funniest ▲" and "▼ Least funny ▼", both in the same warm grey. Green is reserved for submitting.
- **Tile:** a left sidebar with ▲ at the top, ▼ at the bottom and the drag grip with the position number between them. Beside it, a top row with the wide "😂 made me laugh" toggle and the collapse/expand control (fixed width, so the toggle doesn't resize), then the joke with its line breaks.
- **Ordering:** drag by the sidebar only, so touching the text scrolls the page; the page auto-scrolls while dragging near an edge. ▲ / ▼ move one place and scroll so the button stays under the finger; they never start a drag and are disabled at the ends.
- **Collapsing:** all tiles start open. A collapsed tile shows three lines fading out, with line breaks squashed on purpose (more text fits); tapping it expands. The laugh toggle stays visible.
- **Bottom bar (fixed):** "Collapse all" / "Expand all" on the left, "Submit ranking" on the right.
- **Submit** opens an "Are you sure?" dialog ("Keep sorting" / "Yes, submit"); the ranking can't be changed afterwards. The dialog is part of the page, not the browser's `confirm()`.
- **Afterwards:** a thank-you screen with "Another batch" and "I'm done".
- SortableJS is shipped with the app (the mock loads it from a CDN).

## LLM judges (`jokes judge`)

Can a model recognize a good joke? The humans are the gold standard; models do the same task, stored apart from `rating.db`.

- **Same task, many more batches.** Batches of 5 in the event's language: rank funniest first, and say which jokes made you laugh. Small batches keep the task identical to the humans' (so the Plackett-Luce fit is too) and easy for small models; models that are asked to order 67 jokes at once mostly measure list handling.
- **A fixed design.** `jokes judge design` draws the batches once per event into `data/judge_batches.json`: each joke K times, never twice in a batch, random positions. Every judge sees the same batches, so judges are compared like for like and position bias averages out. `jokes judge design --add-k N` appends batches (every joke N more times) without touching the existing ones, so a pilot can be extended and its judgments stay valid. Jokes are stored with their text and generation keys, so a later catalog change can't alter or mislabel a design. Judgments carry the batch's hash; after `--force` they show as stale.
- **A fixed prompt** (`PROMPTS` in `judge.py`; en, hu, de). It is written before any result is looked at, and changing it starts a new study. Jokes are labelled A–E, never by id. The answer is JSON; an unreadable one is logged as an error, not retried, unless `--retry-failed`.
- **Blind.** A judge sees joke texts only: no model names, aliases or human ratings. Authorship is joined in only at analysis time.
- **Storage.** `data/judgments.jsonl` (tracked, append-only, like the generation log; **without the models' reasoning**, which was half of its size: the full log is kept locally as `data/judgments.full.jsonl`, ignored by git, and `jokes judge strip` writes the committed copy from it; new judging runs append to the full file, so run it again before committing): judge, event, batch, repeat, order shown, prompt, raw reply, reasoning, tokens, latency, parsed ranking and laughs. Resumable per (judge, event, batch, repeat); API errors are not logged and are retried on the next run.
- **Running.** Local models one after the other (loading one takes up to ~15 s); `--workers` for APIs; `--limit` is a spending cap; `--repeats` asks each batch again, to measure self-consistency. Frontier models are LiteLLM aliases (e.g. via OpenRouter), used like any local model.
- **Pilot first**: one language, small K, a small and a large local model and one frontier model. `jokes judge status` shows unreadable answers, laugh rate and position bias (how often the joke shown first is ranked first; chance is 20%). K is then chosen where two runs of one judge give the same ranking.
- **Frontier judges** are OpenRouter models behind LiteLLM: alias `or-<name>`, `model: "openrouter/<lab>/<model>"` (the `openrouter/` prefix selects LiteLLM's provider; the rest is OpenRouter's id; no `api_base` needed), `api_key: os.environ/OPENROUTER_API_KEY` in LiteLLM's own environment, and `model_info` costs per token (= $/M ÷ 1,000,000) so LiteLLM tracks spend. Check that the alias, the model line and the costs name the same model. The ladder, tested with one real batch each on 2026-12-19 (prices from OpenRouter's list that day; cost per 1,000 English calls extrapolated from that single call, so rough):

  | Alias | OpenRouter id | $/M in / out | Tokens in / out | Reasoning shown | ≈ $ per 1,000 calls |
  |---|---|---|---|---|---|
  | `or-gpt-6-luna` | `openai/gpt-6-luna` | 0.10 / 0.50 | 194 / 122 | yes | 0.08 |
  | `or-deepseek-v4.1-flash` | `deepseek/deepseek-v4.1-flash-1214` | 0.03 / 0.60 | 222 / 200 | yes | 0.13 |
  | `or-claude-haiku-5.5` | `anthropic/claude-haiku-5.5` | 0.10 / 0.50 | 285 / 342 | no (hidden, billed) | 0.20 |
  | `or-gpt-6.2-sol` | `openai/gpt-6.2-sol` | 2 / 10 | 194 / 22 | no | 0.61 |
  | `or-claude-sonnet-5.5` | `anthropic/claude-sonnet-5.5` | 2 / 10 | 285 / 32 | no | 0.89 |
  | `or-claude-opus-5.5` | `anthropic/claude-opus-5.5` | 4 / 20 | 285 / 112 | yes | 3.40 |
  | `or-gemini-4-hydrogen` | `google/gemini-4-hydrogen` | 1.50 / 7.50 | 238 / 645 | yes | 5.20 |
  | `or-gemini-4-neon` | `google/gemini-4-neon` | 3 / 15 | 238 / 672 | yes | 10.80 |

  Within a lab the tiers are ordered by price; the names don't say which model is larger. Reasoning tokens dominate the cost (Sonnet answered in 32 tokens, Gemini used ~650), so cost follows the tokens column of `jokes judge status`, not the price per token; Hungarian prompts are longer. Hidden reasoning is billed but not logged. All answers parsed. Free test aliases: `or-gemma4-26b-free` (a fixed model, but rate-limited upstream) and `or-free-router`, which lets OpenRouter pick the model: `served_model` only echoes the alias, so never use it in the study. Put a spending limit on the OpenRouter key.
- **Pilot, 2026-12-19** (English, K=10 → 66 batches, seed 1, prompt as in `judge.py`; two passes per judge). Kept as the first half of the study: `--add-k` extends it. Self-agreement is the mean Kendall tau between a judge's two passes over the same batch.

  | Judge | Calls | Unreadable | First shown → ranked 1st (chance 20%) | Sec per call | Self-agreement tau | Same #1 joke | Said "laughed" |
  |---|---|---|---|---|---|---|---|
  | `llama3.1-8b` | 132 | 0 | 23% | 0.4 | +0.35 | 36% | 10% |
  | `phi4-14b` | 131 | 1 | 19% | 1.1 | +0.63 | 69% | 38% |
  | `or-claude-haiku-5.5` | 132 | 0 | 13% | 2.2 | +0.78 | 68% | 0% |
  | `or-gpt-6-luna` | 132 | 0 | 24% | 2.9 | +0.84 | 85% | 0% |
  | `gemma4-26b` | 132 | 0 | 30% | 14.4 | +0.75 | 80% | 0% |

  Notes: `gemma4-26b` thinks (~2,000 tokens per call, ~30 minutes for both passes). OpenRouter limits new accounts to 20 requests a minute per model, so `or-gpt-6-luna` needs `--workers 1`; calls that fail on the API aren't logged, so a rerun continues. Haiku and Luna almost never say a joke made them laugh, so the laughed field says little for them. A judge that disagrees with itself (llama) cannot agree with the humans either. Costs for the API models were cents.

  **Against the friends** (`jokes analyze judges -e xmas-en`; 23 friends, 90 batches, ~14 rankings per joke; humans' split-half r = 0.77, whole-sample reliability 0.87; ρ = Spearman of Plackett-Luce strengths; two passes, so 20 rankings per joke; cost = tokens at the configured list prices; the API spending on OpenRouter's dashboard for the whole pilot and this round was $1.95). The 90% range only reflects resampling the judge's own rankings with the humans held fixed, so it is too narrow, and with 33 jokes differences of 0.05–0.1 mean nothing.

  | Judge | ρ with the friends | Self-agreement tau | Tokens out | ≈ $ for 132 calls | Friends' top 5 in judge's top 5 |
  |---|---|---|---|---|---|
  | `or-gemini-4-hydrogen` | 0.79 | +0.91 | 57,800 | 0.48 | 1 |
  | `or-gemini-4-neon` | 0.76 | +0.91 | 77,800 | 1.27 | 1 |
  | `or-gpt-6-luna` | 0.72 | +0.84 | 19,800 | 0.01 | 0 |
  | `or-gpt-6.2-sol` | 0.70 | +0.87 | 2,900 | 0.08 | 1 |
  | `or-claude-sonnet-5.5` | 0.59 | +0.94 | 4,200 | 0.12 | 1 |
  | `gemma4-26b` (local) | 0.49 | +0.75 | – | – | 1 |
  | `or-claude-haiku-5.5` | 0.42 | +0.78 | 41,700 | 0.03 | 1 |
  | `llama3.1-8b` (local) | 0.38 | +0.35 | – | – | 0 |
  | `phi4-14b` (local) | 0.35 | +0.63 | – | – | 1 |

  Findings so far: (1) Size and price do not predict agreement with the friends. Within Google the cheaper model is as good as the dearer one, within OpenAI the larger one is no better, within Anthropic the larger one is better (0.59 against 0.42). (2) The best judges are as close to the friends as the friends are to each other (0.76–0.79 against 0.77); the whole-sample reliability of 0.87 allows slightly more, so no claim that they beat the humans. (3) Consistency is not agreement: Sonnet agrees with itself most (+0.94) and with the friends modestly. (4) Every judge, including the best, misses the friends' favourites: 0–1 of the friends' top 5 are in its top 5 (`or-gpt-6-luna` puts them at its ranks 6–15). The judges separate bad jokes from the rest better than they find the best ones. (5) Most models never say a joke made them laugh, so the laughed field carries little signal. (6) Reasoning tokens drive the cost: Gemini neon used ~78,000 output tokens, Sonnet ~4,200 for the same calls.

- **Cost.** All six OpenRouter judges on all three languages (English, Hungarian, German; two passes, 132 + 268 + 92 calls each) cost **$11.55** on OpenRouter's dashboard, against $11.5 estimated from the logged token counts at the configured per-token prices, so the estimates in the ladder table are reliable. Gemini neon was 64% of it ($7.35); Luna cost 8 cents. A Hungarian or German call cost about 1.8× an English one (Gemini neon: $7.35 for 360 calls against $1.27 for 132).
- **Opus and the last local judges, 2026-12-20.** `or-claude-opus-5.5` on all three languages cost about $2.85 by token counts at $4/$20 per million (English $0.50, Hungarian $1.66, German $0.69; output grew from 131 tokens a call in English to 278 in German, so the estimate of $1.9 made from Sonnet's token sizes was too low; check against the dashboard, expected total about $14.4). It is among the best judges (see below) but no better than the cheaper ones: Sonnet reaches 0.84 in German for 12 cents, Luna 0.77 for one cent. `mistral-small-24b` (492 calls, 10 minutes) has the position bias of the other non-thinking local models (40–47% of first places on the third shown joke) and is left out of the headline. The Hungarian fine-tune `qwen-hun-27b` (Hungarian only, 268 calls, about 3.5 hours; 11% of answers ran out of the output limit while thinking, 26 were retried and 2 stay unreadable) reaches 0.71, equal to the general `qwen3.8-27B` (0.72): knowing Hungarian better does not make a better judge. The last three local judges (`qwen3-30b`, `qwen3.6-35b-a3b`, `qwen3.6-27b`; 45–100 s a call) ran on another machine with `scripts/judge_queue.sh` and were merged through git; they took about 21 hours.
- **Final evaluation, 2026-12-21** (`jokes analyze judges --rounds 100` on the closed `rating.db`; 23 judges, two passes = 20 rankings per joke; all five events were closed first). The friends: English 23 friends, 90 batches (~14 rankings per joke); Hungarian 32 friends, 146 batches (~11 per joke); German 14 friends, 40 batches (~9 per joke). Reliability of the friends' own ordering (split-half, corrected to the whole sample): English 0.87, Hungarian 0.73, German 0.80; a perfect judge would therefore reach rho of about 0.93, 0.85 and 0.90. Rho is the Spearman correlation of a judge's Plackett-Luce strengths with the friends'; the tables per language (with the 90% range, rho within the friends' better half, top-5/10 overlap, self-agreement and first-place bias) come from `--markdown`. Sorted by the mean over the languages a judge was run on (`qwen-hun-27b` ran on Hungarian only):

  | Judge | English | Hungarian | German |
  |---|---|---|---|
  | `or-gemini-4-hydrogen` | 0.79 | 0.76 | 0.84 |
  | `or-gemini-4-neon` | 0.76 | 0.79 | 0.83 |
  | `or-claude-opus-5.5` | 0.72 | 0.78 | 0.83 |
  | `or-gpt-6.2-sol` | 0.70 | 0.75 | 0.82 |
  | `or-gpt-6-luna` | 0.72 | 0.74 | 0.77 |
  | `or-claude-sonnet-5.5` | 0.59 | 0.76 | 0.84 |
  | `qwen-hun-27b` (local, thinks) | – | 0.72 | – |
  | `gemma4-31b` (local, thinks) | 0.63 | 0.76 | 0.73 |
  | `qwen3.6-27b` (local, thinks) | 0.58 | 0.74 | 0.80 |
  | `gemma4-26b` (local, thinks) | 0.49 | 0.73 | 0.80 |
  | `or-claude-haiku-5.5` | 0.42 | 0.78 | 0.81 |
  | `qwen3.6-35b-a3b` (local, thinks) | 0.41 | 0.79 | 0.64 |
  | `gpt-oss-20b` (local, thinks) | 0.61 | 0.61 | 0.57 |
  | `qwen3.8-27B` (local, thinks) | 0.47 | 0.72 | 0.60 |
  | `qwen3-30b` (local, thinks) | 0.47 | 0.70 | 0.47 |
  | `qwen3-14b` (local, thinks) | 0.39 | 0.56 | 0.52 |
  | `phi4-14b` (position bias) | 0.35 | 0.31 | 0.38 |
  | `mistral-small-24b` (position bias) | 0.18 | 0.29 | 0.18 |
  | `llama3.1-8b` (local) | 0.38 | −0.03 | 0.18 |
  | `aya-expanse-32b` (position bias) | 0.09 | 0.37 | 0.00 |
  | `glm4-9b` (local) | −0.05 | 0.23 | 0.15 |
  | `olmo-3.1-32b` (position bias) | 0.14 | 0.12 | −0.12 |
  | `command-r-35b` (position bias) | −0.05 | −0.17 | −0.02 |

  Findings: (1) In Hungarian and German the best judges are within reach of the ceiling (0.76–0.79 against 0.85 in Hungarian; 0.82–0.84 against 0.90 in German), and in Hungarian they also find the friends' favourites (4 of the friends' top 5, 7–8 of the top 10; better-half rho 0.65–0.73). In English the best reach 0.79 against 0.93 and miss the top (0–1 of 5). Many Hungarian and German jokes are plainly broken, which is easy to see; the English ones are competent stock jokes, which is hard. (2) Language matters more than price or size: `or-claude-haiku-5.5` is 0.42 in English and 0.78 in Hungarian; `qwen3.6-35b-a3b` (local) is 0.41, 0.79 and 0.64; Sonnet is 0.59, 0.76 and 0.84 and costs 12 cents for English where Opus costs 50. (3) Local thinking models of 26–35B reach 0.70–0.79 in Hungarian, as good as frontier models; the Hungarian fine-tune `qwen-hun-27b` (0.72) is no better than the general `qwen3.8-27B` (0.72). (4) Non-thinking local models (phi4, llama3.1, glm4, olmo, mistral, command-r, aya) are close to useless (−0.2 to 0.4); `command-r-35b`, `aya-expanse-32b`, `mistral-small-24b`, `olmo-3.1-32b` and `phi4-14b` pick one shown position for 40–89% of their first places in at least one language: they do not read the jokes. Their numbers stay in the log but are left out of the headline. (5) Self-agreement is not quality: Sonnet agrees with itself most (+0.92 to +0.94) yet is 0.59 in English; `qwen3.6-35b-a3b` is the least self-consistent of the good Hungarian judges (+0.59). (6) The consensus of the strong judges (mean rank) did not beat the best single judge in English. (7) This section is about the judges; claims about the *writers* rest on only 3–5 jokes per model.

  **Run-to-run noise.** Judging the same batches again gives a different result. For `qwen3.8-27B` in German, three passes alone (10 rankings per joke each) give rho 0.60, 0.66 and 0.70 with the friends, and all three pooled 0.65; the jokes' strengths from any two passes correlate at 0.87–0.94, and the rankings of single batches agree at Kendall tau +0.45 to +0.53. So a single judge's rho moves by about 0.1 between runs in German (23 jokes), more than the printed 90% ranges, which only resample one run, and differences of 0.1–0.15 between judges there are not reliable (for example `qwen3.8-27B` against `qwen3.6-27b`, 0.60 against 0.80 in the tables). The tables above use two passes for every judge so that they are comparable; the third German pass of `qwen3.8-27B` is in `judgments.jsonl`, so rerunning `jokes analyze judges` pools three passes for that judge (about 0.65) and no longer matches the table for it.

- **Analysis** (`jokes analyze judges`, built; run on the closed ratings, 2026-12-21; `--markdown FILE` for the tables): per-judge Plackett-Luce strengths against the human ones, with the friends' own reliability as the ceiling; laugh rate against the human rate; judging skill against joke-writing skill; self-preference; stock against original jokes.

## Analysis (`jokes analyze`; not built yet)

- Per event: Plackett-Luce joke strengths from the rankings (`choix`), 95% intervals by bootstrapping over submissions.
- **Unequal weight of one model in a pool.** Because of `jokes move`, `qwen-hun-27b` has 10 jokes in the Hungarian pool (5 from the Hungarian prompt, 5 moved from the English prompt), twice as many as any other model. Scores are per generation, so its mean is still comparable, but its jokes also take up more of the Hungarian batches and its estimate is tighter than the others'. Say so in the paper, and report its Hungarian score both with all 10 jokes and with only the 5 from the Hungarian prompt. In the English analysis it has 0 jokes and a 100% "wrong language" rate, which belongs in the language-fidelity (multilingual robustness) section, using `generations.event` (the prompt) rather than `rate_event`.
- **Uneven lineups.** Events have different models and joke counts, and `gemma3-27b` and `gemma4-31b` are separate models (German and Dutch have only the latter). Compare across events only for shared models.
- Model scores: mean strength of its jokes (counting repeats), laugh rate, originality, failure rate (refusals), length, latency, and reasoning-token cost for the thinking models.
- **Ordinal effect**: strength and laugh rate versus joke ordinal, per model and pooled ("comedic fatigue curve").
- Extras: inter-rater agreement (Kendall's W), most divisive joke, best and worst joke per event, per-annotator taste versus consensus (anonymized as Annotator A, B, …), size-versus-funniness plot.
- Tested first on **simulated rankings** (synthetic friends with a hidden "true" funniness) to check the model recovers it.
- Output: one JSON file per report section in `results/` (`jokes.json`, `writers.json` and `judges.json` exist; see `REPORT_NOTES.md`), then figures. `jokes analyze judges` prints the judge tables; `jokes results judges` writes the same numbers, plus costs from the log, per-pass noise, the own-joke bonus, the similarity matrix, the top-5/top-10 baselines (random halves of the friends, chance) and the stock-joke comparison (jokes told by four or more models, against the ensemble of judges with mean ρ ≥ 0.6), to `results/judges.json`.

## Reveal (`jokes report`; skeleton and section 1 built)

Code: `src/jokes/results.py` computes a section into `results/<section>.json` (`jokes results jokes`, from the public ratings CSV); `src/jokes/report/` renders the files: figures (matplotlib, SVG), a Jinja HTML template and a print stylesheet, then a PDF with WeasyPrint (`jokes report`, into `build/report/`, git-ignored). The report build computes nothing, so a section can be recomputed without touching the others. Build order is one section at a time, end to end; so far only the headline section (the jokes themselves) exists.

See `REPORT_NOTES.md`: a public web report and PDF built from one HTML source (replacing the earlier idea of a separate Typst paper), with the structure, the awards, the personal summary pages, the data work and the pre-publication audit.

## Build order and status

Work happens interactively, in small steps, stopping after each for review.

1. **Generation pipeline** — done (218 replies: English, Hungarian, German, Dutch)
2. **Cleaning and review** — done
3. **Generations/jokes split and annotations file** — done
4. **Duplicates** — done by hand with `dupes` / `merge`; the LLM pass is not built
5. **Rating system**
   - 5a: rating database, friends and per-event links — done
   - 5b: batch logic, no UI
     - 5b-1: what a friend can still get (no repeats, cap, split remainders) — done
     - 5b-2: picking a batch (priority, diversity, `next_batch`) — done
     - 5b-3: submitting (ranks, laugh flags, validation, `ratings.jsonl`) — done
     - 5b-4: simulated friends, to tune the exponent and `λ` — done
   - 5c: web page
     - 5c-1: FastAPI app: token link, intro screen, batch page and submit; plain, in English — done
     - 5c-2: the ranking interaction from the chosen mock (see "Ranking page"), tested on a phone — done
     - 5c-3: texts in four languages, "How does this work?", "done" and "closed" pages (German and Dutch need a native check)
     - 5c-4: `jokes phase` and `jokes status`, then a run-through with fake friends
   - 5d: deployment — files done, not yet tried on the VM (see README, "Deployment")
6. **Rating period** (friends rate, event phase `rating`, then `closed`)
7. **Analysis**: simulated rankings first, then the real ones
8. **The report**: HTML plus a WeasyPrint PDF (replaces the Typst idea), built section by section from `results/*.json`; section 1 and the skeleton are done, see `REPORT_NOTES.md`

## Verification

- Generation: a test run prints a K-joke conversation with ordinals; killing it mid-run and re-running resumes without duplicate turns.
- Cleaning: `jokes show --raw --changed` lets the admin compare raw and cleaned text; every joke has been reviewed once.
- Rating: pytest for batching (cap, no repeats, open batch resumes), submission storage and idempotent re-submits; a manual browser test with two friend links; the closed phase blocks the page.
- Analysis: Plackett-Luce recovers the hidden ordering on simulated data.
- Report: `jokes analyze && jokes report` on simulated data produces a complete PDF before any real data exists.
