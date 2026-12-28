"""Fuel-corrected linear tyre wear.

    python -m boxbox tyre   # data/laps.parquet -> results/tyre/fuel.csv, wear.csv,
                            #                      estimates_next_season.csv

Model, fitted to each dry race:
    lap time = driver pace + compound offset + wear[compound] * tyre age + fuel[season] * lap

What can be predicted for a race that has not happened is the "net" change per lap
on a tyre (wear + fuel). It is taken from the same circuit over the last few
seasons, pulled towards the all-circuit average when there is little data.
"""

from pathlib import Path

import numpy as np
import pandas as pd

from boxbox.clean import DRY, RACE, add_context, clean

OUT = Path("results/tyre")
MIN_LAPS = 30  # fewest laps to trust one race's slope for a compound
SLOW = 1.07  # drop laps over 107% of the race median (spins, damage)
YEARS = 3  # seasons of circuit history to use
PRIOR_LAPS = 200  # strength of the pull towards the all-circuit average
FIRST_SEASON = 2019  # 2018 used different compound names

SAME_CIRCUIT = {
    "Mexican Grand Prix": "Mexico City Grand Prix",
    "Brazilian Grand Prix": "São Paulo Grand Prix",
    "Styrian Grand Prix": "Austrian Grand Prix",
    "70th Anniversary Grand Prix": "British Grand Prix",
}


def circuit(season, race):
    """A name for the track, so that history follows the track, not the race title."""
    if season >= 2026:  # the Spanish GP moved to Madrid; Barcelona kept its own race
        if race == "Spanish Grand Prix":
            return "Madrid"
        if race == "Barcelona Grand Prix":
            return "Spanish Grand Prix"
    return SAME_CIRCUIT.get(race, race)


def prepare(laps, gap=1.5):
    """Clean, dry-race, dry-tyre laps. Takes the output of add_context."""
    d = clean(laps, gap)
    d = d[~d["wet_race"] & d["compound"].isin(DRY) & d["life"].notna()]
    d = d[d["time"] <= SLOW * d.groupby(RACE)["time"].transform("median")]
    return d.astype({"compound": str})


def design(race):
    """Columns for driver pace, compound offset and wear slope in one race."""
    drivers = pd.get_dummies(race["drv"], dtype=float)
    compounds = pd.get_dummies(race["compound"], dtype=float)
    wear = compounds.mul(race["life"].to_numpy(), axis=0).add_prefix("wear_")
    return pd.concat([drivers, compounds.iloc[:, 1:], wear], axis=1)


def without(X, y):
    """What is left of y after removing everything X can explain."""
    return y - X @ np.linalg.lstsq(X, y, rcond=None)[0]


def fit_fuel(d):
    """One fuel effect per season (seconds per lap), pooled over its races.

    This also absorbs the track getting faster as rubber goes down.
    """
    sums = {}
    for (season, _), race in d.groupby(RACE):
        X = design(race).to_numpy()
        lap = without(X, race["lap"].to_numpy(float))
        time = without(X, race["time"].to_numpy(float))
        num, den = sums.get(season, (0.0, 0.0))
        sums[season] = (num + lap @ time, den + lap @ lap)
    return {season: num / den for season, (num, den) in sums.items()}


def fit_wear(d, fuel):
    """Wear and net change (seconds per lap) for each race and compound."""
    rows = []
    for (season, name), race in d.groupby(RACE):
        X = design(race)
        y = race["time"].to_numpy(float) - fuel[season] * race["lap"].to_numpy(float)
        coef = pd.Series(np.linalg.lstsq(X.to_numpy(), y, rcond=None)[0], index=X.columns)
        for compound, laps in race["compound"].value_counts().items():
            if laps >= MIN_LAPS:
                wear = coef[f"wear_{compound}"]
                rows.append(
                    (season, name, circuit(season, name), compound, laps, wear, wear + fuel[season])
                )
    columns = ["season", "race", "circuit", "compound", "laps", "wear", "net"]
    return pd.DataFrame(rows, columns=columns)


def estimate(wear, season, track, compound):
    """Expected net change per lap, using only seasons before `season`.

    Returns None if the compound was not raced in that window.
    """
    first = max(FIRST_SEASON, season - YEARS)
    past = wear[
        (wear["season"] >= first) & (wear["season"] < season) & (wear["compound"] == compound)
    ]
    if past.empty:
        return None
    average = np.average(past["net"], weights=past["laps"])
    here = past[past["circuit"] == track]
    total = (here["net"] * here["laps"]).sum() + PRIOR_LAPS * average
    return float(total / (here["laps"].sum() + PRIOR_LAPS))


def next_season_estimates(wear, season):
    """One row per circuit and compound, ready for the pit window model."""
    rows = []
    for track in sorted(wear["circuit"].unique()):
        for compound in ["SOFT", "MEDIUM", "HARD"]:
            value = estimate(wear, season, track, compound)
            if value is not None:
                rows.append((season, track, compound, value))
    return pd.DataFrame(rows, columns=["season", "circuit", "compound", "net_s_per_lap"])


def fit():
    """Fit the model to all downloaded races and write the results to OUT."""
    OUT.mkdir(parents=True, exist_ok=True)
    d = prepare(add_context(pd.read_parquet("data/laps.parquet")))
    fuel = fit_fuel(d)
    wear = fit_wear(d, fuel)
    pd.Series(fuel, name="seconds_per_lap").rename_axis("season").to_csv(OUT / "fuel.csv")
    wear.to_csv(OUT / "wear.csv", index=False)
    upcoming = next_season_estimates(wear, int(wear["season"].max()) + 1)
    upcoming.to_csv(OUT / "estimates_next_season.csv", index=False)
    print(
        f"Fitted {d.groupby(RACE).ngroups} dry races. Wrote fuel, wear and "
        f"{len(upcoming)} next-season estimates to {OUT}/."
    )
