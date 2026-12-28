"""How hard is it to pass at each circuit?

For every time a car started a green lap within a second of the car ahead, did it
finish the lap in front? The chance rises with the pace it has in hand (newer or
softer tyres, a faster car), from a different starting point at each circuit.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.special import expit

from boxbox import tyre
from boxbox.clean import RACE
from boxbox.stops import fit_logistic

IN_RANGE = 1.0  # seconds behind at the start of a lap
MOST_IN_HAND = 3.0  # seconds a lap; beyond this it is a problem, not pace
PRIOR_CHANCES = 150  # pull each circuit towards the all-circuit average


def expected_times(laps):
    """For each clean dry lap: the lap time the race's own tyre fit expects."""
    d = tyre.prepare(laps, gap=0)
    fuel = tyre.fit_fuel(d)
    parts = []
    for (season, _), group in d.groupby(RACE):
        x = tyre.design(group).to_numpy()
        y = group["time"].to_numpy(float) - fuel[season] * group["lap"].to_numpy(float)
        coef = np.linalg.lstsq(x, y, rcond=None)[0]
        parts.append(
            group[RACE + ["drv", "lap"]].assign(expected=x @ coef + fuel[season] * group["lap"])
        )
    return pd.concat(parts, ignore_index=True)


def chances(history_laps, expected):
    """One row per chance to pass. `history_laps` is circuits.History.laps."""
    key = RACE + ["drv", "lap"]
    d = history_laps[~history_laps["wet_race"]].merge(expected, on=key, how="left")
    d = d.sort_values(RACE + ["drv", "lap"], ignore_index=True)
    later = d.groupby(RACE + ["drv"])
    quiet = d["pin"].isna() & later["pin"].shift(-1).isna() & later["pout"].shift(-1).isna()
    consecutive = later["lap"].shift(-1) == d["lap"] + 1
    d = d.assign(
        next_end=later["sesT"].shift(-1).where(consecutive),
        next_expected=later["expected"].shift(-1).where(consecutive),
        next_green=later["status"].shift(-1).eq("1").fillna(False),
        quiet=quiet & consecutive,
    )
    d = d.sort_values(RACE + ["lap", "sesT"], ignore_index=True)
    ahead = d.groupby(RACE + ["lap"])[["sesT", "next_end", "next_expected", "quiet"]].shift(1)
    usable = (
        (d["sesT"] - ahead["sesT"] < IN_RANGE)
        & d["quiet"]
        & ahead["quiet"].eq(True)
        & d["next_green"]
        & (d["lap"] > 1)
        & d["next_end"].notna()
        & ahead["next_end"].notna()
    )
    in_hand = ahead["next_expected"] - d["next_expected"]
    usable &= in_hand.notna() & (in_hand.abs() < MOST_IN_HAND)
    usable = usable.astype(bool)
    return d.loc[usable, RACE + ["circuit"]].assign(
        in_hand=in_hand[usable],
        passed=(d["next_end"] < ahead["next_end"])[usable].astype(float),
    )


@dataclass
class Passing:
    """Chance of passing in a lap: expit(base + slope * seconds in hand)."""

    base: float
    slope: float

    def chance(self, in_hand):
        return expit(self.base + self.slope * np.clip(in_hand, -MOST_IN_HAND, MOST_IN_HAND))


def fit(rows, season, track):
    """The chance of passing at `track`, using only seasons before `season`."""
    past = rows[rows["season"] < season]
    if past.empty:
        raise ValueError(f"no races before {season} to learn overtaking from")
    x = past[["in_hand"]].to_numpy(float)
    model = fit_logistic(x, past["passed"].to_numpy(float))
    slope = model.weights[1] / model.scale[0]
    base = model.weights[0] - slope * model.mean[0]

    here = past[past["circuit"] == track]
    overall = past["passed"].mean()
    # Passes seen here, plus some imagined ones at the average rate and average pace.
    in_hand = np.r_[here["in_hand"].to_numpy(float), 0.0]
    weight = np.r_[np.ones(len(here)), PRIOR_CHANCES]
    seen = here["passed"].sum() + PRIOR_CHANCES * overall

    def too_many(shift):
        return (weight * expit(base + shift + slope * in_hand)).sum() - seen

    return Passing(float(base + brentq(too_many, -10, 10)), float(slope))
