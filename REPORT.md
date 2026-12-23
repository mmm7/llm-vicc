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

Every section ends with a small box of **odd findings**, the kind of thing nobody planned to look for. They are collected in the next part as we find them, so they are not forgotten.

0. **Front matter**: title, mock-serious abstract, a "headline results" box with four or five numbers.
1. **The jokes themselves** (the headline)
   - Joke of the study; the golden top 10 and bottom 10 with text, model, language, laugh count.
   - Most divisive (largest spread of ranks between friends); "everybody laughed"; "nobody laughed".
   - Groaner index: ranked high but few laughs, and the reverse.
   - Figure: how the pool was made (raw generations, cleaned, deduplicated, rated).
2. **The models as joke tellers**
   - Leaderboard per language and overall: strength, laugh rate, share of the top 10, always with the number of jokes (most models wrote only 3–5).
   - **How the models fail**: one table, a row per model, columns Refusal, Essay or long story, Incoherent or nonsense (merged), Wrong language, and in every cell the counts as EN/HU/DE (a dash for none), next to how many jokes the model wrote in each language. Counts, not percentages: a model wrote only 5, 5 and 3 jokes. Two llama3.2-3b answers (a number puzzle and a bare "not a joke") fit none of the columns; they go in a footnote and in the totals. Plus a separate column for chattiness (how often the cleaner had to strip an intro or an explanation); that is not a failure, only a habit.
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
8. **Appendix** (A, every joke ranked with its full text, writers, laugh rate and average place, **built**; the rest still to do): all 23 judges by language and metric; all models by language; every joke ranked with text; the per-friend table by alias; the prompts verbatim; the designs; costs.

## Odd findings (collected as we go)

Each is a candidate for the box at the end of its section. All numbers below were checked against the data on 2026-12-23.

**Section 1, the jokes**
- **The Kannada winner.** The Hungarian joke of the study (the parrot that swears, by gemma4-31b) has a Kannada fragment in the middle of a Hungarian word: *tiszteletudರವಾಗಿ*. The intended word is *tisztelettudóan* ("respectfully"; confirmed by the native speaker, 2026-12-23); the model got as far as *tiszteletud-*, dropping a *t*, and the next piece came out in Kannada. The Kannada piece, ರವಾಗಿ (*-ravāgi*), is Kannada's adverb ending, doing the job of "-ly" in the slot where the sentence needed one. The text the friends saw had it, and all 10 friends who got that joke ranked it **first**. Kept in the pool unedited, on purpose. **Explained in the report** (a note after the Hungarian joke of the study; built automatically whenever a winner contains Kannada).
- **Repetition: the English pool is mostly the same jokes.** 80 usable English generations came to only **33 distinct jokes**; Hungarian 69 to 67 and German 24 to 23. In English the models converge on the same dad jokes: the scarecrow pun (*outstanding in his field*) from 11 of the 17 models, the atoms pun 10 times (8 models, two of them twice), the fake noodle from 10 models (*impasta*) from 10, the skeletons, the math book, the bicycle (*two tired*). And the English winner, the *can't opener* pun, was told by four of them independently. In Hungarian and German, with no memorised jokes to fall back on, the models made jokes up instead.
- **A model repeats itself too**: the same model told the same joke twice in one language, e.g. phi4-14b twice in both Hungarian and German (the German ghosts-can't-lie joke), command-r-35b once in Hungarian. (A third case, mistral-small-24b telling the same Dutch joke three times, is out of scope with Dutch and Czech.)

- **The bottom of the English table is deepseek-r1-32b's**: it wrote five of the nine lowest-ranked English jokes (places 25 and 27 to 30; mostly puns on a theme, e.g. *fin-ance*, *wool-come*), and none of them made a single friend laugh. Check the exact count with the final table before printing.

**Section 2, the models as joke tellers**
- **The wrong-language model.** qwen-hun-27b, the Hungarian fine-tune, was asked for English jokes and answered in Hungarian **all five times** (*Természetesen, egy rövid tréfa…*, *Szívesen! Íme egy újabb…*): it was tuned so hard for Hungarian that it forgot it could do anything else. Those five were moved to the Hungarian event and rated there. Count it as its own column in the failure table.
- **Chattiness**: from 0 of 10 replies needing cleaning (command-r-35b) to 19 of 19 (phi4-14b, eurollm-22b).
- Refusals are one model's habit: mistral-small-24b refused all five Hungarian requests (the English and German ones it told).

## The public address (vicc.50.hu)

The app serves a small landing page at `https://vicc.50.hu/`: title, two sentences, and "Rating is closed… results are coming" until `[site] report_url` is set in `config.toml`; then buttons for the report, the PDF and (with `code_url`) the code. `/report` and `/report.pdf` redirect (302) to the report on GitHub Pages, so the links stay valid if it moves; both return 404 until `report_url` is set. `/robots.txt` disallows `/e/`. The landing page stays `noindex` for now (change in `base.html` when it should be found). `docs/` holds a test page for GitHub Pages (source: branch `main`, folder `/docs`, with an empty `.nojekyll`); the build will replace it. The VM needs a deploy for any of this to show.

## Personalised page

The closed page of a friend (their own link, Hungarian, English or German) shows a quick summary for their alias: batches done, how their ranking compared with the crowd's, their laugh rate, their fastest batch, any award, the AI they are most like, and a link to the report. `jokes report` writes a small `personal.json` per alias, which is deployed to the VM like `friends.json`; the page looks the alias up through the token, so tokens never leave the VM. Dutch and Czech friends get the thank-you page and the link, without statistics. (Not yet agreed; assumed.)

## Data work before writing

| Need | Source | State |
|---|---|---|
| Golden ranking and per-friend agreement, leave-one-out | `data/human_ratings.csv` (exported from the closed `rating.db`, 2026-12-23) | golden ranking done (`results/jokes.json`); per-friend scores not built |
| Refusals and nonsense rate | exclusion reasons in `annotations.json`, `finish_reason`, empty replies, wrong language, stripped explanations and intros, share of a model's jokes in the bottom quartile | categories decided (refusal; essay or long story; incoherent or nonsense; wrong language); counts per model and language are known, the table is not built into the report yet |
| Originality (famous or not) | a labelling pass with a frontier model, cheap | not done |
| Fastest batch | `batches.assigned_at`, `submitted_at` | available |
| Judges on the friends' own batches | new judge run on the exact human batches | not done; a few dollars |
| Self-preference | judge and writer overlap in the data | not built |
| Figures | matplotlib (SVG), WeasyPrint, numpy, markdown | installed; Figure 1 built |

## Build order

1. Data audit: categorise refusals and nonsense, label originality, per-friend scores.
2. **Skeleton and contents done**: every section exists as a heading with a Lorem ipsum placeholder (the abstract and the section intros are deliberately not written yet), a generated table of contents, and `jokes report --final` as the publish check that fails while any placeholder remains.
2b. Numbers and figures, **one section at a time** (a vertical slice: `results/<section>.json`, figure, HTML, PDF), not all results first: the shape of a result depends on how it is shown. Order: section 1 and the skeleton (**done**: `jokes results jokes`, `jokes report`), then 3 (judges), then 2 (writers), then 4, 5 and 6.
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
