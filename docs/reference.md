# Generative NAEP: reference

The full write-up of how the app works and what we learned building it. It cites evaluation scripts and results by path; those stay in the project's working copy and are not part of the public repository. For a short overview see the
[README](../README.md); to install or deploy it, see [DEPLOY.md](../DEPLOY.md).

Type one question about the Nation's Report Card. The page builds a bento of
tools for answering it: an answer, a key figure, trend and comparison charts, a
gap-over-time chart, a score distribution, a state map, an urban-district ranking,
achievement levels, a data table, interpretive support cards, methods links and
follow-up questions. For advanced readers it adds Bayesian uncertainty views and
simulations. It covers the nation, states and the 27 Trial Urban District
Assessment (TUDA) districts.

It also reads the **statistical literacy** of the question itself and adjusts how
much support the bento gives (see below).

What appears, how each tile is configured (static or interactive, with or
without significance markers), which explainer cards are attached, and which
methods pages are linked are all **decided by a small open decision model**:
[Von](https://github.com/wfzyx/von) or [d1-omni-600M](https://huggingface.co/LiquidAI/d1-omni-600M),
switchable in the top bar, with a **Compare** mode that runs both. On Apple Silicon a second small model,
[d1-2B](https://huggingface.co/LiquidAI/d1-2B-MLX-8bit) (Liquid's 8-bit MLX build), reads 16 literal questions
about the wording at the same time ("does it say a score rose or fell?", "does it compare NAEP with a state's own
test?"), and code combines its answers with NAEP's own tests (docs/scope.md). The models
chooses from a fixed, human-written catalog. It never writes text or numbers: every figure comes from the
[NAEP Data Service API](https://www.nationsreportcard.gov/api_documentation.aspx),
and every significance claim comes from the API's own tests.

## Install and run

See [DEPLOY.md](../DEPLOY.md).

## How a question becomes a bento

```
prompt
  │
  ├─ 1. ground    code finds literal place names, grades and years in the text
  ├─ 2. decide    ONE Von call, ~60 typed questions about the prompt:
  │                 settings  subject, grade, statistic, student group, intent, expertise
  │                 tiles     a yes/no probability per tile
  │                 views     a preset per tile + toggles (significance markers, COVID band)
  │                 supports  a yes/no per interpretive card
  │                 links     a yes/no per methods page
  │                 follow-ups a yes/no per template
  ├─ 3. rules     validity: literal mentions beat the model; impossible combinations fixed
  │               (e.g. grade 12 has no state results → national + an explanation card)
  ├─ 4. fetch     NAEP Data Service: values + sigacrossyear / sigacrossjuris / sigacrossvalue
  ├─ 5. filter    drop cards the data makes irrelevant ("why values are missing" only if some are)
  └─ 6. assemble  the bento spec; the browser renders it
```

Thresholds: a tile shows at a probability of 0.5 or more; from 0.25 to 0.5 it's offered as an
"Add a view" chip. A support card needs 0.6, since a wrong one misleads.

## Interacting with a bento

- **Understood as** chips (subject, grade, places, years, measure, student groups) are
  editable. A change overrides the model's reading for that setting, re-runs the
  question, and is logged as a rule. "Reset to model's reading" clears overrides.
- **Click a state on the map** to add it to the comparison.
- **? on a tile** shows why it appeared: the probability, the rules that fired, and
  the probability of each view.
- **⋯ on a tile** switches its view and toggles, client-side, starting from the model's choice:

  | Tile | Views |
  |---|---|
  | Trend | glance · explore (year range, series toggles) · rigorous (significance markers) · compare · slope (start vs end) |
  | Comparison | bars · ranked · significance · dots (shared scale) · difference (from the focus place or group) |
  | Gap over time | line · dumbbell · bars, each marking whether that year's gap differs significantly from the latest |
  | Score distribution | latest (10th–90th percentile boxes) · trend (5 percentile lines) |
  | All states | rank · vs national · change since the reference year |
  | Achievement levels | stacked · Proficient focus |
  | Data table | compact · full (with significance stars) |
- **Hover a tile** for download-CSV, expand to full width, and remove (removed tiles
  come back from the "Add a view" chips).
- **Compare** (top bar) runs Von and d1 on the same question and lists where they
  differ: settings, tiles, views and support cards, plus raw agreement over every
  question and each engine's time. You can switch between their bentos.
- "How this bento was built", at the bottom of the page, lists every answer from the model.

## Districts (TUDA)

All 27 TUDA districts (Albuquerque to Shelby County), plus NAEP's "large city"
comparison group, for math and reading at grades 4 and 8. Names and common aliases
are recognized ("Chicago", "NYC", "LAUSD", "Miami", "Duval County", "big cities").
"Kansas City", "Oklahoma City" and similar are recognized as *not* NAEP districts,
so they don't turn into Kansas or Oklahoma.

- A district is compared with **large cities** (NAEP's convention: public schools in
  principal cities of 250,000 or more) unless the nation is asked for.
- A district's trend starts the year it joined, with a card saying so (Duval County: 2015).
- The **Urban districts** tile ranks all districts with ±1.96 SE bars, shows the
  difference from large cities, or shows change since the reference year. Click a
  district to add it.
- The API only runs district significance tests when national codes are listed
  first, so every significance call orders jurisdictions as nation, states, districts.

## Bento layout

Tiles sit on a regular 4-column grid with a fixed row height (2 columns on tablets,
one stacked column on phones). Each tile spans 1×1, 2×1, 1×2, 2×2, 3×1, 4×1 or 4×2 cells.
The server picks spans; the browser packs them in order, first fit from the top, then
widens tiles into empty cells to their right and stretches them into empty cells below,
so the grid has no holes.

The layout depends on the question. Von's answers (intent, relevance) and the literacy
reads pick one of nine layouts, with no extra model questions (the choice and its
reason are in the response's `layout` field).

| Layout | When | Shape |
|---|---|---|
| Explain | asks how NAEP works or what a term means | answer and explanation cards first, no charts |
| Coach | takes a misreading for granted | the chart and the Next steps tile side by side |
| Evidence | asks whether a difference is real (literacy level 5–6) | trend and uncertainty views side by side |
| Gap | asks about a gap | gap chart 3×2 with the key figure beside it |
| Rank | asks for a ranking | map across the full width, rank uncertainty below |
| Change | asks how one place changed | trend 3×2 with the change beside it |
| Compare | several places or groups | comparison and trend side by side |
| Lookup | asks for a single value | a large key figure, the table under the answer |
| Default | anything else | the model's top view as a 2×2 block |

Other tiles take their natural size: charts 2×2, comparisons with three bars or fewer
2×1, explanation tiles with more than two cards 2×2, the Next steps tile 4×2 when its
coaching is long. A thin view (two or three bars) never leads when a richer one exists.
Rows have a regular minimum height but grow to fit their tallest tile, so no cell is
ever clipped or scrolls; tiles in a row stay aligned. Long rank lists show the first 15
(plus any highlighted rows) with a "Show all" button. Charts and maps redraw to fit
their cell (the tile map scales to the cell's height as well as its width). Expand gives a tile the full width and three rows.

Views Von rates between 0.25 and 0.5 don't get a tile; they appear as "Add a view"
chips above the bento, and clicking one adds it. The home page shows three suggested
questions at a time and rotates through six sets. Each set has a plain question, one that
opens a particular tool, and one built on a common wrong assumption. The rotation stops
while the pointer or keyboard focus is on it, when the person pauses it or picks a set,
and for anyone whose system asks for reduced motion.

## Speed

A request is one decision-model call (about 4.5 s on Von, 2.5 s on d1-omni) plus NAEP
fetches (0–6 s cold, cached on disk afterwards). Two changes:
- Identical model requests are answered from memory (last 256), so asking again or
  changing a setting skips the model: a repeated question returns in about 12 ms, a
  setting change pays only for any new NAEP data.
- While the model thinks, a keyword reading of the question fetches the main trend and
  significance data (and the state map for ranking questions). When the guess matches,
  the fetch after the model drops to under 1 s (Utah science: 0.7 s, a ranking question:
  0.9 s); when it doesn't (other years, groups or extra views), nothing is lost.
- Splitting the model call into parallel halves was slower (5.3 s vs 4.7 s): the server
  answers one request at a time.

## Accessibility

- **Contrast:** all visible text meets WCAG AA (4.5:1) in light and dark mode, checked
  in the browser on every element with text; the muted gray and the Ask button were
  darkened (light) or lightened (dark) to get there.
- **Charts:** every chart tile carries a plain-language description for screen readers
  ("Ohio: 222 in 2019, 216 in 2024, a statistically significant decline"; the map names
  the three highest and lowest states; levels and percentiles list their values), linked
  with `aria-describedby`. Tiles whose charts are HTML (bars, rank lists) already read as
  text, and every tile has a CSV download.
- **Keyboard:** a "Skip to results" link comes first; tab order follows the grid's
  visual order (row by row); every control shows a focus ring; Escape closes a menu and
  returns focus to the control that opened it.
- **Structure:** the results view has a page heading ("Results for: …"), tiles are
  labeled regions with headings, and the bento announces updates politely.
- Not yet done: a full screen-reader walkthrough (VoiceOver/NVDA), a focus trap inside
  menus, and keyboard access to chart tooltips (the descriptions carry the same values).

## Off-topic questions

Von answers one more yes/no question per request: is this about students' school
achievement, education test results or NAEP? A question with education wording is
always kept; otherwise it is turned away below p = 0.2 (0.1 when a city is named, 0.05
when a state is). Off-topic questions scored 0.02–0.07 ("what is the capital of
France", "best pizza in New York"), NAEP questions without education words 0.26–0.45
("Is 'plunging' fair when the graph only shows 2019 to 2024?"). On the 438 labeled
questions and 12 off-topic ones, every NAEP question was kept and 12 of 12 off-topic
ones were turned away, with a short note and example questions instead of a bento. On a later blind set it turned away only 3 of 6 off-topic questions on Von
(5 of 6 on d1-omni) while keeping all 66 NAEP ones; see eval/README, round 5. A trained relevance classifier
now decides first (eval/relevance_classifier.py); on a newer blind set it turned away
14 of 15 off-topic questions and kept 63 of 65 NAEP ones (round 6).
Adding the question changed the cache key for decision-model answers, so evaluation
runs re-query the models once.

## Supports: from the data, across the session, and measured

Based on the project's research synthesis (`docs/research/synthesis.md`, not included in the public repository).

- **Cards follow the data on screen.** A change that isn't statistically significant gets the significance card;
  three or more places in order, or the district list, gets the rankings card; missing values and group
  comparisons get theirs. Each card carries the result's own numbers ("272.7 in 2022 → 269.4 in 2024 (−3
  points). Not a measurable change: … anywhere from −7 to +1 points."). Cards for things a chart can't show,
  such as Proficient vs grade level, still come from the question. Ranges and district ties use a simple
  margin-of-error test, slightly looser than NAEP's adjusted tests.
- **At most two cards open** (one at Advanced); the rest fold under "More things to know". Checked tiles with
  nothing to flag say "No special cautions for this view". The level read from the question is never shown.
- **The session matters.** A card already shown this session opens folded and is marked "seen"; it's dropped
  once the person's questions use its idea. The support level is the middle of the last three questions' levels,
  and a level the person picks stays for the session. Opening folded cards earns one more open card next time.
  One follow-up checks the reading ("Which states are statistically tied with …?"). Guided readers asking about a
  change guess first, with "Just show me" one click away.
- **Measured locally.** Each tab gets a random session id. Every session gets the current supports unless
  `NAEP_HOLDOUT` is set, for example to 15 to keep the earlier ("classic") supports for 15% of sessions during a
  pilot; `?supports=classic` or `?supports=new` pins one. Bentos, card opens, guesses and
  follow-up clicks go to `.logs/sessions.jsonl` on this machine only (`NAEP_LOG=0` turns it off).
  `eval/session_outcomes.py` scores whether the next question checks the result, repeats a misreading or gets more
  specific, by version. `eval/compare_supports.py` compares what each version shows on the battery, and
  `docs/pilot.md` is a 5–10 person pilot script.

## Facts first, fixed slots (the architecture in archive/docs/architecture-next.html)

- **Facts engine** (`server/facts.py`, code only): from the NAEP API's values, standard errors and significance
  tests it builds a ranked list of facts. The order is the fact the question asks about, then significant facts
  by size, then the rest. Null results ("not a measurable change") are kept. The answer sentence, the caution
  cards and a "Checked N comparisons with NAEP's significance tests: K significant" line all read from it.
- **Top line:** the answer says "not a measurable change" outright and shows what the number means beside it:
  achievement-level cut scores for scale scores, or what Proficient means (not grade level).
- **Fixed slots** (new sessions): answer and key figure; the main chart beside Next steps; other views in one
  fixed order; then cautions, follow-ups and methods. The same tiles land in the same places across follow-ups.
- **Provenance and order:** each data tile has a one-line source, and ranked views say what they're sorted by.
- **Years:** a question that names one year without "since" or "from" is answered for that year, against the
  assessment before it ("the gap narrowed in 2022" compares 2019 with 2022). "Since 2003" still runs to the latest year.
- **The session, visible:** "Earlier this session" lists recent questions, and a pin keeps a view in every answer
  this session. Two right guesses in a row about whether a change was real mean one step less explanation.

## Tools that adapt (the core of the new version)

- **Von reads the question; a design table picks the tools** (`server/design.py`, framework in
  `docs/tools-framework.md`). Von answers eight forced-choice questions about the question (intent, measure,
  comparison target, stance, what it takes for granted, reading level, how specific it is, follow-up), calibrated
  against neutral inputs. The table turns those into every dynamic the question calls for, so a question with two
  dynamics gets two tools; the strongest becomes the main chart. Code only checks a tool can be drawn. The table's
  weights start from the literature and can later be learned from what learners open (as Draco does).
  `eval/von_features.py` and `eval/fit_tools.py` check this on the labeled questions.
- **Uncertainty is shown the way the question needs** (`docs/research/uncertainty-by-question.md`):
  - a change question gets a band around the base year;
  - a claim gets plausible lines that redraw the trend within NAEP's standard errors;
  - a question about one student gets the spread of students beside the average's range.
- **Worry questions** (Gal 2002):
  - What a question takes for granted, as Von reads it, brings up a "worth asking" prompt on the tool that can
    answer it (`design.WORRY`).
  - The civic-statistics facets are read from the same features, with no keyword matching.
  - A gap in percent Proficient warns that the cut score alone can move it.
- **The guard: no quiet substitution.** When a question asks for NAEP data this app doesn't fetch, it says so instead of
  answering with other data:
  - Assessments it doesn't cover, such as TEL, and places it doesn't cover, such as Puerto Rico or DoDEA, are
    recognized like place names (`catalog.NOT_COVERED`). They get a plain "not covered" reply with a link to the NAEP
    Data Explorer, before the model is even asked.
  - Long-term trend and school types get a note, because the app still shows the main-NAEP results those questions
    are usually about.
  - Data facts add notes too: a named group NAEP doesn't report (‡), or group results asked for several places.
  - Von's read that a question wants questionnaire answers adds a note only when it is confident (0.8), and never
    blocks.
  - On 935 labeled questions the guard blocks 3, all of them battery questions about uncovered data.
- **Depth follows the learner's literacy read**, a 6-level scale, or the level they choose. Newcomers get a
  one-line "how to read this" inside each tool (it fades after two encounters), the chance band on, and a rank tool showing only the top 5 and the places asked about.
  Experts get significance markers, more draws, standard errors and the full rank list. Each tool draws its own
  advanced layer: the gap gets each year's margin, the map and district ranking print every margin of error and how
  far apart two places must be before the difference is likely real, the score distribution gets a table of
  percentiles with each average's margin and an estimated standard deviation, and the achievement levels show
  where each cut score falls among students. Newcomers to the gap and the achievement levels also get the result
  in plain words. When the person picks a level themselves, that level alone decides whether the "how to read
  this" line shows; otherwise a question that asks for a single value also gets it at first meeting.
- **Per-concept learner model:** Von reads each question for evidence that the person already reasons about a
  dynamic (asks whether a change could be chance, uses percentiles, asks who was tested…). Using
  that dynamic's tool counts too. With enough evidence this session, that dynamic's tools go one level deeper for
  this person while the others stay put. `eval/session_sim.py` checks this on simulated sessions.
- **Moves inside each tool** ("Try"): chance band, simulate samples, who's tied, spread, over time, split by
  group, add the nation, switch measure. There are 2 for newcomers, 3 for standard and 5 for experts. A move
  that opens another tool starts with a plus sign, like "Add a view"; the page stays as it is, the new tool
  scrolls into view and takes focus, and the move disappears once its tool is on screen.
- **Tools to try:** open a tool for another dynamic (ordered by how strongly the question features call for it,
  among the tools the data can draw), or transform every tool along a dimension not yet explored.
  Von also decides when a question is a follow-up that keeps the previous place, grade and subject.
- **Explored so far:** the six dynamics with a tick once met this session; one tap opens any not yet seen.
- **Who was tested:** a tool built from NAEP's own data on who is tested (students with disabilities, English
  learners, race/ethnicity) for the places compared.

## Statistical literacy and support level

The literacy read combines three model signals, one code-only signal and wording
checks. Every model signal must be backed by words in the question before it can
count for much, because a model on its own drifts (the first version gave Von's
"uncertainty" about 0.25 for every question, and precision was close to random).

| Signal | Model asks | Code checks | Range |
|---|---|---|---|
| Technical vocabulary | 0–2: no data words → everyday data words → technical terms | capped at 0.25 with no data words, at 0.5 without a technical term | 0–2 |
| Technical terms | — | count of terms like "significant", "percentile", "confidence interval" (0.5 each) | 0–1.5 |
| Uncertainty awareness | 0–2: numbers as exact → hints they vary → asks about significance or error | explicit wording ("significant", "margin of error", "confident", "noise", "by chance") = 1; hints ("really", "a real decline", "reliable") or doubt wording (below) = 0.5; model alone ≤ 0.3, and only if the question has data words | 0–1 |
| Precision | — (not asked) | share of five facets the wording specifies: **subject**, **measure** (average, percent proficient, gap…), **population** (grade or student group), **place** (nation, state, district), **time** (a year or "since the pandemic" = 1; "over time" = 0.5) | 0–1 |
| Misconceptions | yes/no for each of 11 types (below) | need a wording cue, and are cancelled when the question doubts the claim instead of assuming it ("can we tell how much came from the tutoring?", "is that rank even meaningful?", "isn't Proficient a higher bar?"), or asks about uncertainty or who was tested; tag questions ("…, right?", "isn't it?") still count as assuming. The model alone at ≥ 0.9 is only listed as "suspected", with no card | −0.4 each |

**Six levels** after Watson & Callingham (2003), a Rasch-validated hierarchy, read from
what the question shows (first match wins):

| Level | When | Support |
|---|---|---|
| 3 Inconsistent | the question takes a misreading for granted | Guided |
| 6 Critical mathematical | technical ideas: significance, standard errors, effect sizes, percentiles, plausible values, posteriors | Advanced |
| 5 Critical | questions the claim, the data or who is tested, or asks about uncertainty in everyday words ("margin of error", "noise") | Standard |
| 4 Consistent non-critical | specific: names three of subject, result, students, place, time | Standard |
| 2 Informal | data words, or names at least one of those | Guided |
| 1 Idiosyncratic | vague, no data words | Guided |

Against two independent raters who labeled all 390 questions from the guide
(`eval/level_rater_a.csv`, `level_rater_b.csv`; they agreed at weighted kappa 0.97), the
system's level matched on 350 of the 376 questions where the raters agreed (93%,
weighted kappa 0.92). Support level from the six levels: 306 of 324 labeled questions
(94%), up from 287 with the earlier four-rung score. The rules were adjusted once
against the rater labels (everyday uncertainty words moved from level 6 to 5; three
facets count as specific), so these are in-sample numbers. The score (vocabulary +
terms + uncertainty + 1.5 × precision − 0.4 × misconceptions) is still reported as a
continuous summary.

**Civic statistics facets.** The panel also lists which of the 11 facets of civic
statistics (Nicholson, Gal & Ridgway 2018) the question engages, with the wording that
shows it: meaning for society and policy, critical evaluation, dispositions (trust or
distrust of sources), statistics and risk, representations, methodology, official
statistics, civic context, ICT and search, quantitative core, communication. Against the raters' consensus the facet
cues are good for statistics and risk, methodology, policy and civic context
(precision 71–100%) and rough for representations and the quantitative core, where
the raters themselves agreed least (kappa 0.66–0.70).

**Visualization literacy**, also read from wording, after Curcio's graph-comprehension
levels (Curcio 1987; Friel, Curcio & Bright 2001), which visualization-literacy tests
such as VLAT build on: *none* (asks for no data, e.g. how to look something up), *read
the data* (one value), *read between the data* (comparisons, trends, gaps) and *read
beyond the data* (predicts, explains, generalizes, including misreadings that infer a
cause or years of learning). It also notes chart vocabulary and whether the question
checks that a display could mislead (truncated axis, different scales, cherry-picked
years; after CALVI, Ge et al. 2023), which also counts as a critical stance.

Tested on a blind set of 48 chart-focused questions (`eval/vis_questions.csv`) with
frozen rules: level 38/48, chart words 47/48, misleading-display checks 6 of 10
caught with 1 false alarm. Against two raters on all 438 questions (agreement kappa
0.95 level, 1.00 chart words, 0.90 misleading): level 361/424 where they agreed (85%,
weighted kappa 0.79, after one round of cue fixes on these labels), chart words
437/438, misleading checks 5 of 9 caught. Not yet used to choose views.

**How the reads shape the bento** (on top of the decision model's relevance scores):

| Signal | Effect |
|---|---|
| Level 1–2 | simple presets; a "what a scale score means" card |
| Level 3 (assumes a misreading) | the misreading's card; no "why did it change?" chip after a causal claim |
| Level 5 (critical) | trend shows significance markers, comparisons use the significance view, a significance card, and the probability view in plain terms |
| Level 6 (technical) | rigorous presets, probability and simulation tiles shown |
| Vis: asks for no data | data views offered, not shown; explanations and methods shown |
| Vis: reads a value | the table with exact numbers |
| Vis: compares over time | the trend chart |
| Chart words | the chart named (map, table, distribution, line or bar chart) |
| Misleading-chart check | a note under the trend giving the zoomed axis range |
| Civic facets | methods links (policy → drawing inferences; methodology → sampling and inclusion; official statistics → achievement levels and scale scores; finding data → Data Explorer and API) and the income and race follow-ups for social context |

**Next steps tile.** Every bento ends with a coaching tile aimed one rung up rather than
serving the asker where they are: the next step to take (it never shows the literacy level it inferred), one
idea to learn (with a methods link), two or three rewrites of their own question to
try, and a chart-reading tip. Level 1–2 questions get fully specified versions (and are
told what was filled in for them); level 3 gets the critical version of its misreading
("Can NAEP data show what caused the change…, or only that they changed?"); level 4 gets
Gal's worry questions (is it real, who was tested, compared with what); level 5 gets
the technical terms for its instinct (standard error, significance, effect size);
level 6 gets probability and shrinkage questions. Across a session (stored per browser tab, never sent anywhere but this app's server,
and never shown as levels) the tile notes progress in one line ("This question checks
the numbers instead of taking them as given, unlike your earlier ones") and, when the
same coaching would appear twice in a row, moves on to the next step instead. `eval/score_grow.py` checks, on the
169 questions with cached Von answers, that every suggestion reads at the target rung
by the literacy read itself (331/331 after rewording three templates) and that the
scaffold rules fire.
That check is circular, though: an independent judge (an agent prompted as a NAEP and
statistics-education expert) rated 42 sampled tiles and found them accurate (29 rated 3
of 3) but often not useful (7 clearly useful, 17 not): the templates drop the student
group the user asked about, fall back to national grade 8 math for background
questions, give level 5 a standard-error lesson when the real concern is who was
tested or comparable scales, and give level 6 the same two probability questions
whatever was asked (`eval/grow_judged.csv`).
After a rewrite (suggestions keep the student group and place asked about, background
questions say where results live and who runs NAEP, defaults are stated, recent
questions compare with the previous assessment, level 5 coaching answers the worry the
question raises: who was tested, comparable scales, what Proficient means, state
standards, percentage points or causes), the same judge on the same 42 questions
rated 15 clearly useful and 7 not (was 7 and 17), with no accuracy errors (was 6)
(`eval/grow_judged2.csv`). Its remaining notes were fixed afterwards without
re-judging: a wrong statement about grade 4 and 8 scales, "the nation's state
standard" when the asker meant their own state, one-group suggestions for gap
questions, and probability-of-change wording for technical questions.

Precision follows two traditions for judging whether a question is well formed:
evidence-based medicine's PICO (population, intervention, comparison, outcome, plus
time) and the SELECT/FROM/WHERE slot types that table-QA research uses to classify
underspecified questions. It is computed entirely by code, so both engines agree on
it. The Support panel lists what the question says and doesn't say ("says what
subject, where; doesn't say which result, which students, when").

Misconception types (11), each with its own explanation card: assumes a cause;
Proficient = grade level; asks for school or student results; treats rankings as
exact; compares across subjects; assumes the same students are followed (NAEP samples
new students each time); reads grade differences as years of learning; equates NAEP
with state tests; treats a 1–2 point difference as real; compares percent-proficient
changes as proportional; credits or blames a place without asking who is tested.

How well it works, from the project's evaluation notes (`eval/README.md`).

*Did the literacy layer help?* Before it existed, presentation followed the decision
model's "who is most likely asking?" score and explanation cards were the model's own
picks. On the 169 questions both pipelines were scored on (including the two newest
blind sets), the support level matched the label for 68 (Von) / 58 (d1-omni) before and
148 / 142 now, and the card for a misreading the question actually makes was shown for
18–25 of 76 before and 74–76 of 76 now. Against the first literacy version (v1), d1-omni
got the support level right on 279 of 324 questions now vs 209 for v1 (always-Guided:
183); on the two newest blind sets 100 vs 73 of 120.

*What it costs.* The literacy questions add 13 of the 97 questions the decision model
answers per request: about +0.6 s on Von (3.8 → 4.4 s median) and +0.3 s on d1-omni. The
code-side read takes 0.3 ms, or 6 ms with the classifier (plus a one-time 4.7 s load).
Replacing the model's literacy answers with blanks left accuracy unchanged (Von) or
slightly better (d1-omni), so those 13 questions can be dropped: the gains come from
wording cues, the specificity check and the classifier, not from the model.

*Misreading flags.* On two blind sets written to paraphrase misreadings (120 questions),
cue lists alone caught 31 of 50; with a small trained classifier (MiniLM + SetFit, one
head per type) 42 of 50, at the same 74% precision. The classifier can't tell doubting
from assuming on its own, so doubt cues still veto its flags. Two independent rater
passes over all 330 questions agreed at kappa 0.88–1.00 per type; 35 earlier labels were
corrected after adjudication.

**Background reading**
- Watson & Callingham (2003), [Statistical literacy: a complex hierarchical construct](https://figshare.utas.edu.au/articles/journal_contribution/Statistical_Literacy_A_Complex_Hierarchical_Construct/22846007): six levels from idiosyncratic to critical mathematical; the model for an ordered literacy scale.
- Gal (2002), [Adults' statistical literacy](https://www.stat.auckland.ac.nz/~iase/publications/isr/02.Gal.pdf): knowledge plus a critical stance ("worry questions"); the basis for treating uncertainty awareness as separate from vocabulary.
- Richardson et al. (1995), the well-built clinical question ([PICO overview](https://www.cebm.ox.ac.uk/resources/ebm-tools/asking-focused-questions)): the facet view of precision.
- [ODUTQA-MDC](https://aclanthology.org/2026.acl-long.499.pdf) (ACL 2026) and [AMBROSIA](https://arxiv.org/abs/2406.19073) (NeurIPS 2024): underspecified and vague questions over tables and databases, classified by slot.
- Cronen-Townsend, Zhou & Croft (2002), [Predicting query performance](https://ciir-publications.cs.umass.edu/pub/web/getpdf.php?id=250): the clarity score, a corpus-based alternative for measuring how specific a query is.

**How our scale compares with validated instruments.** None of these scores a question someone asks; they all score people answering test items, so our scale is a proxy that no instrument validates directly.

| Instrument | Levels | What it shows for us |
|---|---|---|
| [PIAAC Cycle 2 numeracy](https://www.oecd.org/en/topics/adult-numeracy-skills.html) (OECD, 2023) | 6 (below 1 to 5) | the adult reference; about a quarter of adults are at Level 1 or below, so Guided as the common case fits |
| [GAISE II](https://www.nctm.org/uploadedFiles/GAISEIIPreK-12_Full.pdf) (2020), [LOCUS](https://digitalcommons.usf.edu/numeracy/vol16/iss1/art5/) (validity study 2023) | 3 (A, B, C) | the same count as our three support levels |
| [REALI](https://iase-web.org/ojs/SERJ/article/view/163) (2018) and its [2025 reanalysis](https://www.bohrium.com/paper-details/can-we-distinguish-statistical-literacy-and-statistical-reasoning/1100026077499097101-85487) | literacy + reasoning subscores | the subscores add nothing over one general score, which backs reporting one level rather than separate dimension scores |
| [BLIS](https://conservancy.umn.edu/items/82f3a225-d977-48e4-8644-2a1d60529643) (2014), CAOS (2007) | total score | course-level tests; reading and communicating statistical information |
| [Civic statistics framework](https://iase-web.org/sites/default/files/2024-06/Conceptual-framework-long.pdf) (Gal, Nicholson & Ridgway, 2018/2022) | 11 facets, no levels | our misreading flags cover its "critical evaluation" facet; dispositions and meaning for society aren't measured |
| [What makes a good statistical question?](https://causeweb.org/cause/node/23786) (Arnold & Franklin, 2021) | criteria | the closest literature on judging a question itself; related to our specificity check |

Validating our levels would mean having people take a short validated test (such as LOCUS or REALI items) and also ask NAEP questions, then checking that the two agree.

The level sets the **support level**:

| Support | Answer | Views | Explanation cards | Probability & simulation tiles |
|---|---|---|---|---|
| Guided (levels 1–3) | plain | simpler (explore, not rigorous) | more (threshold 0.45, up to 5) | offered as chips |
| Standard (levels 4–5) | plain | model's choice | threshold 0.6, up to 4 | offered as chips |
| Advanced (level 6) | technical | rigorous, significance | fewer (0.75, up to 3) | shown |

The support level never sets how many tools open; the question does (`_order` and `NEEDS` in server/compose.py).
Beside the answer, the key figure, Next steps, Methods and Tools to try, the design table's tools open first: each
row the question invites or asks for (a misreading it takes for granted among them), and the trend or achievement
levels when their row is called. Then each other need Von reads in the question (change over time, comparing places,
a ranking, comparing groups, achievement levels, low and high scorers, who was tested) gets one tool, the one the
decision model scores highest for that need, unless a tool already open meets it (rank ranges meet both comparing
places and a ranking). A second view of the same numbers is offered instead (Ainsworth 2006). The data table opens
when the question asks for a table or each year's numbers, and a tool whose subject the question names outright ("is
that a fair comparison?", "how much does sample size matter?") opens when the model also scores it high. A question
that calls for no row of the design table and no other need gets the model's single strongest tool, a chart before
the table; the design table no longer hands every such question the trend and the achievement levels as default
views, which opened both on questions neither fit ("What does NAEP test?"). Everything else the model found relevant
is offered under "Add a view", and a tool the person opens or pins is always shown. A caution card whose tool isn't
shown goes on the answer.

On the 362 labeled questions (the eval sets plus the battery), this opens 1.4 tools per question, against 2.75 when
every tool the model scored above 0.5 opened (1.6 with the default views). It shows the tool for an invited
misreading on 109 of 114 questions, as before; a fixed limit of one, two and three tools by level showed it on 76.
Questions raters say invite no misreading get 1.2 tools, and an uninvited misreading tool 0.32 times per question,
against 0.49 before. Most remaining openings of the trend and the achievement levels come from questions about change
(the trend is their chart) and general questions about how students are doing (achievement levels).

Each detected misconception always adds its card ("NAEP reports groups, not
schools", "Rankings are uncertain", "Different students each time", "NAEP isn't your
state test", "Who is tested shapes the average"…). A question that treats rankings as
exact also gets the rank-uncertainty view at any level. The **Support** chip in
"Understood as" shows the assessment (signals, technical terms found, misconceptions
with the wording that triggered them, misreadings the question names but doubts, plus
anything the model suspected without wording to back it) and lets you override the level.

Examples: "How are kids doing in reading?" Informal → Guided; "How did 8th grade math
in Ohio change between 2019 and 2024?" Consistent non-critical → Standard; "People say
the phonics law drove Mississippi's gains. Is that real, or is it who gets tested?"
Critical → Standard; "Is the decline … statistically significant?" Critical
mathematical → Advanced; "Did the new phonics law cause Mississippi's reading gains?"
Inconsistent → Guided, with the cause card.

An evaluation set of 66 questions (31 common NAEP misreadings, "misNAEPery"), split
into tuning and test halves, three independent held-out sets, 33 assume/doubt minimal
pairs, a labeling guide, a blank rater sheet and a scoring script (with Wilson
intervals and rater agreement) are in the project's evaluation notes (`eval/README.md`).

## Bayesian views and simulations (advanced)

The Simulations tool exists only at the advanced level: below it, the tool is never shown or offered, and no move or
note opens it.

Standard errors come from the NAEP Data Service (`QCData=true` adds `stdError` and
`cellN` to every data row). With a flat prior and NAEP's normal approximation, each
true value's posterior is Normal(estimate, SE²). Everything below is computed in the
browser from those numbers; random draws use a fixed seed, so results are repeatable.

| Tile | View | What it shows |
|---|---|---|
| Uncertainty | posterior | probability curves with 95% credible intervals; P(A > B); P(fell since the reference year) |
| | probability | a P(row > column) matrix, plus P(rose) and P(change of more than 3 points) for each place |
| | ranks | 2,000 Monte Carlo draws over all states or districts: median rank, 90% rank interval, P(#1), P(top 3) |
| Simulations | sampling | draw 20 or 200 simulated NAEP samples; how often A comes out above B (what "not significant" means) |
| | recovery | what-if: points gained per assessment vs a target (2019 level, comparison place, top state or district) → year reached, with a band |
| | shrinkage | empirical-Bayes shrinkage toward the mean with an adjustable between-place spread τ (estimated by method of moments); shows which ranks change |

Caveats shown on the tiles:
- Pairwise and rank probabilities assume independent samples (approximate for a
  district versus large cities).
- A one-sided probability of 95–97% can coexist with NAEP's "not significant",
  because NAEP's tests are two-sided and include linking error.
- Recovery is a scenario, not a forecast.

## Significance

Every "significantly higher/lower/different" comes from the NAEP Data Service:

| Claim | API request type |
|---|---|
| A year differs from the latest | `sigacrossyear` |
| Two places differ | `sigacrossjuris` |
| Two student groups differ | `sigacrossvalue` |
| A gap between two groups changed | `gaponvaracrossyear` |
| A gap between two places changed (difference in change) | `gaponyearacrossjuris` |

Differences between states on the map, and changes in percentiles, are not tested;
the page says so where they appear.

## Files

| Path | What |
|---|---|
| `server/catalog.py` | **The catalog.** Tiles and presets, interpretive supports, methods links, follow-ups, NAEP codes. Edit this to change what the model can choose |
| `server/compose.py` | The pipeline above |
| `server/decide.py` | System One protocol client + keyword fallback |
| `server/naep.py` | NAEP Data Service client, disk cache (`.cache/naep/`), illustrative fallback |
| `server/app.py` | Static files + `POST /api/compose` |
| `web/` | Plain HTML/CSS/JS, no build step. `js/tiles.js` has one renderer per tile type; `js/charts.js` has the line chart and state map |

To add a tile: add it to `TILES` in `catalog.py` (with an `ask` question and
described presets), build its props in `compose._tile`, and add a renderer in
`web/js/tiles.js`.

## What we learned building it

- **Give Von only the question.** In an early version, a second pass gave Von the
  question plus computed data facts as JSON. Its answers got much worse; for example,
  "What does NAEP Proficient mean?" picked the wrong concept. With the bare question it
  picked the right concept with 0.92–1.0 confidence. Choices that depend on the data
  are therefore rules.
- **Short option labels beat long descriptions.** Choice options work best as short,
  distinct labels.
- **Let code read the obvious literal facts.** Von picks the main state well, but in
  "Texas compared to California" it missed the second state, and with no state named it
  guessed one. Place names, grades, years, named student groups ("boys and girls",
  "Black and White"), mentions of gaps or high/low performers, and whether a subject,
  statistic or student group is mentioned at all are found in the text by code. The
  model decides roles and relevance.
- **The two models differ a lot.** Agreement ranged from about 28% to 78% of decisions
  on the same question. d1-omni says yes to many more tiles and cards, and once picked a
  race/ethnicity breakdown for "hello" (now prevented by a rule). It is faster after
  warm-up (about 1.5–2 s vs Von's 2.7–4 s), and its choices sometimes reframe an answer;
  for example it anchored a gender-gap answer on 2019 instead of 2003.
- **Speed.** About 2.7 s per question on an M2 Pro GPU (MPS), roughly 45 ms per yes/no
  question, serialized; CPU was about 3× slower. Live NAEP calls add 0.5–3 s the first
  time and are cached after that.

## Known limits

- Von is archived (no more updates); [d1-omni-600M](https://huggingface.co/LiquidAI/d1-omni-600M)
  is its maintained successor, with the same question format but no server yet.
  Point `DECISION_BASE_URL` at OpenJev or Jev to compare.
- Only math and reading at grades 4 and 8 have state results here. Science, U.S. history,
  civics and grade 12 are national only.
- One place per group breakdown; no cross-tabs (e.g. race × gender).
- Districts cover math and reading, grades 4 and 8 only. Only one district or state at a time for group breakdowns.
- The literacy reading is a heuristic over one question; it adjusts support, it doesn't grade the person.
- An off-topic prompt ("hello") still produces a default math bento.
