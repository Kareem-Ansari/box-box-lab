"""Export what the web page needs to run the pit window models in the browser.

    python -m boxbox web-export     # data/laps.parquet -> site/data/model.json

The file holds only fitted numbers, per circuit and for the likely-stop model. It is
built from the lap data, so it is not committed. The browser code in site/js repeats
the calculations of strategy.py and stops.py, and tests/test_web.py checks that both
give the same answers.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from boxbox import circuits, clean, stops, strategy
from boxbox.circuits import COMPOUNDS, stint_shares

OUT = Path("site/data/model.json")
RECENT_SEASONS = 2  # offer only circuits raced this recently


def noise(draws=strategy.DRAWS, seed=0):
    """The random numbers strategy.samples uses, so the browser can use the same ones."""
    rng = np.random.default_rng(seed)
    shared = rng.standard_normal((draws, 1))
    own = rng.standard_normal((draws, 3))
    offset = rng.standard_normal((draws, 3))
    return {"shared": shared[:, 0].tolist(), "own": own.tolist(), "offset": offset.tolist()}


def circuit_facts(history, known, season, track):
    """Everything both models need about one circuit."""
    setup = strategy.race_setup(history, season, track)
    typical, _ = stint_shares(history.stints, season, track)
    facts = known.circuit(track)
    return {
        "laps": setup.laps,
        "loss": list(setup.loss),
        "moves": setup.moves.tolist(),
        "safetyCars": past_safety_cars(history.periods, season, track),
        "wear": setup.wear.tolist(),
        "offset": setup.offset.tolist(),
        "limit": setup.limit.tolist(),
        "wearSpread": setup.wear_spread.tolist(),
        "alike": setup.alike,
        # The likely-stop model's own view of the circuit.
        "usual": [typical[c] for c in COMPOUNDS],
        "stopWear": [facts["wear"][c] for c in COMPOUNDS],
        "stopLoss": facts["pit_loss"],
    }


def past_safety_cars(periods, season, track):
    """This circuit's earlier dry races, newest first, for the page to show."""
    past = periods[(periods["season"] < season) & (periods["circuit"] == track)]
    return [
        {"season": int(r.season), "sc": int(r.sc_starts), "vsc": int(r.vsc_starts)}
        for r in past.sort_values("season", ascending=False).itertuples()
    ]


def build(history, season, tracks, model):
    """The whole export as plain lists and numbers."""
    known = stops.Circumstances(history, season)
    return {
        "season": season,
        "compounds": COMPOUNDS,
        "offsetSpread": strategy.OFFSET_SPREAD,
        "noise": noise(),
        "stopModel": {
            "mean": model.mean.tolist(),
            "scale": model.scale.tolist(),
            "weights": model.weights.tolist(),
        },
        "circuits": {t: circuit_facts(history, known, season, t) for t in tracks},
    }


def recent_tracks(periods, season):
    recent = periods[periods["season"] >= season - RECENT_SEASONS]
    return sorted(recent["circuit"].unique())


def export(out=OUT):
    """Fit on every downloaded season and write the file the pit window page reads."""
    history = circuits.History(clean.add_context(pd.read_parquet("data/laps.parquet")))
    season = int(history.stints["season"].max()) + 1
    rows = stops.lap_rows_before(history, season)
    inputs = stops.expand(stops.table(history, rows))
    model = stops.fit_logistic(inputs, rows["pits"].to_numpy(float))
    content = build(history, season, recent_tracks(history.periods, season), model)
    write_json(content, out)
    print(f"Wrote {len(content['circuits'])} circuits for {season} to {out}.")


def write_json(content, out):
    """Replace `out` in one step, so the page never reads half a file."""
    out.parent.mkdir(parents=True, exist_ok=True)
    temporary = out.with_suffix(".tmp")
    # NaN is not valid JSON, so refuse it here and not in the visitor's browser.
    temporary.write_text(json.dumps(content, allow_nan=False), encoding="utf-8")
    temporary.replace(out)
