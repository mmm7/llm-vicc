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
   - **How the models fail**: one table, a row per model, columns Refusal, Essay or long story, Incoherent or nonsense (merged), Wrong language, and in every cell the counts as EN/HU/DE (a dash for none), next to how many jokes the model wrote in each language. Counts, not percentages: a model wrote only 5, 5 and 3 jokes. One llama3.2-3b answer in the three report languages (a number puzzle) fits none of the columns; it goes in a footnote and in the totals (a second one, a bare "not a joke", was in Dutch or Czech). Plus a separate column for chattiness (how often the cleaner had to strip an intro or an explanation); that is not a failure, only a habit.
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
5. ~~**Humans against AIs**~~ (dropped as a section; its useful part is in section 3)
   - The AIs placed into the friends' ranking; "one Gemini = N friends" (agreement against the number of friends); the taste map of friends and AIs; which friend is most like which AI; the jokes humans loved and AIs didn't, and the reverse.
   - Needs a new run: every judge ranks the exact batches the friends saw (about 290 batches per judge in the three languages).
6. **Languages**: correlation between languages of writer strength and judge quality; reliability by language.
7. **Methods, limitations (mock), acknowledgements** by animal. **Thanks to include (user, 2026-12-24): an unnamed friend who predicted that gemma would be better in Hungarian** (it was: gemma4-31b leads Hungarian by 2.2 standard deviations). Do not name the friend.
   - **Mottos** (an italic line under each section heading; `motto` in `SECTIONS` in `report/build.py`; the user wants them funny and random, so change freely): 1 "The jokes write themselves." (user); 2 "Tell me you're a language model without telling me you're a language model." (user; replaced "I'm sorry, Dave. I'm afraid I can't do that."); 3 "Model versus model, every round a little higher." (user); 4 "Thank you, thank you. I'd like to thank the other four jokes in my batch."; 5 "Why did the Kannada letters cross the Hungarian word? To get to the other suffix."; 6 "No friends were harmed in the making of this report. Several were bored."; Appendix D "In the beginning there was silence and darkness." (user).
   - **Appendix D, "How it all started"**: the first Hungarian joke with the model's full reasoning, verbatim from the user's `original.txt` (kept as `data/original_hungarian_joke.txt`; the report reads that file). The model was gpt-oss-20b, on 23 November 2026 at 00:08 (user, 2026-12-24); the same model is one of the writers and judges of the study.
8. **Appendix** (A, every joke ranked with its full text, writers, laugh rate and average place, **built**; B, every judge in detail, **built**: per language rho with its range, better-half rho, top-5 and top-10 overlap, laugh correlation, self-agreement, per-pass rho and favourite slot, then one table of cost, tokens, time and own-joke bonus; the rest still to do): all models by language; every joke ranked with text; the per-friend table by alias; the prompts verbatim; the designs; costs.

## How the findings are shown (decided 2026-12-24)

- **"At a glance"** (a page after the abstract): two lists, "What we found" and "What we did not expect", one line each with a link to the box. Findings do not map one to one onto sections: each has a *home* section (where its box sits) and a "see also" line.
- **Boxes** under each section's motto hold the longer explanation (blue edge for findings, orange for odd ones).
- All of it is generated from the results files by `src/jokes/report/findings.py` (`build(ctx)`); a finding whose data is missing is left out. To change the list or the wording, edit that file.
- Currently 5 findings (friends' ranking solid; gemma stands apart in Hungarian; GPU cost of a laugh; best judges close to the friends; humour does not travel but taste does) and 7 odd ones (Kannada winner; 80 jokes are 33; language training did not help; qwen3.8 worse than qwen3.6; machines agree with each other; laugh tick = rank first; the original joke). Candidates left out: mistral refusing all Hungarian requests, size and thinking (folded into gemma), top-5 is low in English, deepseek-r1's jokes.

## Odd findings (collected as we go)

Each is a candidate for the box at the end of its section. All numbers below were checked against the data on 2026-12-23.

**Section 1, the jokes**
- **The Kannada winner.** The Hungarian joke of the study (the parrot that swears, by gemma4-31b) has a Kannada fragment in the middle of a Hungarian word: *tiszteletudರವಾಗಿ*. The intended word is *tisztelettudóan* ("respectfully"; confirmed by the native speaker, 2026-12-23); the model got as far as *tiszteletud-*, dropping a *t*, and the next piece came out in Kannada. The Kannada piece, ರವಾಗಿ (*-ravāgi*), is Kannada's adverb ending, doing the job of "-ly" in the slot where the sentence needed one. The text the friends saw had it, and all 10 friends who got that joke ranked it **first**. Kept in the pool unedited, on purpose. **Explained in the report** (a note after the Hungarian joke of the study; built automatically whenever a winner contains Kannada).
- **Repetition: the English pool is mostly the same jokes.** 80 usable English generations came to only **33 distinct jokes**; Hungarian 69 to 67 and German 24 to 23. In English the models converge on the same dad jokes: the scarecrow pun (*outstanding in his field*) from 11 of the 17 models, the atoms pun 10 times (8 models, two of them twice), the fake noodle from 10 models (*impasta*) from 10, the skeletons, the math book, the bicycle (*two tired*). And the English winner, the *can't opener* pun, was told by four of them independently. In Hungarian and German, with no memorised jokes to fall back on, the models made jokes up instead.
- **A model repeats itself too**: five cases, three models: phi4-14b told the same joke twice in each of English (the atoms pun), Hungarian and German (the ghosts-can't-lie joke), command-r7b once in English (the atoms pun), command-r-35b once in Hungarian. In Hungarian and German no joke was told by two models. Now in the report (section 2, "The same joke again"; `repeats` in `results/writers.json`: 80 English replies, 33 jokes, 8 told by four or more models make 65% of the replies). (A third case, mistral-small-24b telling the same Dutch joke three times, is out of scope with Dutch and Czech.)

- **The bottom of the English table is deepseek-r1-32b's**: it wrote five of the nine lowest-ranked English jokes (places 25 and 27 to 30; mostly puns on a theme, e.g. *fin-ance*, *wool-come*), and none of them made a single friend laugh. Check the exact count with the final table before printing.

**Section 3, the models as judges** (numbers from `results/judges.json`, checked 2026-12-23)
- **The machines agree with each other more than with us.** The 12 judges closest to the friends agree with each other at ρ = 0.87 on average, and with the friends at 0.75. Some pairs from rival labs are nearly the same judge: gemini-4-neon and gemini-4-hydrogen 0.98, opus and gemini-4-hydrogen 0.95. Whatever they share is not what the friends share.
- **The log's own bill is $14.37 against the dashboard's $14.40.** Gemini neon alone was $7.35, half of the total; gpt-6-luna cost 8 cents and is in the middle of the pack (0.72 / 0.74 / 0.77).
- **Output tokens per call run from 22 (gpt-6.2-sol) to 915 (gemini-4-neon) among the paid judges, and the cheap, quiet ones are no worse**: sol, at 22 tokens, scores 0.70 / 0.75 / 0.82.
- **Own-joke bonus** (only judges that track the friends can be measured): qwen3.8-27B ranks its own jokes well above what its agreement with the friends and the other judges predict (+0.42 standard deviations, chance under 0.1% for a random set of jokes), gpt-oss-20b a little (+0.36, 1.6%), qwen-hun-27b and gemma4-31b not at all (+0.09 and +0.01). Four models, 10 to 13 jokes each: a hint, say so. A first version of this measure credited the near-random judges (olmo, aya, llama3.1) with enormous bonuses; that was an artefact (a judge that scores everything at random looks as if it "prefers" the jokes the friends disliked), fixed by predicting each judge's score from its own agreement with the friends. Mention in the methods.
- **Rerunning a judge**: the two passes of a judge differ by a median of only 0.03 in rho, but a weak judge can move a lot (llama3.1-8b in Hungarian: 0.45 between passes).
- qwen3.8-27B in German has three passes, pooled (0.65); two passes alone gave 0.60 in `DESIGN.md`.
- **The newer Qwen is the worse judge** (checked 2026-12-23). qwen3.6-27b: 0.58 / 0.74 / 0.80; qwen3.8-27B: 0.47 / 0.72 / 0.65. English: the 90% ranges do not overlap (0.54–0.63 against 0.41–0.53) and neither do the single passes (0.58, 0.60 against 0.45, 0.51). German: passes 0.80, 0.77 against 0.60, 0.66, 0.70. Hungarian: a tie (0.74 against 0.72). qwen3.6 writes twice as many tokens per call (2,224 against 1,116) and takes three times as long (62 s against 22 s), but thinking longer is no general rule: among the local thinking judges the correlation between tokens and ρ is only 0.22, and qwen3-30b thinks most (3,330 tokens) and scores 0.55. We do not know why; do not guess in print beyond "version number is no guide".
- **Top 5 is low in English because it is a noisy target, and because of what the friends like.** The friends' top 5 is itself unstable: two random halves of the friends share only 2.4 of five favourites in English (chance: 0.8), against 3.6 in Hungarian and 3.3 in German. The judges get 1 of 5 (best: 2): above chance, below the friends' own consistency. In Hungarian they match it (4 of 5, best judges; halves 3.6). The English pool also holds the stock jokes that many models told independently: 4 of the friends' top 5 are such jokes (can opener ×4 models, fake noodle ×10, bicycle ×4, scarecrow ×11), and the judges rank them 17th, 11th, 20th and 8th of 33 (ensemble of the 13 judges with mean ρ ≥ 0.6), preferring jokes told by only one model (*I told my wife she was drawing her eyebrows too high*, *I'm reading a book about anti-gravity*). Jokes told by four or more models: friends' average z +0.87, judges' +0.31 (n = 8). Possible reading, as a hypothesis only: the judges mark down the well-worn jokes and the friends enjoy them. **In the report** as the top-found table and Figure 4 (built from `top_baseline` and `stock` in `results/judges.json`). Hungarian and German have no stock jokes (67 of 67 and 23 of 23 told by one model), so it cannot be tested there.

**Section 2/6 candidate: the multilingual specialists lead in English and fade elsewhere (checked 2026-12-24)**
- aya-expanse-32b (+0.95) and eurollm-22b (+0.92, EuroLLM is built for the EU's languages) are first and second in English (a tie; the intervals overlap), yet in Hungarian they are 12th (-0.65) and 7th (-0.16) of 15, and in German 4th (+0.17) and 7th (-0.58) of 8. But their English jokes are almost all **stock jokes** (eurollm 5 of 5, aya 4 of 5): in English a model's standing follows its share of stock jokes (rank correlation +0.62 over 16 models). In Hungarian and German there are no stock jokes and the models must make one up. So: not "the best humour in English", rather "the best at reciting the famous jokes the friends like". Five jokes each, so say it with care.

**Section 5, humans against AIs: DROPPED as a section (2026-12-24, user). Folded into Section 3 as "How many friends is a judge worth?" (a paragraph, the panel-curve figure, and the 'loved by friends, not by judges' table); the per-judge table is in Appendix B. Sections 6 and 7 are now 5 and 6.** (`results/humans_vs_ai.json`; PROVISIONAL: built 2026-12-24 with 20 of the 22 judges, qwen3.6-27b, qwen-hun-27b and part of qwen3.6-35b-a3b still running)
- Yardstick: how well something predicts one friend's ranking of their own five jokes (rank correlation per batch, averaged over batches). A panel of N other friends (the held-out friend never counts; PL ranking of their ratings) gives the curve; a judge is read off it as "worth N friends".
- A single friend predicts another at 0.29 (English), 0.12 (Hungarian), 0.27 (German); all the others together at 0.59, 0.45, 0.53. The curve flattens: more friends help less and less.
- **English is the hard language for judges**: the best (gemini hydrogen/neon, opus, luna) are worth about 8 to 10 friends, nobody reaches the whole panel (22). **In Hungarian two judges (opus, gemma4-31b, both 0.47) beat the whole panel of 31 other friends; in German six judges (sol, neon, sonnet, hydrogen, opus, luna) do (13 others)**. The curve cannot go past "everybody else", so say "at least".
- Bottom of the table: command-r-35b, aya-expanse-32b, glm4-9b, llama3.1-8b, olmo-3.1-32b worse than a single friend in all three languages.
- The jokes the friends loved more than the good judges: the English can't-opener winner (1st for friends, 17th for judges), the bicycle (4th and 20th) and the Hungarian swearing-parrot (1st; 2nd). The judges liked the library quiet-books joke and the snowman-vampire (Frostbite) joke more than the friends.
- Still to do in this section: the "taste map" of friends and AIs and "which friend is most like which AI" from the plan (not built); rebuild when the last judges finish (`jokes results humans-vs-ai`).

**Section 6, languages** (`results/languages.json`, built 2026-12-24; two rank charts: models, then judges)
- **Main finding, not an odd one: training for a language did not make the jokes better in it** (the user's point, 2026-12-24; written into section 6 as "Is language the problem?", numbers from `specialists` in `results/languages.json`). EuroLLM-22B, built for the 24 EU languages incl. Hungarian and German, is 7th of 15 in Hungarian (-0.16) and 7th of 8 in German (-0.58) after 2nd of 16 in English. Aya Expanse 32B (23 languages, German yes, Hungarian apparently not) leads English, is 4th of 8 in German and 12th of 15 in Hungarian. qwen-hun-27b, the Hungarian specialist, is 4th of 15 (+0.31), no better than qwen3.8-27B (+0.36); the Hungarian leader is the general gemma4-31b (+2.61). The judges agree with it from the other side: the median judge does better in Hungarian (0.72) than in English (0.47), so reading the language is not the bottleneck. Coverage is necessary, not sufficient. Caveats: five jokes per model; "trained for" is the makers' claim; the Aya language list came from a Japanese-language article (Cohere's report gives only the count), to check before publishing.
- **A model's humour does not travel; a judge's taste does.** Rank correlation of a model's average standing between languages: English-Hungarian -0.19 (14 models), English-German -0.17 (8), Hungarian-German +0.18 (7): nothing. Judges' agreement with the friends between languages: 0.75, 0.88, 0.86 (22 judges). The only model above average in all three languages is gemma4-31b.
- Friends' ranking reproducibility: English 0.87, German 0.80, Hungarian 0.73; the median judge does best in Hungarian (0.72) and worst in English (0.47), the opposite of the order of reliability (a longer, odder joke pool is easier to tell apart than the English stock jokes?). Check before writing it up.

**Section 4, human awards** (`results/awards.json`, built 2026-12-23)
- **The laugh tick is almost the same as ranking first.** Of 382 pairs (same batch, one joke ticked and one not) the ticked one was ranked higher in 380; only Jaguar (German) did the opposite, twice (award: Head over Heart). 0 of 276 last places had a laugh tick; 109 of the 115 ticks went to first or second place. (Laugh-and-Bury and Toughest Crowd dropped by the user, 2026-12-23: nobody won the first, 19 of 63 entries never ticked for the second.) Overall 8% of jokes got a tick; the Easiest to Amuse ticked 9 of 20.
- **Awards for taste**: Short and Sweet / The Long Haul (rank correlation of joke length with place, about 20 to 35 jokes per friend, noisy); The Traditionalist / The Avant-Gardist (English only: how many places better a friend ranks stock jokes than the rest; most friends put them 1 to 2 places higher, which fits the finding that the friends' English favourites are stock jokes). Defender of the Doomed was tried and dropped (nobody did it more than once).
- **Soulmates and Opposites are thin**: friends are given random batches, so two friends share at most 8 pairs of jokes in English, 5 in Hungarian (only 3 pairs of friends reach 5). Eleven pairs score 5 of 5 or better; shown as ties, not as a ranking.
- The friend entries are per language: 69 entries are 54 aliases (14 friends rated in more than one language).

**Section 2, the models as joke tellers**
- **Main finding, not an odd one: in Hungarian one model stands apart.** gemma4-31b's five Hungarian jokes hold places 1, 2, 4, 5 and 6 of 67; the chance that the best of 15 models looks that good by luck is 0.05% (a random set of five jokes: 0.003%). Its average is 2.2 standard deviations above the runner-up (qwen3.8-27B). Not a length artefact: its jokes are long (median 533 characters against 107), but length and standing are only weakly related across all Hungarian jokes (+0.20, +0.07 among the others) and the five longest jokes by other models rank 38th to 65th; its fifth-placed joke has 83 characters. In German the same model has places 1 and 2 of 23 but also place 15, and with three jokes 86% of the time the best of 8 models would look that good: not significant. In English nothing stands out (the best model, aya-expanse-32b, 26% by chance). "Bimodal" is too strong: it is a distinct top group (six jokes, five of them gemma's, one other at place 3) above a long tail. Built into the report as "Does one model stand apart?" from `standouts` in `results/writers.json`, so the text follows the numbers.
- **The wrong-language model.** qwen-hun-27b, the Hungarian fine-tune, was asked for English jokes and answered in Hungarian **all five times** (*Természetesen, egy rövid tréfa…*, *Szívesen! Íme egy újabb…*): it was tuned so hard for Hungarian that it forgot it could do anything else. Those five were moved to the Hungarian event and rated there. Count it as its own column in the failure table.
- **Chattiness**: from 0 of 10 replies needing cleaning (command-r-35b) to 19 of 19 (phi4-14b, eurollm-22b) (as "needed cleaning" in the failure table, 2026-12-23).
- **GPU cost of a laugh** (Figure 3 in section 2, `gpu` in `results/writers.json`): laughs per hour of GPU time = usable replies per hour x laugh rate per viewing, one friend, one telling. Time per reply is the mean over each model's replies after the first of each conversation (the first carries model loading: median 5.0 s against 1.5 s); refusals and essays still cost their seconds. Generation was never parallel and the 30B models fit on the card (quantised), so wall-clock seconds are honest (user confirmed 2026-12-23). Result: llama3.2-3b earns 1,400 laughs an hour, llama3.1-8b 920, then most models 100 to 400, gemma4-31b 49 (it is funniest per viewing, 34% against 11% overall, but needs 25 s a reply), qwen-hun-27b 16, deepseek-r1-32b none (0 laughs in 125 viewings after 29 s a reply). Only 220 laughs in 2,065 viewings in total, so read tiers, not the order in the middle. Not energy: no wattage was measured.
- **Size does not buy funny.** Rank correlation between a model's parameter count and the average standing of its jokes: −0.08 over 17 models. Models that think first average +0.28, the others +0.20: no real difference. The one big exception is gemma4-31b: average +1.56, with the Hungarian swearing parrot (the joke of the study, Kannada glitch and all) at the top and +2.6 average standing in Hungarian.
- **The English leaders are small and plain**: aya-expanse-32b (+0.95), eurollm-22b (+0.92), llama3.1-8b (+0.90) on five jokes each, mostly stock jokes the friends liked; deepseek-r1-32b is last (−1.1). With five jokes a model, treat this as colour, not a result.
- **No comedic fatigue**: a model's fifth joke ranks no worse than its first (rank correlation −0.11; a shuffle gives that or more 17% of the time).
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
2b. Numbers and figures, **one section at a time** (a vertical slice: `results/<section>.json`, figure, HTML, PDF), not all results first: the shape of a result depends on how it is shown. Order: section 1 and the skeleton (**done**: `jokes results jokes`, `jokes report`), then 3 (judges; **done**: `jokes results judges`, Figures 2, 3 and 4, the cost table, the top-5/top-10 table with chance and friends-against-friends baselines, the stock-joke comparison, self-preference), then 2 (writers; **done**: `jokes results writers`, the failure table, Figures 5 and 6, comedic fatigue, Appendix C), then 4, 5 and 6.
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
