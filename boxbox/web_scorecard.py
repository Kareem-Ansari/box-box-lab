"""Grade the predictions against a simple guess, for the scorecard page.

Part of `python -m boxbox web-export`: the result goes into predictions.json, so a new race is
graded as soon as it has an official result.

Three things are worked out for each question (who wins, who is on the podium, and so on):
    lead     how much smaller the model's error is than the simple guess's, in percent,
             with a 95% range from reshuffling whole races
    running  the same lead as it stood after each race
    bands    for chances of a similar size, how often the thing actually happened

The error is log loss for race odds and the Brier score for qualifying, as in docs/.

The running lead is deliberately coarse: whole percentages, starting a few races in. Exact
race-by-race scores, set beside the published chances, would help someone work out who
finished where, and the page does not publish full results.
"""

import numpy as np
import pandas as pd

from boxbox import quali, race

ALL = "all"  # the period covering every season shown
FIRST_POINT = 6  # the running lead starts after this many races
RESAMPLES = 5000
BAND_EDGES = [0, 0.05, 0.1, 0.2, 0.35, 0.5, 0.7, 1.0]


def lead_percent(model, baseline):
    """How much smaller the model's total error is. Positive means the model is ahead."""
    return 100 * (1 - model / baseline)


def by_race(frame, model, baseline):
    """Each race's total error for both methods, in race order. `frame` has one row per entry."""
    errors = frame[["season", "round"]].assign(model=model, baseline=baseline)
    return errors.groupby(["season", "round"], sort=True).agg(
        model=("model", "sum"), baseline=("baseline", "sum"), entries=("model", "size")
    )


def grade(races):
    """One period's totals. `races` is by_race() for that period."""
    model, baseline = races["model"].to_numpy(), races["baseline"].to_numpy()
    entries = int(races["entries"].sum())
    # Resample whole races, because drivers in one race are not independent.
    pick = np.random.default_rng(0).integers(0, len(races), (RESAMPLES, len(races)))
    resampled = lead_percent(model[pick].sum(1), baseline[pick].sum(1))
    running = lead_percent(model.cumsum(), baseline.cumsum())
    return {
        "races": len(races),
        "model": round(float(model.sum() / entries), 4),
        "baseline": round(float(baseline.sum() / entries), 4),
        "lead": round(float(lead_percent(model.sum(), baseline.sum())), 1),
        "low": round(float(np.quantile(resampled, 0.025)), 1),
        "high": round(float(np.quantile(resampled, 0.975)), 1),
        "running": [int(round(x)) for x in running[FIRST_POINT - 1 :]],
    }


def periods(races):
    """grade() for every season together and for each one."""
    graded = {ALL: grade(races)}
    for season, part in races.groupby(level="season"):
        graded[str(int(season))] = grade(part)
    return graded


def bands(chance, happened):
    """[average chance given, share that happened, cases] for each band that has any."""
    frame = pd.DataFrame({"chance": np.asarray(chance), "happened": np.asarray(happened)})
    cut = pd.cut(frame["chance"], BAND_EDGES, include_lowest=True)
    return [
        [round(float(x["chance"].mean()), 3), round(float(x["happened"].mean()), 3), len(x)]
        for _, x in frame.groupby(cut, observed=True)
    ]


def question(name, frame, chance, simple_chance, happened, error):
    """Everything the page shows about one question."""
    races = by_race(frame, error(happened, frame[chance]), error(happened, frame[simple_chance]))
    return {
        "id": name,
        "periods": periods(races),
        "bands": bands(frame[chance], happened),
    }


def brier(happened, chance):
    return (chance.to_numpy() - happened) ** 2


def log_loss(happened, chance):
    return race.scores(happened, chance.to_numpy())[0]


def build(quali_predictions, race_predictions, first_season):
    """Grade both sets of predictions.

    `quali_predictions` is quali_backtest.walk_forward() and `race_predictions` is
    race.walk_forward(), both cut down to weekends that have an official result.
    """
    q = quali_predictions[quali_predictions["season"] >= first_season]
    r = race_predictions.rename(columns={"year": "season"})
    return {
        "quali": [
            question(
                name,
                q,
                f"{name}_model",
                f"{name}_form",
                (q["position"] <= places).to_numpy(float),
                brier,
            )
            for name, places in quali.PLACES.items()
        ],
        "race": [
            question(
                name,
                r,
                f"p_{name}_rating",
                f"p_{name}_grid",
                r[name].to_numpy(float),
                log_loss,
            )
            for name in race.TARGETS
        ],
    }
