# The report: plan

Status: **plan only, nothing built.** Decided 2026-12-23 with the user; what is still open is at the end.
The idea: a full public report, serious in tone and playful in content: a mock scientific paper about whether language models are funny and whether they know funny when they see it. The humans' ranking is the gold standard ("golden ranking"). The data and method are in `DESIGN.md`; this file is about the write-up.

## Output

- **A web report** (the main version) on GitHub Pages, built into `docs/` by one command, `jokes report`: `index.html`, SVG figures, and `report.pdf`.
- **A PDF** from the same HTML with a print stylesheet (two columns, page numbers), so there is one source of text and numbers. This replaces the earlier idea in `DESIGN.md` of a separate Typst paper: `typst` is not in Debian's apt, and two sources would have to be kept in step.
- **Pseudonyms only.** Friends appear by animal alias (English name, as on the personal pages). No tokens, no real names, no `people.csv`.
- **Numbers come from one JSON file per section** in `results/` (`jokes.json`, `writers.json`, `judges.json`, `humans.json`, `humans_vs_ai.json`, `languages.json`), each written by its own command (`jokes results <section>`) with a small header saying what it was computed from, so the build can warn about a stale file. The judge analysis takes minutes and the writers' table seconds, so they must not depend on each other. These files hold only aliases and counts and are committed; `personal.json`, the per-friend numbers for the personal pages on the VM, is kept apart and not committed. `jokes report` only reads the files and renders them. Prose lives in Markdown templates next to it.
- **The friends' ratings are public**: `data/human_ratings.csv` (written by `jokes export-ratings`; aliases only, no tokens, no clock times, only friends who rated; English, Hungarian and German), so anyone can rerun every analysis from the repository. `jokes analyze` reads it when `data/rating.db` is absent.
- **Lots of figures and tables**; the less prominent full tables go to the **Appendix**.
- **Languages in the report: English, Hungarian, German.** Dutch and Czech are left out entirely (too little data).

## Structure

0. **Front matter**: title, mock-serious abstract, a "headline results" box with four or five numbers.
1. **The jokes themselves** (the headline)
   - Joke of the study; the golden top 10 and bottom 10 with text, model, language, laugh count.
   - Most divisive (largest spread of ranks between friends); "everybody laughed"; "nobody laughed".
   - Groaner index: ranked high but few laughs, and the reverse.
   - Figure: how the pool was made (raw generations, cleaned, deduplicated, rated).
2. **The models as joke tellers**
   - Leaderboard per language and overall: strength, laugh rate, share of the top 10, always with the number of jokes (most models wrote only 3–5).
   - **Refusals and nonsense rate**, as their own columns (see data work below).
   - Originality: famous jokes against original ones. Comedic fatigue (ordinal in the conversation). Size and thinking against funniness. GPU time per laugh. Consistency across languages.
3. **The models as judges**
   - Leaderboard: rho with the golden ranking by language, with the ceiling (`DESIGN.md`, "Final evaluation"); price and dollars per correlation point; position bias; self-agreement; run-to-run noise; language effect.
   - Self-preference. Do good writers make good judges (scatter)? Which AIs think alike (agreement matrix or tree).
4. **Human awards** (by alias; a friend needs at least **3 submitted batches** to be eligible: the lowest cap among the three languages (German friends get at most 3, English at most 4, Hungarian at most 7). That makes 22 of 23 English, 28 of 32 Hungarian and 13 of 14 German friends eligible. Three batches are 15 jokes, so the scores are for fun, not measurement)
   - **The Oracle**: agrees most with the golden ranking computed without their own ratings. **The Contrarian**: agrees least.
   - **The Speed Demon**: the single fastest batch (assigned to submitted), **no floor**, nothing else about time.
   - **Easiest to Amuse** and **Toughest Crowd**: laugh rate.
   - **Laugh-and-Bury**: pressed "made me laugh" and still ranked it last.
   - **Soulmates and Opposites**: the two friends who agree most and least, only where they share enough pairs of jokes.
   - Top 3 of each, so that the ordering looks as arbitrary as it is. Left out on purpose: Philosopher, Marathoner, night owls and early birds (time zones).
5. **Humans against AIs**
   - The AIs placed into the friends' ranking; "one Gemini = N friends" (agreement against the number of friends); the taste map of friends and AIs; which friend is most like which AI; the jokes humans loved and AIs didn't, and the reverse.
   - Needs a new run: every judge ranks the exact batches the friends saw (about 290 batches per judge in the three languages).
6. **Languages**: correlation between languages of writer strength and judge quality; reliability by language.
7. **Methods, limitations (mock), acknowledgements** by animal.
8. **Appendix**: all 23 judges by language and metric; all models by language; every joke ranked with text; the per-friend table by alias; the prompts verbatim; the designs; costs.

## The public address (vicc.50.hu)

The app serves a small landing page at `https://vicc.50.hu/`: title, two sentences, and "Rating is closed… results are coming" until `[site] report_url` is set in `config.toml`; then buttons for the report, the PDF and (with `code_url`) the code. `/report` and `/report.pdf` redirect (302) to the report on GitHub Pages, so the links stay valid if it moves; both return 404 until `report_url` is set. `/robots.txt` disallows `/e/`. The landing page stays `noindex` for now (change in `base.html` when it should be found). `docs/` holds a test page for GitHub Pages (source: branch `main`, folder `/docs`, with an empty `.nojekyll`); the build will replace it. The VM needs a deploy for any of this to show.

## Personalised page

The closed page of a friend (their own link, Hungarian, English or German) shows a quick summary for their alias: batches done, how their ranking compared with the crowd's, their laugh rate, their fastest batch, any award, the AI they are most like, and a link to the report. `jokes report` writes a small `personal.json` per alias, which is deployed to the VM like `friends.json`; the page looks the alias up through the token, so tokens never leave the VM. Dutch and Czech friends get the thank-you page and the link, without statistics. (Not yet agreed; assumed.)

## Data work before writing

| Need | Source | State |
|---|---|---|
| Golden ranking and per-friend agreement, leave-one-out | `data/human_ratings.csv` (exported from the closed `rating.db`, 2026-12-23) | analysis code exists for the golden ranking; per-friend scores not built |
| Refusals and nonsense rate | exclusion reasons in `annotations.json`, `finish_reason`, empty replies, wrong language, stripped explanations and intros, share of a model's jokes in the bottom quartile | not tabulated; the reasons need categorising first |
| Originality (famous or not) | a labelling pass with a frontier model, cheap | not done |
| Fastest batch | `batches.assigned_at`, `submitted_at` | available |
| Judges on the friends' own batches | new judge run on the exact human batches | not done; a few dollars |
| Self-preference | judge and writer overlap in the data | not built |
| Figures | matplotlib (SVG) | not installed |

## Build order

1. Data audit: categorise refusals and nonsense, label originality, per-friend scores.
2. Numbers and figures per section, in report order, into `results.json`.
3. HTML skeleton, the build, the PDF; check pages by rendering them to images.
4. The judge run on the friends' batches, then section 5.
5. Personal summaries.
6. Review, repository audit (below), publication.

## Before the repository goes public (audit of 2026-12-23)

History checked, all 81 commits, all branches:

- **Clean:** `friends.json`, `people.csv`, `rating.db`, `ratings.jsonl` and the backups were never committed. No API keys or private keys (`sk-...` in the first commit is a placeholder in the README). The only e-mail address is GitHub's no-reply one. No IP addresses.
- **Decided: the whole repository goes public** (after the points below are settled). It includes the remote branch `judge-remote`, which holds only judgments.
- **Private e-mail address (checked 2026-12-23):** no address at the private domain appears in any commit author, committer, tag or message, nor in any file in any commit, nor in the tracked files now, nor in the 26 unreachable objects left in the local repository. New commits use the GitHub no-reply address. The first name appears as a commit author name and the GitHub user name is in the remote URL; both are public on GitHub anyway.
- **Visible if public:** the domain `vicc.50.hu` (in `README.md`, `config.toml`, `scripts/vicc.conf` and `tests/test_rating.py`), the LiteLLM address `litellm.example.org` (in `config.toml`; it answers 401 without a key), and the server path `/srv/vicc/data` (in `README.md` and `scripts/deploy.sh`). Decide whether to keep them or replace them with placeholders. The data files (`generations.jsonl`, `annotations.json`, `judge_batches.json`) contain no domain names.
- **Size:** `data/judgments.jsonl` in history has versions of 50.8, 50.5 and 35.2 MB (GitHub warns at 50 MB and refuses at 100 MB). From 2026-12-23 the tracked file has no reasoning and is 24.9 MB (`jokes judge strip`; the full log is `data/judgments.full.jsonl`, ignored by git). The old large versions stay in history unless it is rewritten.
- **Untracked files that must never be added:** `EMAILEK`, `data/.people.csv.swp`, `data/judgments.jsonl.001–003`, `data/rating.db.LOCAL`. They are not in `.gitignore`; adding them there would protect against `git add -A`.
- **Not yet checked:** whether any committed file (annotations, notes, test data) mentions real names of friends. This needs a look with the people list in hand, which I have not read.

## Requirements

- apt (Debian 13), installed 2026-12-23: `fonts-dejavu fonts-noto-core fonts-noto-color-emoji fontconfig libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 poppler-utils`. Not installed: `chromium` (optional, for screenshots of the page; the PDF can be checked with `pdftoppm`).
- Python, through `uv`: `matplotlib`, `numpy`, `weasyprint`, a Markdown library.

## Decisions and open questions

- **Decided:** the report is in English only (the personal pages stay in each friend's language); the full repository goes public; awards need at least 3 batches.
- **Open:** the address where it will be published (GitHub Pages is being configured), so the personal pages can link to it; whether to keep or replace the domain names and the server path before publishing; the check for friends' real names in committed files; what to do about the size of `data/judgments.jsonl`.
