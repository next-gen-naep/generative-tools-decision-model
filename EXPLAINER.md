# How Generative NAEP works

This is the longer tour: what you see on the page, how the app decides what to show, and what it won't do. For
setup, see [DEPLOY.md](DEPLOY.md). For every detail and measurement, see the [full reference](docs/reference.md).

## The idea

Most people who read NAEP results get tripped up in the same few places. They take a two-point dip for a real
decline, treat a ranking as exact, read "Proficient" as "on grade level", or credit a new policy for a rise. The
app is built to help with those moments rather than just answer the question. It notices what a question takes for
granted and opens the tools that let the person check it for themselves.

## What you see

You type one question, such as "Did Ohio's 4th grade reading really drop since 2019?", and the page builds a set of
tools for it, laid out as a grid of tiles:

- **An answer and a key figure.** The answer is written by code from NAEP's own numbers and tests. When a change
  isn't statistically significant, it says "not a measurable change" outright.
- **Charts.** A trend over time, comparisons between places or groups, a gap over time, the spread of scores from
  low to high performers, a state map, a ranking of urban districts, achievement levels and a data table.
- **Cautions.** Short cards that explain a pitfall using the result's own numbers, for example how wide the range
  around a change really is.
- **Next steps.** A closing tile that suggests one better question to ask next, one idea worth learning, and a tip
  for reading the chart.
- **Methods links and follow-up questions,** pointing to NAEP's own guides and to related questions.

The layout follows the question. A question about a gap puts the gap chart first, a ranking question leads with
the map, and a question about what a term means gets explanations and no charts.

## The six traps

Everything the app reads in a question points to six places where people commonly read more into NAEP than it
says. Each has a tool built for it.

| Trap | A common misreading | What the tool shows |
|---|---|---|
| Chance or real change | "Scores fell 2 points, so things got worse." | The trend with a band showing how much scores move by chance alone |
| Ties in rankings | "We're #1, so we're better than #3." | The range of ranks each place could really hold |
| Gaps between groups | "The gap narrowed, so the lower group caught up." | Both groups' scores, so you can see which one moved |
| Spread behind the average | "The average held, so every student did fine." | Scores from struggling to strong students, not just the middle |
| What "Proficient" means | "Only 30% are Proficient, so 70% are below grade level." | What each achievement level means and where its cut score sits |
| Who was tested | "Scores rose, so the new policy worked." | Who takes NAEP, and what NAEP can't tell you |

## How it decides what to show

1. **Is it about NAEP?** A small classifier checks that the question is about student achievement. If you ask
   about the weather, or about one student or one school, the app says NAEP can't answer that.
2. **Code finds the plain facts.** Place names, grades, years and student groups are picked out of the text by
   code, because they are easy to find exactly and a model can miss a second state or guess one that wasn't named.
3. **A small model reads the question.** A decision model running on this computer answers a set of yes-or-no
   and multiple-choice questions about it. Is it about a change over time? Does it rank places? Does it treat
   something as already true? A second, slightly larger model reads sixteen checks on the wording at the same time.
   The models only choose; they never write text or numbers.
4. **It listens for common mix-ups.** Another small classifier looks for well-known misreadings, such as treating
   a rise in percent Proficient as a percentage increase.
5. **It tells believing from checking.** "Why did scores drop?" assumes they dropped. "Did scores really drop?" is
   checking. Only the first counts as taking something for granted.
6. **A design table picks the tools.** The answers point to one or more of the six traps. A tool for a trap the
   question seems to fall into always appears, tools the question asked for appear too, and related tools wait one
   tap away. If a question touches two traps, it gets two tools.
7. **The numbers come from NAEP.** Every figure is fetched live from the NAEP Data Service, and every
   "significantly higher" or "lower" comes from NAEP's own statistical tests.
8. **It checks its own charts.** Before showing a chart, it asks whether the picture could mislead, such as a small
   change that looks large on a zoomed-in axis, and adds a note if so.

## Meeting each person where they are

The app reads how a question is asked, as well as what it asks: whether it uses data words, how specific it is,
whether it asks about uncertainty, and whether it takes a misreading for granted. This places the question on a
six-step scale of statistical literacy drawn from education research. The scale is never shown to the person.

- **Newcomers** get simpler versions of each tool: a one-line "how to read this" that fades after a couple of
  uses, the chance band already drawn, and a ranking that shows only the top few and the places asked about.
- **Experienced readers** get significance markers, standard errors, more simulated draws and the full ranking.
  The map, district ranking, gap, score distribution and achievement levels also show their margins of error and
  the numbers behind the picture, such as where the cut scores fall among students.
- **Over a session,** the app keeps track of which ideas a person already uses. When their questions show they
  reason about, say, chance, the tools for that idea go one step deeper while the others stay as they were. A
  caution card already seen opens folded the next time.
- **Every view stays available.** The app decides what to show first, not what anyone is allowed to see.

## Uncertainty, shown the way the question needs

- A question about a change gets a band around the starting year.
- A confident claim gets a few plausible versions of the trend, redrawn within NAEP's margins of error.
- When compared places are too close to put in order, the comparison opens as dots with their margins of error
  rather than as bars, which would make them look identical.
- A claim the data can't confirm opens a short game: the real change is hidden among five drawn from a world where
  nothing changed, and you try to pick it out.
- For advanced readers there are probability views (how likely one place is above another, or a state's likely
  range of ranks) and simulations, all computed in the browser from NAEP's standard errors.

## Things you can do on the page

- **Correct the reading.** The "Understood as" chips (subject, grade, places, years, measure, student groups) can
  be edited, and the tools rebuild around your correction.
- **Ask why a tool appeared.** The question-mark button on a tile shows what led to it.
- **Change a tool's view.** The menu on each tile switches between its versions, such as a trend with or without
  significance markers, or a comparison as bars, a ranking or differences.
- **Add or remove tools.** "Add a view" brings in a tool that was left out, and removed tools come back the same way.
- **Try a move.** The buttons under each tool change it (a margin of error, the nation added) or, when they start
  with a plus sign, open another tool for a related idea. The new tool scrolls into view.
- **Click a state on the map** to add it to the comparison.
- **Download the data** behind any tile as a CSV file.
- **Compare the models.** The Compare button runs two decision models on the same question and shows where they
  differ.

## Places it covers

The nation, all states, and the 27 large urban districts in NAEP's Trial Urban District Assessment, from
Albuquerque to Shelby County. Common names work ("NYC", "LAUSD", "Miami"), and cities that aren't NAEP districts,
such as Kansas City, aren't mistaken for their states. A district is compared with NAEP's "large city" group
unless you ask for the nation.

## What it won't do

- **It won't say why scores changed.** NAEP measures how students did, not what caused it. When a question asks
  why, the answer says so.
- **It won't quietly answer a different question.** If you ask for NAEP data the app doesn't have, such as an
  assessment or a place it doesn't cover, it says so and links to the NAEP Data Explorer instead of showing
  something else.
- **It won't send your question anywhere.** The models run on the machine hosting the app. Only the requests for
  NAEP numbers go out, to NAEP's official data service.

## Accessibility

Text meets WCAG AA contrast in light and dark mode. Every chart has a plain-language description for screen
readers, and a "Skip to results" link and visible focus let you use the whole page from the keyboard. A full
screen-reader walkthrough hasn't been done yet.

## Known limits

- Only math and reading at grades 4 and 8 have state and district results. Science, U.S. history, civics and grade
  12 are national only.
- A breakdown by student group covers one place at a time, and there are no cross-tabulations such as race by
  gender.
- The literacy reading is an informed guess from a single question. It shapes the support the page offers; it
  doesn't grade the person.

## Where to look in the code

| Path | What it holds |
|---|---|
| `server/catalog.py` | The catalog of tools, their views, caution cards, methods links and follow-ups. Edit this to change what the models can choose from. |
| `server/compose.py` | The path from a question to the finished page |
| `server/design.py` | The design table that turns the model's reading into tools |
| `server/facts.py` | Builds the answer and cautions from NAEP's numbers and tests |
| `server/naep.py` | The NAEP Data Service client and its cache |
| `web/` | The page itself: plain HTML, CSS and JavaScript with no build step |
