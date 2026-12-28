# Web page

A static site with seven pages (and `404.html` for wrong addresses):

| Page | Shows |
|---|---|
| `index.html` | What the site is, the headline scores and a short tour |
| `predictions.html` | Qualifying chances and race odds for every weekend from 2024, and who came first. Visitors can switch the model that makes them |
| `championship.html` | Title chances for drivers and teams, replayed round by round from 2019 |
| `pit.html` | The pit window, before and during a race. Its models run in the visitor's browser |
| `scorecard.html` | How often the predictions were right: the lead over a simple guess, whether the chances hold up, and every weekend's favourite |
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
A download that fails is retried for about three minutes per file. Downloaded weekends are
kept between builds in GitHub's cache, so a build fetches only new ones and the season being
raced. A correction upstream to an older season is picked up when the cache is renewed: when
`laps.py` or the packages change, after a week unused, or by deleting it under Actions, Caches.
The checks on downloaded data are the same, and a build with any problem is not published.

## Browser checks

`tests/browser/check.mjs` opens every page of the built site in Chromium, Firefox and WebKit
(the engine inside Safari), on a narrow phone and a desktop, light and dark. It fails on a
script error, sideways scrolling, a page that never loads or an accessibility problem that
axe can detect. The publishing workflow runs it on the real data, and does not publish if it
fails. It is not a test on a real iPhone.

    cd tests/browser && npm ci --ignore-scripts && npx playwright install && npm run check

## Automatic updates

The same workflow also runs every hour. A first, short job asks whether TracingInsights or
F1DB has published anything since the live site was built (`data/status.json` records what
that was). Only then is the site rebuilt, which takes about eight minutes.

| When | The page shows | Built from |
|---|---|---|
| Before practice | The next race and its qualifying date | F1DB calendar |
| After practice | Predicted qualifying | Practice laps |
| After qualifying | Race odds | Qualifying laps |
| After F1DB's release | What happened, and updated scores | Official results |

In 2026 the lap files arrived a median of 0.4 to 1.1 hours after a session's last lap began
(worst case 3 hours), and F1DB released on the day of the race or the day after.

**The qualifying order before the race is worked out from lap times** (`live.py`). Over 2025
and 2026 it named the pole sitter in all 47 sessions and gave the exact official order in
39. It does not know about grid penalties given afterwards, and the page says so. Once
F1DB has the official grid, that is used.

Things that can stop it:

- TracingInsights is one volunteer project. If it is late or gives up, the page keeps showing
  the last weekend it had.
- A build fails, and the old site stays up, if any file is malformed. GitHub emails about it.
- GitHub switches off scheduled workflows after 60 days with no activity in the repository.
  It can happen over the winter: re-enable "Publish site" under Actions.
- A driver that F1DB does not yet list for the season is left out until it does.

The live site uses F1DB's newest release, which has no fixed checksum. It is fetched over
HTTPS and refused if it has less than the pinned release. Backtests and the scores in
`docs/` still use the pinned one.

## Publishing, first time

Pages must be switched on once: repository Settings, Pages, Source: GitHub Actions.

GitHub Pages ignores `site/_headers`. The content security policy still applies because each
page repeats it in a `meta` tag, but `frame-ancestors` and the other headers do not.

To take the site offline: Settings, Pages, "Unpublish site", and disable the "Publish site"
workflow under Actions so the next merge does not bring it back.

Every new page needs the same footer, menu, icon and share-preview tags; tests check the
disclaimer, the terms link, the menu and that local links lead somewhere. The preview picture
`site/preview.png` is rebuilt with `node demo/preview.mjs` (needs Playwright).

## Parts

| File | What it does |
|---|---|
| `boxbox/web.py` | Writes `model.json`: fitted numbers for the pit window |
| `boxbox/web_predictions.py` | Writes `predictions.json`: qualifying and race predictions and their scores |
| `boxbox/web_championship.py` | Writes `championship.json`: title chances after every round |
| `site/js/championship.js` | The championship page |
| `boxbox/web_scorecard.py` | The scorecard's numbers, inside `predictions.json` |
| `site/js/scorecard.js`, `scorecard-charts.js` | The scorecard page and its charts |
| `boxbox/live.py` | The weekend in progress: who is in it and how they qualified |
| `boxbox/sources.py` | Tells whether new data has been published since the last build |
| `site/js/home.js` | The start page's headline scores |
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

**Switching models.** Predictions are listed by model id in `predictions.json`, and the
predictions page lets the visitor pick one. Adding a model takes its list there
(`web_predictions.py`), its name in `models.js`, a button in `predictions.js` and a section
in `models.html`. The other race models are fitted by `rivals.py`, which adds a few minutes
to a build. The question box is hidden unless the model in use is picked, because it only
explains that one. The scorecard judges only the models in use.

A guess that just copies an order (starting position only, last practice order) is written
as its first name only. Its full list would be the starting grid or a practice result.

## Only what was known before

Qualifying and race predictions come from the backtests: each is fitted on earlier data and
sees nothing from its own session's result. A test checks this for qualifying, and
`tests/test_race.py` for the race inputs. The qualifying model's choice of inputs was made on
2019-2024, so its 2024 scores flatter it; the pages say so.

The scores in `site/model-scores.json` are copied from the tables in `docs/`, and
`tests/test_model_scores.py` fails if they differ. Numbers written as sentences or formulas
in `models.html` (settings, shares) are not checked, so update them with the model.

## Choices made

- The scorecard's running lead is rounded to whole percentages and starts at race 6. Exact
  race-by-race scores, beside the published chances, would help work out who finished where.
- No comparison with a model frozen before the season (the plan mentions one): it would need a
  second set of backtests and answers a narrower question than the simple guesses do.

- Before the race, the likely first stop is the usual stint length, not the model.
- No driver picker: the models treat every driver and team the same.
- No undercut number: the models ignore traffic and track position.
- Weekends shown: 2024 to 2026. The models learn from 2018 (ratings from 2014).
- A weekend appears once it has practice laps, and is scored once F1DB has its result.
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
- The championship file holds chances only, plus, per season and championship, the champion
  and who led on points after each round. No points, positions or results.
- Every page footer carries the guidelines' two-sentence disclaimer. Not followed: the
  guidelines' styling of the marks (capitals or a trade mark sign) in event names.
