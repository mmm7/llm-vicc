# LLM Joke Study

A double-blind study of jokes told by local open-weight LLMs. The models are served by Ollama behind LiteLLM. Friends ranked the jokes in batches of five without knowing which model wrote what, and 23 LLMs (local ones and frontier models through OpenRouter) were then asked to do the same. The results are a very serious-looking report, as a web page and a PDF.

**Status (December 2026):** the 2026 study is done. Rating is closed and the report is built (see "The report").

The pipeline, in order: `generate` (the models tell jokes) → `clean` and review (replies become a pool of jokes) → `serve` (friends rank them on the rating site) → `judge` (LLMs rank the same batches) → `results` (one numbers file per report section) → `report` (web page and PDF).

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

3. Edit `config.toml`: set the models and the events. The `base_url` in the repository is a placeholder: put the real address in the environment (or in `config.toml` locally, uncommitted). If your LiteLLM needs a key:

   ```sh
   export LITELLM_BASE_URL=https://your-litellm.example/v1
   export LITELLM_API_KEY=sk-...
   ```

4. Check the connection and see which models LiteLLM serves:

   ```sh
   uv run jokes check
   ```

## Usage

### Generate

```sh
uv run jokes generate                                     # everything still missing, per config.toml
uv run jokes generate -m llama3.1-8b -e xmas-en -k 2      # small test: one model, one event, 2 jokes
```

- Each event uses the global `models`, `conversations` and `jokes_per_conversation` unless its `[events.<name>]` section overrides them. `jokes check` shows each event's size.
- `-m` and `-e` can be repeated. `-m`, `-k` and `--conversations` override the config for every selected event, so `-m X` without `-e` runs X in all events.
- Resumable: conversations continue from their last logged reply, and a higher `-k` extends them.
- Replies are appended to `data/generations.jsonl`, test runs included. Commit first if you may want to roll back.
- A model listed by `jokes check` can still be missing on the Ollama side; the run reports the error and carries on.

### Clean and review

```sh
uv run jokes clean                       # rebuild data/jokes.db from the log + annotations.json
uv run jokes show -e xmas-hu             # also: -m MODEL, --raw, --flagged, --changed
uv run jokes exclude 67 68 -r "refusal"  # keep out of the rating pool (--undo)
uv run jokes edit 93 --text "..."        # replace a text by hand (--reset)
uv run jokes move 921 922 -e xmas-hu     # rate in another event's pool (--undo)
```

These commands take *generation* ids, as printed by `show`.

- `clean` is mechanical. It strips reasoning, chatty intros and outros, explanations of the joke, labels such as `**Joke:**` / `**Witz:**`, asides, markdown bold/italics, wrapping quotes and trailing emoji (rules for English, Hungarian, German, Dutch and Czech).
- It never decides whether something is a joke. `exclude`, `edit` and `move` do; they are saved in `data/annotations.json` by stable key and survive rebuilds.
- After changing a rule in `clean.py`, diff the `cleaned` column before and after (copy `data/jokes.db` first), so that good texts don't change.
- Flags (`refusal`, `long`, `loop`, `short`, `empty`) are hints only.
- `move` is for a good answer in the "wrong" language. The generation keeps its own `event` and `language`; only its rating pool (`rate_event`) changes.

### Merge duplicates

```sh
uv run jokes dupes -e xmas-en -t 0.25    # near-duplicate candidates, best first (default 0.35)
uv run jokes merge 15 57                 # same joke; the first one's wording is kept (--undo)
```

Identical texts merge automatically. `dupes` and `merge` take *joke* ids.

**Ids:** a generation's id is its line number in `generations.jsonl`; a joke's id is the lowest generation id among its members. Both survive rebuilds. A merge keeps the lower number (the first id given still decides the wording); excluding or moving a joke's lowest member changes only that joke's id. Removing lines from the log (rolling back a test run) frees their numbers for reuse.

### Raters

```sh
uv run jokes friends add -e xmas-hu -e xmas-en   # new friend, random animal alias
uv run jokes friends add Otter -e xmas-de        # another event for Otter; old links keep working
uv run jokes friends remove Otter [-e xmas-de]   # drop a friend (or only some links); ratings already made stay
uv run jokes friends sync                        # activate (also revokes entries removed from the file)
uv run jokes links -e xmas-de                    # personal URLs; set [rating] public_url first
```

**Who is who.** Keep real names in `data/people.csv`: git-ignored, never deployed, so keep a private copy. One row per friend:

```csv
name,languages,alias,note
Anna K.,hu en,,
Hans,de,,
```

The header must be exactly these columns (`alias` left empty; the import fills it in and stops if the column is missing). `languages` lists every language they can rate, main one first (a `;`-separated file from Excel works too). Then:

```sh
uv run jokes friends import              # data/people.csv: gives each row an animal (written back) and a link per language
uv run jokes friends sync                # activate
uv run jokes links --csv data/people.csv             # per person: name, alias, a link per language
uv run jokes links --csv data/people.csv --message   # a greeting per person in their main language
uv run jokes links --csv data/people.csv -a fox      # just one
```

The import is all or nothing (it lists every problem in the file first), can be repeated safely (aliases and links never change) and never removes anybody: use `jokes friends remove` and delete the row. Someone who speaks two languages gets two links and the greeting says one is enough. The greetings are in `people.py`; edit them freely.

`uv run jokes phase xmas-en closed` (or `open`; no arguments lists all) closes an event: its links show a closing page and take no more rankings. It is stored in `rating.db`, so on the VM `docker exec vicc jokes phase xmas-en closed` works at once. A friend who has rated everything they will get sees a "done" page.

`uv run jokes simulate [--casual] [--lambda X] [--exponent X]` runs fake friends over the real catalog to check how ratings spread; it writes nothing.

### Rating page

```sh
uv run jokes serve                    # http://127.0.0.1:8000
uv run jokes serve --host 0.0.0.0     # reachable from a phone on the same network
```

All texts a friend sees are in `src/jokes/texts.py`, one dictionary per language (a test checks they have the same keys); the page uses the event's language. `/` is a public page that says what the study is and links to the results once `report_url` is set in `config.toml`; `/healthz` is for the container. Open a path printed by `jokes links` on that address. When an event is closed, the friend's page shows the report buttons and, if `data/personal.json` exists (`jokes results personal`), their own summary. Ratings made while testing are real rows in `data/rating.db`: delete it and `data/ratings.jsonl` before sending out links.

## Deployment

`vicc.50.hu`: an outer Apache terminates TLS and forwards to the VM's Apache (`scripts/vicc.conf`), which proxies to a container on `127.0.0.1:8544`.

- **The image holds code only** (`Dockerfile`, `.dockerignore`). Nothing from `data/` goes in, because the catalog names the model behind every joke and `friends.json` holds everybody's personal link. The image can therefore be moved without worry, but the study data must not.
- **The VM's data directory** (whatever you pass as `DATA_DIR` to the deploy script; mounted at `/data`) holds `jokes.db` (read-only catalog), `config.toml`, `friends.json`, and what the site writes: `rating.db`, `ratings.jsonl`, `backups/`. `generations.jsonl` and `annotations.json` stay on your machine.
- `JOKES_DATA_DIR` and `JOKES_CONFIG` point the code at it.
- On start the container runs `jokes friends sync` (so adding or revoking a friend means: edit `friends.json`, run the deploy script) and then `jokes serve`.

```sh
scripts/deploy.sh <ssh-host>   # build, copy image + catalog + friends + config, restart, health check
```

It uses `docker save | ssh ... docker load`, so no registry is involved. `rating.db` and `ratings.jsonl` are never overwritten. A new image is tagged with the commit, and the previous one stays on the VM for rollback (`docker run` it with the old tag).

On the VM, once:

```sh
sudo a2enmod proxy proxy_http headers   # and put scripts/vicc.conf in sites-available
sudo systemctl reload apache2
docker exec vicc jokes backup           # try it; then add to cron, e.g. hourly
```

`jokes backup` copies `rating.db` and `ratings.jsonl` to `backups/` (all are kept; `--keep N` keeps only the newest N). Pull them off the VM now and then, e.g. `rsync -a <host>:<data dir>/backups/ ~/vicc-backups/`; a backup on the same disk only protects against mistakes. The access logs of both Apaches contain the personal links.

## Operating the live site

Everything below runs on the VM, inside the container, against the live data. Setup and deployment are above.

### Day to day

```sh
docker exec vicc jokes status                 # per event: friends, batches, rankings per joke, laughs
docker exec vicc jokes status -e xmas-hu --jokes   # also every joke, fewest rankings first
docker exec vicc jokes status --brief         # no per-friend table
docker exec vicc jokes phase                  # which events are open or closed
docker exec vicc jokes phase xmas-nl closed   # close one (open reopens); effective at once
docker exec vicc jokes backup                 # also what cron runs
docker logs --tail 50 vicc                    # startup (friend sync) and errors; requests are not logged
```

`status` is read-only and safe at any time. A friend's state is one of: `not started`, `rating` (has an open batch), `paused` (more to rate, no open batch), `done` (nothing more to give them, as the site decides it) or `revoked` (batches exist, but the link was removed). `seen` counts the jokes assigned to them, including an open batch, and `share` is that as a part of the pool, which is what the cap compares. "Fewer than 3" counts jokes with fewer than 3 submitted rankings.

### Checklist before the links go out

Done once for the 2026 study (the rating is closed); kept as a checklist for a rerun. In this order:

1. **Last look at the jokes.** Review the jokes in all four events (`jokes show`, `jokes dupes`), including native-speaker comments. Fix, then `uv run jokes clean`, run the tests and commit. Once friends are rating, avoid changes.
2. **Test the deployment end to end with a throwaway friend** (`jokes friends add -e xmas-en`, `scripts/deploy.sh <host>`, open the link on a phone, rank a batch, submit, reload).
3. **Real friends only in `friends.json`.** Remove the test aliases with `jokes friends remove` (tokens of existing aliases never change, so remove and re-add one to get a new link). Fill `data/people.csv`, run `jokes friends import` and `jokes friends sync`, then `uv run jokes links --csv data/people.csv --message` and check each link is short and uses `https://vicc.50.hu`.
4. **Wipe the test ratings:** `scripts/reset-ratings.sh <host>` shows what would go, asks you to type the host name, then deletes batches, `ratings.jsonl` and `backups/` on the VM. It refuses if anybody except the test friends (`TEST_ALIASES`, default Otter) has a batch, so it cannot wipe real ratings. Locally: `uv run jokes reset-ratings -a Otter --yes`.
5. **Deploy** (`scripts/deploy.sh <host>`) and check `https://vicc.50.hu/healthz`.
6. **Check the VM is clean:** `docker exec vicc python -c "import sqlite3; c=sqlite3.connect('/data/rating.db'); print([c.execute(f'select count(*) from {t}').fetchone()[0] for t in ('friends','batches','batch_jokes')])"` should print your number of links and `0, 0`.
7. **Set up backups** (hourly cron `docker exec vicc jokes backup`) and make sure you can copy `backups/` off the VM.
8. **Tell the friends** how it works and that the links are personal. Keep the repository private until the reveal.

## LLM judges

```sh
uv run jokes judge design -k 20                       # once: the batches every judge sees (en, hu, de)
uv run jokes judge design --add-k 10                  # later: more batches; what is judged stays valid
uv run jokes judge run -m llama3.1-8b -e xmas-en --limit 20     # small pilot
uv run jokes judge run -m MODEL --workers 8 --limit 500        # an API model with a spending cap
uv run jokes judge friends-design  # write the friends' own batches as a design (data/judge_batches_friends.json)
uv run jokes judge run -m MODEL --design data/judge_batches_friends.json --log data/judgments_friends_api.jsonl   # the judges on the friends' batches (one log per running process)
uv run jokes judge status                             # progress, unreadable answers, laugh rate, position bias
uv run jokes judge strip                              # data/judgments.full.jsonl (with reasoning, not in git) -> data/judgments.jsonl (committed)
uv run jokes analyze judges --markdown out.md          # do the judges agree with the friends? (reads data/rating.db, or the public data/human_ratings.csv)
```

A judge sees only the joke texts. The results go to `data/judgments.jsonl`, never to `rating.db`. See `DESIGN.md`, "LLM judges".

### Running judges on another machine

The models stay on the GPU server behind LiteLLM; another machine only needs to drive them. Nothing private is needed there: the design, the judgments and the published ratings (`data/human_ratings.csv`) are in git; `rating.db`, `people.csv` and `friends.json` are not.

```sh
git clone <repo> && cd <repo> && git checkout -b judge-remote       # or: git pull
uv sync
export LITELLM_API_KEY=...                                          # the same key as on the main machine
uv run jokes check                                                  # must list the models you are about to run
nohup scripts/judge_queue.sh MODEL1 MODEL2 > /dev/null 2>&1 &       # one model after the other; tail -f data/judge_queue.log
git add data/judgments.jsonl && git commit -m "More judgments" && git push -u origin judge-remote
```

Back on the main machine: `git fetch && git merge --ff-only origin/judge-remote`. It only works if nobody appends to `data/judgments.jsonl` on the main machine meanwhile, so don't run judges on both at once. The queue resumes from the log, stops with `kill $(cat data/judge_queue.pid)` or `touch data/judge_queue.stop` (after the current model), and gives up on a model after six failed tries.

## The report

The public report (a web page and a PDF from one HTML source) is built from small result files, one per section. What it contains, what is still open and which text is static: `REPORT_NOTES.md`.

```sh
uv run jokes export-ratings        # data/rating.db -> data/human_ratings.csv (aliases only, no tokens, no clock times; committed)
uv run jokes results jokes         # section 1: golden ranking, top and bottom lists -> results/jokes.json (reads the public CSV only)
uv run jokes results writers       # section 2: how each model failed, and how the friends ranked its jokes -> results/writers.json (seconds; needs results/jokes.json, data/jokes.db and data/generations.jsonl)
uv run jokes results judges        # section 3: every judge against the friends, costs, noise, self-preference, similarity -> results/judges.json (about 8 minutes; reads the CSV and the judgment log)
uv run jokes results humans-vs-ai  # section 4: judges against the friends on the friends' own batches (about 35 s) -> results/humans_vs_ai.json; needs data/judge_batches_friends.json and the two data/judgments_friends_*.jsonl logs
uv run jokes results awards        # section 5: the awards, from data/human_ratings.csv alone -> results/awards.json
uv run jokes results personal      # the closing pages: data/personal.json, one summary per friend and language (private, git-ignored; needs results/awards.json and the two data/judgments_friends_*.jsonl logs; seconds)
uv run jokes results languages     # section 6: the languages side by side -> results/languages.json (needs jokes.json, writers.json, judges.json)
uv run jokes report                # results/*.json -> build/report/ (index.html, figures/, report.css, report.pdf); computes nothing
uv run jokes report --no-pdf       # the same without the PDF
uv run jokes report --final        # refuses to build while any section is still a placeholder (use before publishing)
```

- `results/<section>.json` files start with a `meta` header (the section, the date, and a short hash of each input file), so a stale file can be spotted. They hold aliases and counts only and are committed. Files: `jokes`, `writers`, `judges` (it also holds the top-5/top-10 baselines, from random halves of the friends and from chance, and the comparison of jokes that many models told with how the good judges rank them), `humans_vs_ai`, `awards`, `languages`.
- The article's skeleton is `SECTIONS` in `report/build.py` (reading order, id, title, motto, verdict). A section whose template or results file is missing prints a Lorem ipsum placeholder. The contents list is generated from it: a sticky list on the left of wide screens (the section being read is highlighted by a few lines of optional script), a plain list under the headline box on narrow ones, and a contents list with page numbers in the PDF.
- Look of the report: every quoted joke has a thin side-bar in its language's colour (English blue, Hungarian orange, German aqua; one definition, `COLOURS` in `report/figures.py`, shared by the figures and the page). Appendix A lists every joke in the friends' order with its full text; Appendix B lists every judge in detail (one table per language, plus cost, time and own-joke bonus); Appendix C lists every model as a joke teller; Appendix D shows examples of refusals, essays and nonsense (chosen and translated by hand in `FAILURE_EXAMPLES` in `report/build.py`, the texts from `failure_examples` in `results/writers.json`); Appendix E is the first Hungarian joke with the model's reasoning. Figures are numbered automatically in the order they appear. Appendices have no finding boxes. In the PDF, every link to another site also gets its address as a footnote (`_print_footnotes` in `report/build.py`); the web page is left as it is.
- `build/` is git-ignored. The published copy goes to `docs/` (GitHub Pages, branch `main`, folder `/docs`); `docs/` holds a placeholder test page until the real report is copied there.
- The PDF needs WeasyPrint's system libraries and fonts (`libpango-1.0-0`, `libpangoft2-1.0-0`, `libharfbuzz-subset0`, `fontconfig`, `fonts-dejavu`, `fonts-noto-core`, `fonts-noto-color-emoji`; `poppler-utils` to look at the pages with `pdftoppm`). Python: `matplotlib`, `numpy`, `weasyprint`, `markdown` (in `pyproject.toml`). The report shows OpenRouter judges without their `or-` prefix; the results files keep it.
- Code: `src/jokes/results.py` (the numbers), `src/jokes/report/` (`figures.py`, `build.py`, the template `report.html.j2` and `report.css`). Tests: `tests/test_results.py`.

## Pool sizes

The report covers English, Hungarian and German; Dutch and Czech were run with a handful of friends and are left out.

| Event | Replies | Rateable | Unique jokes |
|---|---|---|---|
| `xmas-en` | 85 | 80 | 33 |
| `xmas-hu` | 85 + 5 moved in | 69 | 67 |
| `xmas-de` | 24 | 24 | 23 |
| `xmas-nl` | 24 | 23 | 21 |
| `xmas-cs` | 28 | 27 | 26 |

(`xmas-en`'s 5 non-rateable replies are the ones moved to `xmas-hu`.)

## Models

`config.toml` uses LiteLLM aliases, not Ollama names.

| Model | Maker | Events | Notes |
|---|---|---|---|
| `qwen3.8-27B` | Alibaba (Qwen) | all | thinks first |
| `gpt-oss-20b` | OpenAI | all | thinks first |
| `gemma3-27b` | Google | en, hu | no longer served |
| `gemma4-31b` | Google | all | thinks first |
| `deepseek-r1-32b` | DeepSeek | en, hu, cs | thinks first; slow; Qwen-based distill |
| `llama3.1-8b` | Meta | all | |
| `llama3.2-3b` | Meta | en, hu, cs | the underdog |
| `mistral-small-24b` | Mistral AI | all | |
| `phi4-14b` | Microsoft | all | |
| `olmo2-13b` | Ai2 | en, hu | English-centric |
| `olmo-3.1-32b` | Ai2 | en, hu | instruct variant; English-centric |
| `glm4-9b` | Zhipu AI | en, hu | |
| `command-r7b` | Cohere | en, hu | no longer served |
| `command-r-35b` | Cohere | en, hu | |
| `aya-expanse-32b` | Cohere | all | multilingual; Hungarian not among its languages |
| `eurollm-22b` | EuroLLM consortium | all | EU languages; community GGUF |
| `qwen-hun-27b` | csabeszkukesz (community) | en, hu | Hungarian fine-tune of Qwen; thinks first |

English and Hungarian have 5 jokes per model. German and Dutch have 3 jokes from 8 models, and Czech 3 jokes from 10, because fewer raters were expected. Weak and small models were kept in on purpose, for the size figure (Section 2) and the language comparison (Section 6). Maker names are the ones the report uses (`MAKERS` in `report/build.py`). Generic aliases (`chat-default`, …) are avoided because they hide the model.

## Data

All tracked in git unless noted. The tokens and the real names are git-ignored, so the repository can be made public (see the open items in `REPORT_NOTES.md` first).

- `data/generations.jsonl`: append-only log of every reply.
- `data/annotations.json`: manual decisions (exclusions, edits, moves, merge groups).
- `data/human_ratings.csv`: the friends' rankings, aliases only (public; the report is built from it).
- `data/judgments.jsonl`: the judges' answers without their reasoning (the full log, `judgments.full.jsonl`, is git-ignored); `data/judge_batches*.json`: the batches they judged.
- `results/*.json`: the numbers behind each report section.
- `data/jokes.db`: catalog (`generations`, `jokes`), rebuilt by `jokes clean`.
- `data/friends.json` (git-ignored, **keep a private copy**): animal aliases and their link tokens, i.e. everybody's credentials. It is copied to the VM by the deploy script, and every `rating.db` backup holds the same tokens in its `friends` table.
- `data/people.csv` (git-ignored, **keep a private copy**): the only record of who is which animal.
- `data/rating.db` (git-ignored, cannot be rebuilt, **back it up**): friends, batches, rankings. Each submission is also appended to the git-ignored `data/ratings.jsonl`.

See `DESIGN.md` for how it works and `REPORT_NOTES.md` for the state of the report.
