"""How fast will each car be in the race?

Pace is in shares of a lap time against the middle of the field: -0.005 is half a
percent faster, about 0.45 s on a 90 s lap. Three things are known before the race:
    quali     how far off pole the driver qualified
    form      the driver's race pace over earlier races (the team's, for a newcomer)
    practice  this weekend's long runs against others on the same tyre
A weighted sum of the three is fitted on earlier seasons only. See docs/strategy.md.
"""

import numpy as np
import pandas as pd

from boxbox import tyre
from boxbox.clean import DRY, RACE
from boxbox.compounds import modern_names

INPUTS = ["quali", "form", "practice"]
MIN_LAPS = 15  # clean race laps needed to measure a driver's pace
MIN_RUN = 5  # steady laps needed to call a practice stint a long run
MIN_DRIVERS = 4  # drivers on a tyre in a session, to have something to compare with
SLOW = 1.04  # drop practice laps over 104% of the stint median
FAR = 0.03  # pace further than this from the field is damage or a mistake
FUEL_PER_LAP = 0.06  # seconds a practice car gets faster each lap as fuel burns
FORM_HALF_LIFE = 5  # races
PRACTICE_PRIOR = 10  # long-run laps at which practice counts half
NO_TIME = 0.03  # qualifying gap assumed for a driver who set no time
STINT = ["season", "race", "session", "drv", "stint"]


def race_pace(laps):
    """Each driver's measured pace in each dry race. Takes the output of add_context."""
    d = tyre.prepare(laps)
    fuel = tyre.fit_fuel(d)
    rows = []
    for (season, race), group in d.groupby(RACE):
        x = tyre.design(group)
        y = group["time"].to_numpy(float) - fuel[season] * group["lap"].to_numpy(float)
        coef = pd.Series(np.linalg.lstsq(x.to_numpy(), y, rcond=None)[0], index=x.columns)
        counts = group["drv"].value_counts()
        drivers = counts[counts >= MIN_LAPS].index
        pace = (coef[drivers] - coef[drivers].median()) / group["time"].median()
        rows += [(season, race, drv, value) for drv, value in pace.items()]
    return pd.DataFrame(rows, columns=["season", "race", "drv", "pace"])


def practice_pace(practice):
    """Each driver's long-run pace in each weekend, and the laps behind it."""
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
    stints = d.groupby(STINT, as_index=False).agg(
        time=("time", "median"), laps=("time", "size"), compound=("compound", "first"),
        life=("life", "mean"),
    )  # fmt: skip
    stints = stints[stints["laps"] >= MIN_RUN]
    # An older tyre came later in the run, on less fuel.
    stints = stints.assign(time=stints["time"] - FUEL_PER_LAP * stints["life"])

    same = ["season", "race", "session", "compound"]
    middle = stints.groupby(same)["time"].transform("median")
    gap = (stints["time"] - middle) / middle
    enough = stints.groupby(same)["drv"].transform("nunique") >= MIN_DRIVERS
    stints = stints.assign(sum=gap * stints["laps"])[enough & (gap.abs() < FAR)]
    totals = stints.groupby(RACE + ["drv"], as_index=False)[["sum", "laps"]].sum()
    return totals.assign(practice=totals["sum"] / totals["laps"])[
        RACE + ["drv", "practice", "laps"]
    ]


def table(weekends, measured, long_runs):
    """One row per driver per race: the three inputs, and the pace that then happened.

    `weekends` is results.weekends(). Form uses earlier races only.
    """
    d = weekends.merge(measured, on=RACE + ["drv"], how="left")
    d = d.merge(long_runs, on=RACE + ["drv"], how="left")
    d = d.sort_values(["season", "round"], ignore_index=True)
    gap = d["quali_gap"].fillna(NO_TIME)
    d["quali"] = gap - gap.groupby([d[c] for c in RACE]).transform("median")
    weight = d["laps"].fillna(0)
    d["practice"] = d["practice"].fillna(0) * weight / (weight + PRACTICE_PRIOR)

    def recent(values):
        return values.shift(1).ewm(halflife=FORM_HALF_LIFE, ignore_na=True).mean()

    own = d.groupby("drv")["pace"].transform(recent)
    # One number per team and race first, so a teammate's result today is never seen.
    teams = d.groupby(["team", *RACE], sort=False)["pace"].mean().reset_index()
    teams["team_form"] = teams.groupby("team")["pace"].transform(recent)
    team = d.merge(teams.drop(columns="pace"), on=["team", *RACE], how="left")["team_form"]
    d["form"] = own.fillna(team).fillna(d["quali"])
    return d


def fit(rows, inputs=INPUTS):
    """Weights for the inputs, and how far real pace has strayed from them.

    Uses absolute rather than squared error, so a few wrecked races do not matter much.
    """
    rows = rows[rows["pace"].abs() < FAR]
    if rows.empty:
        raise ValueError("no earlier races to learn pace from")
    x, y = rows[inputs].to_numpy(float), rows["pace"].to_numpy(float)
    weight = np.ones(len(rows))
    for _ in range(20):  # iteratively reweighted least squares
        coef = np.linalg.lstsq(x * weight[:, None], y * weight, rcond=None)[0]
        weight = 1 / np.sqrt(np.maximum(np.abs(y - x @ coef), 1e-3))
    spread = 1.4826 * np.median(np.abs(y - x @ coef))
    return dict(zip(inputs, coef, strict=True)), float(spread)


def predict(rows, coef):
    """Expected pace for each row, centred on the middle of each field."""
    pace = sum(rows[name] * weight for name, weight in coef.items())
    return pace - pace.groupby([rows[c] for c in RACE]).transform("median")
