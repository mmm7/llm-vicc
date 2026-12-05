# Design: a double-blind study of LLM-generated jokes

## Goal

A fun project, and a way to learn Claude Code. A chosen set of local open-weight models (Ollama behind LiteLLM, on an RTX 3090) is asked for jokes in several languages. Friends rank the jokes in small batches without knowing which model wrote which. At the "grand reveal" (Christmas) everyone gets a PDF report written in the deadpan tone of a serious journal article.

## Concepts

- **Event**: one rating round with one language, its own prompts and its own friend links (e.g. `xmas-en`, `xmas-hu`). More languages mean more events; nothing is hard-coded to English and Hungarian.
- **Generation**: one model reply. Each model gets one multi-turn conversation per event: `first_prompt`, then `more_prompt` ("One more!") until it has told K jokes. Every generation records its **ordinal** (1st, 2nd, … joke in the conversation), which allows a "do jokes get worse as the model runs out of material?" analysis.
- **Joke**: the unit friends rate: a unique joke, which can be linked to many generations (several models, or the same model more than once). The tables are in place; merging generations into unique jokes is the next step, see "Generations and jokes".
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

- `models`: the chosen aliases (not everything installed). 16 models today (11 in round 1, 5 added in round 2); see the README for the lineup and why.
- `[litellm]`: `base_url`, `api_key_env` (key comes from the environment, never from a file), `timeout_s`.
- `[generation]`: `conversations` per (model, event) and `jokes_per_conversation` (5 today).
- `[rating]`: `batch_size = 5`, `max_share_per_friend` (default 0.5, overridable per event).
- `[events.<name>]`: `language`, `first_prompt`, `more_prompt`, and optional overrides of `models`, `conversations`, `jokes_per_conversation` and `max_share_per_friend`. `xmas-de` and `xmas-nl` use 8 models × 3 jokes (fewer raters expected). The `jokes generate` flags `-m`, `-k` and `--conversations` override all of these.

## Data and storage

- `data/generations.jsonl` (tracked in git): append-only log of every model turn: event, model, conversation id, ordinal, prompt, raw response, reasoning (separate field for thinking models), finish reason, token usage, latency, timestamp. It is the source of truth and makes generation resumable. `data/generations.test01.jsonl` is the early 5-joke test run, kept for reference.
- `data/annotations.json` (tracked in git): all manual decisions: exclusions with reasons, text edits and `rate_event` moves today; LLM-assigned kinds and duplicate groups later. Keyed by the stable generation key (`<conversation>#<ordinal>`, e.g. `xmas-hu/mistral-small-24b/0#1`), never by a database id. Formatted with sorted keys so git diffs show exactly what was decided.
- `data/jokes.db` (SQLite, tracked in git): the **catalog**: tables `generations` and `jokes`. It is disposable: `jokes clean` rebuilds it from the log + annotations, with identical ids because the log is append-only. Nothing is stored only here.
- `data/friends.json` (tracked in git, planned): who may rate, as `{"<alias>": {"xmas-en": "<token>", "xmas-hu": "<token>"}}`: one random token per friend per event. **Aliases are animals** (Otter, Badger, …), never real names, and no email addresses are stored; the admin keeps the who-is-who note privately and sends each friend their links by hand. The repo is private until the reveal; neutral aliases mean it can still be published afterwards (the tokens are dead once the events are closed), or a fresh repo can be published instead of this history.
- `data/rating.db` (SQLite, **git-ignored**, planned): the **rating data**: batches, rankings, laugh flags, and a `friends` table that is a copy of `friends.json` (loaded by `jokes friends sync`, because the web app needs fast token lookups). Rankings refer to a friend by alias. Rankings cannot be rebuilt, so they get backups, and every submission is also appended to a git-ignored `data/ratings.jsonl`. They stay out of git because the file changes on every submission and "which alias ranked what" should stay between the admin and the friend. It refers to joke ids from the catalog, and the two files can be queried together with SQLite `ATTACH`.
- **The catalog is frozen when the rating phase opens.** `jokes clean` must not renumber or delete jokes that have ratings. If the repo is public, the log also reveals which model wrote which joke, which spoils the blind test before the reveal; keep it private until then.

## Generation (`jokes generate`, done)

- One conversation per (model, event, conversation #). No system prompt, model default sampling.
- Assistant replies go back into the history with reasoning stripped (as chat templates do); the raw reply and the reasoning are still logged.
- Model-major order: each model is loaded once (switching takes up to ~15 s) and serves every event.
- Resumable: re-running replays existing turns from the log and continues. Raising `-k` extends existing conversations rather than starting new ones.

## Cleaning and review (`jokes clean / show / exclude / edit`, done)

- `jokes clean` is deterministic and mechanical: strips reasoning, chatty intros (own paragraph or same line) and outros (including trailing paragraphs that start with an emoji), explanations of the joke ("Ez a vicc…", "This joke…", and everything after), `**Joke:**` labels, "(wait for it...)" asides, leading "...", whole-line bold/italics, wrapping quotes and trailing emoji. A rule change is checked by diffing the cleaned text of all generations before and after. It writes `cleaned` text and auto-flags (`refusal`, `long`, `loop`, `short`, `empty`) into the `generations` table. Flags are hints; nothing is excluded automatically.
- `jokes show [-e event] [-m model] [--raw] [--flagged] [--changed]` for review; `jokes exclude ID… -r reason [--undo]`; `jokes edit ID --text … | --reset`; `jokes move ID… -e event [--undo]`. The ids are *generation* ids, as printed by `show` ("gen #66").
- `exclude` and `edit` write to `data/annotations.json` (by stable key) and update the DB. `jokes clean` rebuilds the DB from log + annotations, so tuning the cleaning rules never loses a manual decision. An annotation whose key matches no generation produces a warning.
- Decisions so far: the 5 Hungarian refusals from `mistral-small-24b` are excluded; `glm4-9b` joke 3 (two jokes) is edited down to the second one; essays and nonsense jokes stay in (failing to be funny is what is being measured). Refusals still count as failures in the stats.

## Generations and jokes (tables exist; `jokes` is filled in by the duplicate step)

Only 34 of the first 55 English jokes were distinct (after round 2: 80 replies → 33 unique) ("atoms" ×8, "impasta" ×7, scarecrow ×6). Rating every copy separately would waste ratings, spread them over copies of the same joke, and could put the same joke twice in one batch. So what was *said* and what gets *rated* become two tables.

**Tables**

- `generations`: one row per model reply: model, conversation, ordinal, raw text, cleaned text, flags, kind, exclusion, and a `joke_id`.
- `jokes`: one row per unique joke: event, canonical text, and the generation the text came from. This is the only thing friends rank. A group of near-duplicates *is* one joke (they are merged), so there is no separate "family" concept.

**Rules**

1. **Friends rate each unique joke once.** A joke told by five models appears once in the rating pool. A friend rates a given joke at most once, and never sees two versions of the same joke in one batch.
2. **Every model is credited for every generation.** A model's scores are computed over *its generations*, each looked up through its `joke_id`. A model that told "atoms" three times gets that joke's score three times. Each generation keeps its ordinal, so the ordinal analysis still works. Repetition within a conversation is a separate measurable thing (originality, see Analysis).
3. **Excluded generations** (refusals) have no joke; they count only in the failure statistics.

## Finding duplicates (tiers 1–2 and merging built; the Claude pass is not)

Three tiers, each catching what the previous one misses. Duplicates are only searched for within one rating pool, i.e. within one language. A generation's pool is `generations.rate_event`: the prompt's event by default, or the one set by `jokes move` (annotation `rate_event`), e.g. a good Hungarian reply to an English prompt. `event` and `language` keep the prompt's values for the analysis.

1. **Exact (code).** Normalize the text (lowercase, remove punctuation, quotes, markdown and whitespace, fold accents) and compare. This merges `mistral-small-24b`'s one-line "What do you call fake spaghetti? An impasta" with `phi4-14b`'s two-paragraph version of the same joke.
2. **Candidates (code, character n-grams).** For each pair of normalized jokes, compute the Jaccard similarity of their character 3-grams, once over the whole text and once over the last line (the punchline, so "same punchline, different setup" is found too). Pairs above a deliberately low threshold are listed, highest score first, with ids and models, by a new `jokes dupes` command. The threshold is tuned by looking at real pairs; it only decides what gets *shown*, never what gets merged. Pure Python, no new dependency. Embeddings are not needed at this dataset size.
3. **Decision (Claude in a session, then the admin).** Claude reads the candidate list plus the full set of jokes and proposes groups of identical jokes; the admin reviews every row. The merge rule: **same setup and same punchline idea = same joke**, even when the wording differs ("fake noodle" and "fake spaghetti"). A different punchline on the same premise stays separate. Decisions are accepted pairs/groups, merged with union-find.

**Canonical text.** One wording is shown to raters. Pick the plainest/shortest version and record which generation it came from, so the choice is visible and the model whose wording was picked doesn't get a hidden advantage. Every other wording stays in `generations`.

**Other LLM work in the same pass.** For each reply Claude also records its **kind** (joke / refusal / essay / nonsense) and splits replies that contain several jokes (e.g. `glm4-9b` joke 3, `gpt-oss-20b` Hungarian joke 4). Any extracted text must be a verbatim part of the raw reply (checked by code), so the LLM cannot rewrite or "fix" jokes.

**Where it is stored.** All decisions (groups, kinds, splits, exclusions, text edits) go into the tracked `data/annotations.json`, so the DB stays rebuildable. The deterministic cleaner stays the default for new generations, and `jokes dupes` can be re-run when new ones arrive.

## Rating system (web; not built yet)

- `jokes friends add [alias] -e xmas-en -e xmas-hu` creates a friend with one random token per listed event and writes `data/friends.json`; without an alias it picks an unused animal. `jokes friends sync` loads the file into `rating.db`. `jokes links [--event xmas-hu]` prints the personal URLs (`/e/<event>/<token>`) to paste into the emails. The token is the identity; no login. Per-event tokens mean a leaked link affects one event only, and closing an event disables its links.
- The page shows a batch of 5 jokes. The friend drags them from funniest to least funny, can tick an optional **"😂 actually made me laugh"** per joke (an absolute signal; rankings are only relative), and submits. Then "Another batch?" or "Done". Model names are never shown.
- **Batching** picks 5 unique jokes (see "Generations and jokes") the friend hasn't been shown:
  - *Priority* = `√(generations the joke represents) ÷ (ratings so far + 1)`, drawn by weighted random (not top-score), so jokes told by many models get proportionally more ratings (slightly: "atoms" ×8 gets ~2.8× a one-off).
  - *Diversity*: after the first pick, each candidate is multiplied by `1 ÷ (1 + λ·overlap)` (`λ ≈ 0.5`), where overlap is the number of models it shares with jokes already chosen. A soft nudge towards batches with many different models.
  - *Hard rules*: never a joke the friend has already been shown (near-duplicates are already merged into one joke, and same-model overlap is handled by the diversity nudge). Display order is shuffled at the end.
  - With fewer than 3 eligible jokes left the friend is done (a batch that small carries almost no ranking information).
  - `λ` and the exponent are tuned on simulated friends (rating spread, models per batch).
- **Per-friend cap**: `max_share_per_friend` (default 0.5) limits the share of an event's unique jokes one friend can be shown, so one enthusiastic rater doesn't dominate. At the cap: "you've done your share, thank you!". With ~40 unique jokes per event and 10–20 friends this still gives each joke roughly 5–10 ratings.
- **A batch is saved when it is assigned, not when it is submitted.** Opening the page creates a `batches` row (friend, joke ids, status `open`) in `rating.db`. Reloading, or opening the link on another device, returns the same open batch; a new batch is only created after the open one is submitted. The cap counts *assigned* jokes, so refreshing cannot be used to browse the pool. On submit the server checks that the ranking contains exactly the assigned jokes, and a batch can be submitted only once (re-posting is ignored).
- **Coming back**: links are permanent and state is server-side; friends can return later and continue with their open batch or request the next one.
- **Per-event phase** (`rating` / `closed`): `jokes phase xmas-hu closed`; a closed event shows "results revealed soon".
- **Admin view**: `jokes status` shows full progress and live standings (the admin is not blinded). An optional `/admin` page can mirror it.
- Stored per submission: friend, batch id, joke ids in ranked order, laugh flags, timestamp. Re-submitting is idempotent.

## Analysis (`jokes analyze`; not built yet)

- Per event: Plackett-Luce joke strengths from the rankings (`choix`), 95% intervals by bootstrapping over submissions.
- **Unequal weight of one model in a pool.** Because of `jokes move`, `qwen-hun-27b` has 10 jokes in the Hungarian pool (5 from the Hungarian prompt, 5 moved from the English prompt), twice as many as any other model. Scores are per generation, so its mean is still comparable, but its jokes also take up more of the Hungarian batches and its estimate is tighter than the others'. Say so in the paper, and report its Hungarian score both with all 10 jokes and with only the 5 from the Hungarian prompt. In the English analysis it has 0 jokes and a 100% "wrong language" rate, which belongs in the language-fidelity (multilingual robustness) section, using `generations.event` (the prompt) rather than `rate_event`.
- Model scores: mean strength of its jokes (counting repeats), laugh rate, originality, failure rate (refusals), length, latency, and reasoning-token cost for the thinking models.
- **Ordinal effect**: strength and laugh rate versus joke ordinal, per model and pooled ("comedic fatigue curve").
- Extras: inter-rater agreement (Kendall's W), most divisive joke, best and worst joke per event, per-annotator taste versus consensus (anonymized as Annotator A, B, …), size-versus-funniness plot.
- Tested first on **simulated rankings** (synthetic friends with a hidden "true" funniness) to check the model recovers it.
- Output: `out/results.json` and figures.

## Reveal (`jokes report`; not built yet)

- `report/paper.typ`: two-column mock journal paper: title, fictional institute, abstract, methods (prompts, hardware, Plackett-Luce, "IRB approval pending"), results with tables and figures, discussion, limitations, acknowledgements to the "annotators", references.
- Tables and figures are filled in automatically from `results.json`. The prose is drafted with Claude at reveal time from the actual results, then compiled with `typst compile` to `out/paper.pdf`.
- In English; Hungarian jokes are quoted in the original with deadpan translations.

## Build order and status

Work happens interactively, in small steps, stopping after each for review.

1. **Generation pipeline** — done
   - Scaffold, config, `jokes check`, resumable `jokes generate`
   - Full run: 11 models × 2 events × 5 jokes = 110 generations
   - Round 2: 5 more models (`command-r-35b`, `aya-expanse-32b`, `olmo-3.1-32b`, `eurollm-22b`, `qwen-hun-27b`) × 2 events × 5 jokes = 50 more, 160 in total
2. **Cleaning and review** — done
   - `clean / show / exclude / edit`, refusals excluded, findings written up in the README
3. **Generations/jokes split and annotations file** — done
   - `generations` and `jokes` tables, `db.py`, `data/annotations.json`, stable-key decisions
4. **Duplicate finding and LLM pass** — designed (see above), not built
   - `jokes dupes` (n-gram candidates), merge into unique jokes, kinds and multi-joke splits
5. **Rating system**
   - DB schema and import, friends and per-event links
   - Web page, batching with the cap, local test with fake friends, deploy behind the proxy
6. **Rating period** (friends rate, event phase `rating`, then `closed`)
7. **Analysis**: simulated rankings first, then the real ones
8. **The paper**: Typst template, then the final PDF at reveal time

## Verification

- Generation: a test run prints a K-joke conversation with ordinals; killing it mid-run and re-running resumes without duplicate turns.
- Cleaning: `jokes show --raw --changed` lets the admin compare raw and cleaned text; every joke has been reviewed once.
- Rating: pytest for batching (cap, no repeats, open batch resumes), submission storage and idempotent re-submits; a manual browser test with two friend links; the closed phase blocks the page.
- Analysis: Plackett-Luce recovers the hidden ordering on simulated data.
- Report: `jokes analyze && jokes report` on simulated data produces a complete PDF before any real data exists.
