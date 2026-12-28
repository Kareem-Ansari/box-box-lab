"""Tyre wear seen in practice long runs, blended into the circuit-history estimate.

A long run is a practice stint with at least MIN_RUN steady laps. Within a stint,
tyre age and fuel burn move together, so its slope is the same "net" change per lap
that the race model estimates.

Tested and NOT adopted for forecasts: see docs/tyre-model.md. It is kept so the
comparison can be rerun:  python -m boxbox tyre-backtest --practice
"""

import numpy as np

from boxbox.clean import DRY
from boxbox.compounds import modern_names

SLOW = 1.04  # drop laps over 104% of the stint median (cool-down laps, traffic)
MIN_RUN = 5  # steady laps needed to call a stint a long run
TRUST = 0.5  # how far to move towards practice when there is plenty of it
PRIOR_LAPS = 300  # practice laps needed to get half of TRUST
LIMITS = (-0.3, 0.4)  # ignore implausible practice slopes (seconds per lap)
STINT = ["season", "race", "session", "drv", "stint"]


def long_runs(practice):
    """One row per weekend and compound: slope (seconds per lap) and laps behind it."""
    d = modern_names(practice)
    steady = (
        d["time"].notna()
        & d["pin"].isna()
        & d["pout"].isna()
        & (d["status"] == "1").fillna(False)
        & d["compound"].isin(DRY)
        & d["life"].notna()
    )
    d = d[steady.astype(bool)]
    d = d[d["time"] <= SLOW * d.groupby(STINT)["time"].transform("median")]
    d = d[d.groupby(STINT)["time"].transform("size") >= MIN_RUN]
    means = d.groupby(STINT)[["time", "life"]].transform("mean")
    age = d["life"] - means["life"]
    d = d.assign(xy=age * (d["time"] - means["time"]), xx=age**2)
    runs = d.groupby(["season", "race", "compound"], as_index=False).agg(
        xy=("xy", "sum"), xx=("xx", "sum"), laps=("time", "size")
    )
    runs = runs[runs["xx"] > 0]
    return runs.assign(slope=runs["xy"] / runs["xx"])[
        ["season", "race", "compound", "laps", "slope"]
    ]


def usual_gap(runs, wear, season, compound):
    """How much practice slopes have differed from race slopes, in earlier seasons."""
    practice = runs[(runs["season"] < season) & (runs["compound"] == compound)]
    race = wear[(wear["season"] < season) & (wear["compound"] == compound)]
    if practice.empty or race.empty:
        return None
    return np.average(practice["slope"], weights=practice["laps"]) - np.average(
        race["net"], weights=race["laps"]
    )


def blend(history, runs, wear, season, race, compound):
    """Move the history estimate towards this weekend's practice, if there is any."""
    here = runs[
        (runs["season"] == season) & (runs["race"] == race) & (runs["compound"] == compound)
    ]
    gap = usual_gap(runs, wear, season, compound)
    if here.empty or gap is None:
        return history
    laps, slope = here["laps"].iloc[0], here["slope"].iloc[0]
    seen = np.clip(slope - gap, *LIMITS)
    return float(history + TRUST * laps / (laps + PRIOR_LAPS) * (seen - history))
