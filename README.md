# Box Box Lab

Unofficial race strategy predictions: tyre wear, pit windows, qualifying, race odds and both
championships, on a free static site.

**[See the live site](https://kareem-ansari.github.io/box-box-lab/)**

[![Watch the 80-second tour](demo/poster.png)](https://kareem-ansari.github.io/box-box-lab/walkthrough.mp4)

Work in progress.

| Part | State |
|---|---|
| Lap data 2018 to 2026, clean-lap filter | Built |
| Tyre wear model | First version, only slightly better than its baselines |
| Race win, podium and points odds | First version |
| Pit window: best and likely stop lap | First version, see [docs/pit-window.md](docs/pit-window.md) |
| Strategy advice per driver after qualifying | First version, see [docs/strategy.md](docs/strategy.md) |
| Qualifying order, pole and Q3 chances | First version, see [docs/qualifying.md](docs/qualifying.md) |
| Web pages: start, predictions, championship, pit stops, scorecard, models | First version, see [docs/web.md](docs/web.md) |
| Automatic updates each race weekend | Built, see [docs/web.md](docs/web.md) |
| Drivers' and teams' championship odds | First version, see [docs/championship.md](docs/championship.md) |
| Ask a question about a prediction | First version, see [docs/assistant.md](docs/assistant.md) |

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
