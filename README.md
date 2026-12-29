# Box Box Lab

Predictions for Formula 1 qualifying, races, pit stops and both championships, each shown beside
how often it has been right. A static site with no server of its own and no running cost.

**[See the live site](https://kareem-ansari.github.io/box-box-lab/)** · **[Read the case study](docs/case-study.md)**

[![Watch the 80-second tour](demo/poster.png)](https://kareem-ansari.github.io/box-box-lab/walkthrough.mp4)

Unofficial fan project, not associated with the Formula 1 companies.

![The scorecard page: the race model against a guess from starting position alone](docs/images/scorecard.png)

| Predictions | Championship | Pit stops |
|---|---|---|
| ![Qualifying prediction with a choice of models](docs/images/predictions.png) | ![Championship odds replayed round by round](docs/images/championship.png) | ![Best lap to stop for tyres](docs/images/pit.png) |

## How good it is

Each prediction on past races uses only what was known before it. The models were checked
against recent seasons while being built, so read these as a little generous. Lower is better
except for AUC.

| Prediction | Model | Compared with | Result | Period |
|---|---|---|---|---|
| Podium (log loss) | 0.209 | starting position only: 0.229 | clearly better | 2024-26, 71 races |
| Top 10 (log loss) | 0.448 | starting position only: 0.477 | clearly better | 2024-26, 71 races |
| Race winner (log loss) | 0.099 | starting position only: 0.103 | **not clearly better** | 2024-26, 71 races |
| Qualifying (places off) | 1.99 and 3.13 | best simple guess: 2.22 and 3.32 | better | 2026 and 2025 |
| Stop within 3 laps (AUC) | 0.800 | tyre age alone: 0.687 | clearly better | 2025-26 |
| Drivers' title (Brier score) | 0.181 | current points order: 0.279 | not settled, see below | 2019-24, settings chosen here |
| Tyre wear (seconds a lap) | 0.376 | no wear at all: 0.378 | **not clearly better** | 2025-26 |

The favourite won 41 of those 71 races, against 42 for whoever started first. The title
simulator names the champion no more often than the points leader does.

## What is in it

- **Data:** 216,418 laps from 196 races (2018 to 2026), and official results.
- **Models:** logistic regression for race odds and likely pit stops, a fitted weighted sum for
  qualifying, an exact search over pit strategies, and a 10,000-run season simulator. Fancier
  models were tried on the same tests; the case study says what happened.
- **Site:** plain HTML, CSS and JavaScript. The pit stop models run in the visitor's browser.
  Visitors can switch models and compare them.
- **Ask a question:** a language model answers from the site's own numbers, and code rejects
  answers with a number or a capitalised name that is not in them.
- **Engineering:** tests, linting, dependency audit and CodeQL on GitHub Actions; hash-locked
  packages; browser and accessibility checks in three engines before publishing; an hourly
  check that rebuilds the site when new data appears (not yet seen on a live race weekend).

| Read about | |
|---|---|
| Each model | [race](docs/race-model.md), [qualifying](docs/qualifying.md), [pit window](docs/pit-window.md), [tyre wear](docs/tyre-model.md), [championship](docs/championship.md), [strategy advice](docs/strategy.md) (command line only) |
| The site and updates | [docs/web.md](docs/web.md) |
| The question box | [docs/assistant.md](docs/assistant.md) |

## How it was built

I set the goals, made the design and product decisions and tested the results. The code was
written with Claude Code, an AI coding assistant, and checked with automated tests and backtests
against simple baselines.

## Run

Needs Python 3.15 and git. The tests of the web page also need Node 22 or newer.

    python3 -m venv .venv && source .venv/bin/activate
    pip install --require-hashes -r requirements.txt

    python -m boxbox download-laps       # lap data to data/
    python -m boxbox clean               # remove misleading laps
    python -m boxbox tyre                # fuel and wear estimates to results/tyre/
    python -m boxbox tyre-backtest       # score on unseen races (--traffic compares rules)
    python -m boxbox download-practice   # practice laps to data/
    python -m boxbox tyre-backtest --practice   # also try practice long runs

    python -m boxbox pit-window --race "Bahrain Grand Prix"     # best lap to stop
    python -m boxbox likely-stop --race "Bahrain Grand Prix" --compound MEDIUM
    python -m boxbox pit-backtest        # score the pit models (several minutes)

    python -m boxbox web-export          # data for the web pages, to site/data/ (needs
                                         # download-practice and download-results)
    python -m boxbox replay --season 2026 --race "Singapore Grand Prix" --stage practice
                                         # show the page as it was mid-weekend
    python -m http.server -d site --bind 127.0.0.1 8000   # then open http://127.0.0.1:8000

    python -m boxbox download-results    # race results to data/
    python -m boxbox quali --race "Monaco Grand Prix"    # predicted qualifying (needs practice)
    python -m boxbox quali-backtest      # score the qualifying model
    python -m boxbox recommend --race "Bahrain Grand Prix" --year 2025   # each driver's plan
    python -m boxbox recommend-backtest  # check the simulator (--advice is much slower)
    python -m boxbox race-backtest       # score the odds model, write results/race/
    python -m boxbox race-predict --year 2026 --round 23
    python -m boxbox championship --year 2021 --round 21    # title odds at that moment
    python -m boxbox championship-backtest                  # score every past round

## Check

    pip install --require-hashes -r requirements-dev.txt
    ruff check . && ruff format --check . && python -m unittest discover tests

## Layout

    boxbox/     laps.py, results.py (downloads), clean.py, tyre*.py, circuits.py,
                strategy.py, stops.py, pit_backtest.py, race.py, championship.py, pace.py, overtaking.py,
                racesim.py, recommend*.py, quali*.py, web*.py, __main__.py
    site/       the web pages: plain HTML, CSS and JavaScript, no packages or build step
    tests/      checks for the downloads, cleaning and models
    docs/       how each model works and how well it does
    demo/       makes the share preview picture and records the walkthrough video

To change a package version, edit `requirements.in` or `requirements-dev.in`, then rebuild the
locked file with `uv pip compile --universal --generate-hashes --python-version 3.15`.

## Licence

The code and documentation written for this project are under the [MIT licence](LICENSE).

The licence does **not** cover Formula 1 data or trade marks, or anything else belonging to
other people, including the race results and lap data below and figures taken from them. It
gives no right to use them. Each keeps its owner's terms.

## Data

- Race results: [F1DB](https://github.com/f1db/f1db), CC BY 4.0.
- Lap data: the [TracingInsights](https://github.com/TracingInsights) season repositories, under
  MIT or Apache 2.0 depending on the season. No lap data is stored here. It originates from Formula
  1's timing feed, so check the terms before publishing anything built from it.

This website is unofficial and is not associated in any way with the Formula 1 companies.
