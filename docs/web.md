# Web page

One page for the pit window. It is a static site: the models run in the visitor's browser.

## Run it

    python -m boxbox download-laps     # once
    python -m boxbox web-export        # writes site/data/model.json, under a minute
    python -m http.server -d site --bind 127.0.0.1 8000

Then open http://127.0.0.1:8000. Stop the server with Ctrl+C. `--bind 127.0.0.1` keeps it
reachable from your own computer only.

## Parts

| File | What it does |
|---|---|
| `boxbox/web.py` | Writes the fitted numbers for each circuit and the likely-stop model |
| `site/js/strategy.js` | The best-stop search, repeating `boxbox/strategy.py` |
| `site/js/stops.js` | The likely-stop model, repeating the prediction in `boxbox/stops.py` |
| `site/js/worker.js` | Runs both off the main thread |
| `site/js/app.js`, `view.js` | The form and the answers |

The plan mentions ONNX. It is not needed: both models are short lists of numbers.

**The search exists twice, in Python and in JavaScript.** A change to one must be made to the
other; `tests/test_web.py` fails if their answers differ.

## Choices made

- Before the race, the likely first stop is the usual stint length, not the model.
- No driver picker: the models treat every driver and team the same.
- No undercut number: the models ignore traffic and track position.
- Circuits offered are those raced in dry conditions in the last two seasons of data. This is
  not the official calendar.
- `model.json` is not committed, because it is built from the lap data. Publishing the site
  means deciding that first.
