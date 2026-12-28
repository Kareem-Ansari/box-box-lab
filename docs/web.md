# Web page

A static site with four pages:

| Page | Shows |
|---|---|
| `index.html` | Qualifying chances and race odds for every weekend from 2024, and who came first |
| `pit.html` | The pit window, before and during a race. Its models run in the visitor's browser |
| `terms.html` | Terms, disclaimer, privacy and how to ask for removal |
| `models.html` | Every model: results against what else was tried, strengths, weaknesses and maths |

## Run it

    python -m boxbox download-laps       # once
    python -m boxbox download-practice   # once
    python -m boxbox download-results    # once
    python -m boxbox web-export          # writes site/data/, about a minute
    python -m http.server -d site --bind 127.0.0.1 8000

Then open http://127.0.0.1:8000. Stop the server with Ctrl+C. `--bind 127.0.0.1` keeps it
reachable from your own computer only.

## Publishing

`.github/workflows/pages.yml` puts `site/` on GitHub Pages every time `main` changes. It
downloads the data, stops if any weekend failed, runs `web-export` and uploads `site/` only.
Pages must be switched on once: repository Settings, Pages, Source: GitHub Actions.

GitHub Pages ignores `site/_headers`. The content security policy still applies because each
page repeats it in a `meta` tag, but `frame-ancestors` and the other headers do not.

To take the site offline: Settings, Pages, "Unpublish site", and disable the "Publish site"
workflow under Actions so the next merge does not bring it back.

Every new page needs the same footer; a test checks the disclaimer and the terms link.

## Parts

| File | What it does |
|---|---|
| `boxbox/web.py` | Writes `model.json`: fitted numbers for the pit window |
| `boxbox/web_predictions.py` | Writes `predictions.json`: past qualifying and race predictions and their scores |
| `site/js/predictions.js` | The predictions page |
| `site/js/models.js` | The name of every model |
| `site/js/record.js`, `scores.js`, `models-page.js` | The score tables |
| `site/model-scores.json` | Scores copied from `docs/`, for the Models page |
| `site/js/strategy.js` | The best-stop search, repeating `boxbox/strategy.py` |
| `site/js/stops.js` | The likely-stop model, repeating the prediction in `boxbox/stops.py` |
| `site/js/worker.js` | Runs both off the main thread |
| `site/js/app.js`, `view.js` | The pit window form and answers |

The plan mentions ONNX. It is not needed: the pit models are short lists of numbers.

**The search exists twice, in Python and in JavaScript.** A change to one must be made to the
other; `tests/test_web.py` fails if their answers differ.

**Adding a model to compare.** Predictions are listed by model id in `predictions.json`. A
second model is another list there, its name in `models.js`, a section in `models.html`, and
a switch on the page. The switch is not built yet.

## Only what was known before

Qualifying and race predictions come from the backtests: each is fitted on earlier data and
sees nothing from its own session's result. A test checks this for qualifying, and
`tests/test_race.py` for the race inputs. The qualifying model's choice of inputs was made on
2019-2024, so its 2024 scores flatter it; the pages say so.

The scores in `site/model-scores.json` are copied from the tables in `docs/`, and
`tests/test_model_scores.py` fails if they differ. Numbers written as sentences or formulas
in `models.html` (settings, shares) are not checked, so update them with the model.

## Choices made

- Before the race, the likely first stop is the usual stint length, not the model.
- No driver picker: the models treat every driver and team the same.
- No undercut number: the models ignore traffic and track position.
- Weekends shown: 2024 to 2026. The models learn from 2018 (ratings from 2014).
- No upcoming weekend: that needs the automatic data update, which is not built yet.
- The race strategy advice (`recommend`) is not on the site.
- Circuits offered are those raced in dry conditions in the last two seasons of data. This is
  not the official calendar.
- Neither data file is committed, because both are built from the lap data. The publishing
  workflow builds them afresh.

## Data terms (checked December 2026)

- F1DB is CC BY 4.0: the footer credits it, links the licence and says the predictions are ours.
- The TracingInsights repositories are MIT or Apache 2.0, but that covers their work, not the
  timing data underneath, which comes from Formula 1's feed.
- [Formula 1's guidelines](https://www.formula1.com/en/information/guidelines.4EOKE9RRqevL4niTK9kWyt)
  say its results and timing data are protected by copyright and database rights, and that
  substantial parts may not be reproduced or used commercially.
- The site publishes no lap times, only fitted numbers and predictions, and is not
  commercial. That lowers the risk but is not permission. This is not legal advice.
- The exported files hold predictions, fitted numbers, averages and results. No lap or sector
  times (checked December 2026).
- Of the real results they hold only the winner (or pole sitter) and where the model's
  favourite came, plus season scores. Full classifications and starting grids are left out,
  because the guidelines bar reproducing substantial parts of the results. This lowers the
  risk and does not remove it. To show full results again, revert the commit that removed
  them.
- Every page footer carries the guidelines' two-sentence disclaimer. Not followed: the
  guidelines' styling of the marks (capitals or a trade mark sign) in event names.
