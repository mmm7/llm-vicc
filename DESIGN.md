# Design: a double-blind study of LLM-generated jokes

## Goal

A fun project, and a way to learn Claude Code. A chosen set of local open-weight models (Ollama behind LiteLLM, on an RTX 3090) is asked for jokes in several languages. Friends rank the jokes in small batches without knowing which model wrote which. At the "grand reveal" (Christmas) everyone gets a PDF report written in the deadpan tone of a serious journal article.

## Concepts

- **Event**: one rating round with one language, its own prompts and its own friend links (e.g. `xmas-en`, `xmas-hu`). More languages mean more events; nothing is hard-coded to English and Hungarian.
- **Generation**: one model reply. Each model gets one multi-turn conversation per event: `first_prompt`, then `more_prompt` ("One more!") until it has told K jokes. Every generation records its **ordinal** (1st, 2nd, … joke in the conversation), which allows a "do jokes get worse as the model runs out of material?" analysis.
- **Joke**: the unit friends rate: a unique joke, which can be linked to many generations (several models, or the same model more than once). Today the code treats every generation as its own joke; the split is planned, see "Generations and jokes".
- **Phases**: generate → clean/review → rate (blind for friends) → close → analyze → reveal. The admin can see everything at any time. Friends see nothing about results until the reveal.

## Tech stack

| Part | Choice | Why |
|---|---|---|
| Language / tooling | Python 3.12, `uv` | One tool for Python versions, venv and locking |
| CLI | `typer` | `jokes generate / clean / show / …` |
| LLM access | `openai` client → LiteLLM `/v1` | LiteLLM is OpenAI-compatible; models are addressed by LiteLLM alias |
| Storage | JSONL log + SQLite | Raw log is append-only truth; DB is rebuildable |
| Web (rating) | FastAPI + Jinja2, plain HTML + vendored SortableJS | Small, no JS build step; drag-to-rank |
| Analysis | `choix` (Plackett-Luce), numpy/pandas, matplotlib | Combines many partial rankings into global scores |
| Report | Typst template + `results.json` + figures → PDF | Single binary, academic look, far easier than LaTeX |

The web app runs behind the user's existing public reverse proxy (the server is already reachable from the internet).

## Configuration (`config.toml`)

- `models`: the chosen aliases (not everything installed). 11 models today; see the README for the lineup and why.
- `[litellm]`: `base_url`, `api_key_env` (key comes from the environment, never from a file), `timeout_s`.
- `[generation]`: `conversations` per (model, event) and `jokes_per_conversation` (5 today).
- `[rating]`: `batch_size = 5`, `max_share_per_friend` (default 0.5, overridable per event).
- `[events.<name>]`: `language`, `first_prompt`, `more_prompt`.

## Data and storage

- `data/generations.jsonl` (tracked in git): append-only log of every model turn: event, model, conversation id, ordinal, prompt, raw response, reasoning (separate field for thinking models), finish reason, token usage, latency, timestamp. It is the source of truth and makes generation resumable. `data/generations.test01.jsonl` is the early 5-joke test run, kept for reference.
- `data/jokes.db` (SQLite, git-ignored, rebuildable): cleaned jokes, flags, friends, links, batches, rankings, laugh flags.
- `data/annotations.json` (planned, tracked in git): all manual decisions (exclusions with reasons, text edits, LLM-assigned kinds and families), so nothing the admin decided lives only in the ignored DB.

## Generation (`jokes generate`, done)

- One conversation per (model, event, conversation #). No system prompt, model default sampling.
- Assistant replies go back into the history with reasoning stripped (as chat templates do); the raw reply and the reasoning are still logged.
- Model-major order: each model is loaded once (switching takes up to ~15 s) and serves every event.
- Resumable: re-running replays existing turns from the log and continues. Raising `-k` extends existing conversations rather than starting new ones.

## Cleaning and review (`jokes clean / show / exclude / edit`, done)

- `jokes clean` is deterministic and mechanical: strips reasoning, chatty intros and outros, `**Joke:**` labels, "(wait for it...)" asides, leading "...", wrapping quotes and trailing emoji. It writes `cleaned` text and auto-flags (`refusal`, `long`, `loop`, `short`, `empty`) into the `jokes` table. Flags are hints; nothing is excluded automatically.
- `jokes show [-e event] [-m model] [--raw] [--flagged] [--changed]` for review; `jokes exclude ID… -r reason [--undo]`; `jokes edit ID --text … | --reset`.
- Manual columns (`excluded`, `override_text`) are never overwritten by a re-run of `clean`.
- Decisions so far: the 5 Hungarian refusals from `mistral-small-24b` are excluded; essays and nonsense jokes stay in (failing to be funny is what is being measured). Refusals still count as failures in the stats.

## Generations and jokes (proposed; not built yet)

Only 34 of 55 English jokes are distinct ("atoms" ×8, "impasta" ×7, scarecrow ×6). Rating every copy separately would waste ratings, spread them over copies of the same joke, and could put the same joke twice in one batch. So what was *said* and what gets *rated* become two tables.

**Tables**

- `generations` (today's `jokes` table, renamed): one row per model reply: model, conversation, ordinal, raw text, cleaned text, flags, kind, exclusion, and a `joke_id`.
- `jokes`: one row per unique joke: event, canonical text, the family it belongs to. This is the only thing friends rank.

**Rules**

1. **Friends rate each unique joke once.** A joke told by five models appears once in the rating pool. A friend rates a given joke at most once, and never sees two versions of the same joke in one batch.
2. **Every model is credited for every generation.** A model's scores are computed over *its generations*, each looked up through its `joke_id`. A model that told "atoms" three times gets that joke's score three times. Each generation keeps its ordinal, so the ordinal analysis still works. Repetition within a conversation is a separate measurable thing (originality, see Analysis).
3. **Excluded generations** (refusals) have no joke; they count only in the failure statistics.

## Finding duplicates (proposed; not built yet)

Three tiers, each catching what the previous one misses. Duplicates are only searched for within one event, i.e. within one language.

1. **Exact (code).** Normalize the text (lowercase, remove punctuation, quotes, markdown and whitespace, fold accents) and compare. This merges `mistral-small-24b`'s one-line "What do you call fake spaghetti? An impasta" with `phi4-14b`'s two-paragraph version of the same joke.
2. **Candidates (code, character n-grams).** For each pair of normalized jokes, compute the Jaccard similarity of their character 3-grams, once over the whole text and once over the last line (the punchline, so "same punchline, different setup" is found too). Pairs above a deliberately low threshold are listed, highest score first, with ids and models, by a new `jokes dupes` command. The threshold is tuned by looking at real pairs; it only decides what gets *shown*, never what gets merged. Pure Python, no new dependency. Embeddings are not needed at this dataset size.
3. **Decision (Claude in a session, then the admin).** Claude reads the candidate list plus the full set of jokes and proposes families; the admin reviews every row. The merge rule: **same setup and same punchline idea = same joke**, even when the wording differs ("fake noodle" and "fake spaghetti"). A different punchline on the same premise stays separate. Decisions are accepted pairs/groups, merged with union-find.

**Canonical text.** One wording is shown to raters. Pick the plainest/shortest version and record which generation it came from, so the choice is visible and the model whose wording was picked doesn't get a hidden advantage. Every other wording stays in `generations`.

**Other LLM work in the same pass.** For each reply Claude also records its **kind** (joke / refusal / essay / nonsense) and splits replies that contain several jokes (e.g. `glm4-9b` joke 3, `gpt-oss-20b` Hungarian joke 4). Any extracted text must be a verbatim part of the raw reply (checked by code), so the LLM cannot rewrite or "fix" jokes.

**Where it is stored.** All decisions (families, kinds, splits, exclusions, text edits) go into the tracked `data/annotations.json`, so nothing lives only in the ignored DB. The deterministic cleaner stays the default for new generations, and `jokes dupes` can be re-run when new ones arrive.

## Rating system (web; not built yet)

- `jokes friends add "Name"`, `jokes links --event xmas-hu` print one personal URL per friend per event: `/e/<event>/<token>`. The token is the identity; no login.
- The page shows a batch of 5 jokes. The friend drags them from funniest to least funny, can tick an optional **"😂 actually made me laugh"** per joke (an absolute signal; rankings are only relative), and submits. Then "Another batch?" or "Done". Model names are never shown.
- **Batching** picks 5 unique jokes (see "Generations and jokes") the friend hasn't been shown:
  - *Priority* = `√(generations the joke represents) ÷ (ratings so far + 1)`, drawn by weighted random (not top-score), so jokes told by many models get proportionally more ratings (slightly: "atoms" ×8 gets ~2.8× a one-off).
  - *Diversity*: after the first pick, each candidate is multiplied by `1 ÷ (1 + λ·overlap)` (`λ ≈ 0.5`), where overlap is the number of models it shares with jokes already chosen. A soft nudge towards batches with many different models.
  - *Hard rules*: never two jokes of one family in a batch; never a joke the friend has already been shown. Display order is shuffled at the end.
  - With fewer than 3 eligible jokes left the friend is done (a batch that small carries almost no ranking information).
  - `λ` and the exponent are tuned on simulated friends (rating spread, models per batch).
- **Per-friend cap**: `max_share_per_friend` (default 0.5) limits the share of an event's unique jokes one friend can be shown, so one enthusiastic rater doesn't dominate. At the cap: "you've done your share, thank you!". With ~40 unique jokes per event and 10–20 friends this still gives each joke roughly 5–10 ratings.
- **A batch is saved when it is assigned, not when it is submitted.** Opening the page creates a `batches` row (friend, joke ids, status `open`) in the DB. Reloading, or opening the link on another device, returns the same open batch; a new batch is only created after the open one is submitted. The cap counts *assigned* jokes, so refreshing cannot be used to browse the pool. On submit the server checks that the ranking contains exactly the assigned jokes, and a batch can be submitted only once (re-posting is ignored).
- **Coming back**: links are permanent and state is server-side; friends can return later and continue with their open batch or request the next one.
- **Per-event phase** (`rating` / `closed`): `jokes phase xmas-hu closed`; a closed event shows "results revealed soon".
- **Admin view**: `jokes status` shows full progress and live standings (the admin is not blinded). An optional `/admin` page can mirror it.
- Stored per submission: friend, batch id, joke ids in ranked order, laugh flags, timestamp. Re-submitting is idempotent.

## Analysis (`jokes analyze`; not built yet)

- Per event: Plackett-Luce joke strengths from the rankings (`choix`), 95% intervals by bootstrapping over submissions.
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
2. **Cleaning and review** — done
   - `clean / show / exclude / edit`, refusals excluded, findings written up in the README
3. **Generations/jokes split, duplicate finding, LLM pass and annotations file** — designed (see above), not built
4. **Rating system**
   - DB schema and import, friends and per-event links
   - Web page, batching with the cap, local test with fake friends, deploy behind the proxy
5. **Rating period** (friends rate, event phase `rating`, then `closed`)
6. **Analysis**: simulated rankings first, then the real ones
7. **The paper**: Typst template, then the final PDF at reveal time

## Verification

- Generation: a test run prints a K-joke conversation with ordinals; killing it mid-run and re-running resumes without duplicate turns.
- Cleaning: `jokes show --raw --changed` lets the admin compare raw and cleaned text; every joke has been reviewed once.
- Rating: pytest for batching (cap, no repeats, no same-family pairs, open batch resumes), submission storage and idempotent re-submits; a manual browser test with two friend links; the closed phase blocks the page.
- Analysis: Plackett-Luce recovers the hidden ordering on simulated data.
- Report: `jokes analyze && jokes report` on simulated data produces a complete PDF before any real data exists.
