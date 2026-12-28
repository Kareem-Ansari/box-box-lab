"""Score the qualifying model on seasons it did not learn from.

Three ways of ordering the drivers are compared:
    practice  fastest lap in the last practice session used (the plan's baseline)
    form      how driver and team qualified at earlier races
    model     practice and form together
"""

from pathlib import Path

import numpy as np
import pandas as pd

from boxbox import quali
from boxbox.clean import RACE

OUT = Path("results/quali")
FIRST_TEST = 2019  # 2018 has nothing earlier to learn from
HELD_BACK = 2025  # seasons from here on were not used to choose anything
MODELS = {"form": ["form", "team_form"], "model": quali.INPUTS}


def last_practice(rows, practice):
    """Each entry's gap in the last session before qualifying, using fastest laps only."""
    sprints = rows.loc[rows["sprint"], RACE].drop_duplicates()
    laps = quali.quick_laps(practice)
    sprint = laps.set_index(RACE).index.isin(sprints.set_index(RACE).index)
    laps = laps[~sprint | (laps["session"] == "Practice 1").to_numpy()]
    laps = laps[laps["session"] == laps.groupby(RACE)["session"].transform("max")]
    best = laps.groupby([*RACE, "drv"], as_index=False)["time"].min()
    fastest = best.groupby(RACE)["time"].transform("min")
    best = best.assign(gap=best["time"] / fastest - 1)[[*RACE, "drv", "gap"]]
    return rows[[*RACE, "drv"]].merge(best, on=[*RACE, "drv"], how="left")["gap"].to_numpy()


def walk_forward(rows, practice):
    """Predict every qualifying from FIRST_TEST on, learning from earlier seasons only."""
    rows = rows.assign(last=last_practice(rows, practice))
    blocks = []
    for season in sorted(rows.loc[rows["season"] >= FIRST_TEST, "season"].unique()):
        earlier = rows[rows["season"] < season]
        fitted = {name: quali.fit(earlier, inputs) for name, inputs in MODELS.items()}
        for _, here in rows[rows["season"] == season].groupby("round"):
            here = here.sort_values("drv")  # the rows arrive in finishing order
            block = here[["season", "round", "race", "drv", "position"]].copy()
            block["score_practice"] = here["last"].fillna(np.inf)
            for name, (weights, misses) in fitted.items():
                expected = quali.predict(here, weights)
                block[f"score_{name}"] = expected
                odds = quali.chances(expected, misses)
                block = block.assign(**{f"{k}_{name}": odds[k] for k in quali.PLACES})
                if name == "model":
                    for factor, part in quali.contributions(here, weights).items():
                        block[f"why_{factor}"] = part
            blocks.append(block)
    return pd.concat(blocks, ignore_index=True)


def order_scores(part, name):
    """How close one method's order came, averaged over qualifying sessions."""
    rows = []
    for _, race in part.groupby(["season", "round"]):
        place = race[f"score_{name}"].rank(method="first")
        rows.append(
            {
                "places off": (place - race["position"]).abs().mean(),
                "rank match": place.corr(race["position"].rank()),
                "pole right": float(race.loc[place.idxmin(), "position"] == 1),
                "Q3 right": float(((place <= 10) & (race["position"] <= 10)).sum()),
            }
        )
    return pd.DataFrame(rows).mean()


def summarise(predictions):
    """One row per period and method. Brier scores exist for the methods with odds."""
    seasons = predictions["season"]
    periods = {f"{FIRST_TEST}-{HELD_BACK - 1}": predictions[seasons < HELD_BACK]}
    for season in sorted(seasons[seasons >= HELD_BACK].unique()):
        periods[str(season)] = predictions[seasons == season]
    rows = []
    for period, part in periods.items():
        if part.empty:
            continue
        for name in ["practice", *MODELS]:
            row = {"period": period, "method": name, **order_scores(part, name)}
            for target, count in quali.PLACES.items():
                if f"{target}_{name}" in part:
                    happened = part["position"] <= count
                    row[f"{target} Brier"] = ((part[f"{target}_{name}"] - happened) ** 2).mean()
            rows.append(row)
    return pd.DataFrame(rows)


def reliability(predictions):
    """For bands of predicted chance, how often the thing actually happened."""
    edges = [0, 0.05, 0.1, 0.2, 0.35, 0.5, 0.7, 0.9, 1.0]
    rows = []
    for target, count in quali.PLACES.items():
        chance = predictions[f"{target}_model"]
        happened = predictions["position"] <= count
        for band, part in chance.groupby(pd.cut(chance, edges, include_lowest=True), observed=True):
            rows.append(
                {
                    "target": target,
                    "said": f"{max(band.left, 0):.0%}-{band.right:.0%}",
                    "cases": len(part),
                    "average said": part.mean(),
                    "happened": happened[part.index].mean(),
                }
            )
    return pd.DataFrame(rows)


def backtest():
    """Score the model and its baselines, and write the results to OUT."""
    rows = quali.load()
    predictions = walk_forward(rows, pd.read_parquet("data/practice.parquet"))
    summary, bands = summarise(predictions), reliability(predictions)
    weights, _ = quali.fit(rows)

    OUT.mkdir(parents=True, exist_ok=True)
    predictions.to_parquet(OUT / "backtest_predictions.parquet", index=False)
    summary.to_csv(OUT / "backtest_summary.csv", index=False)
    bands.to_csv(OUT / "reliability.csv", index=False)

    print(summary.round(4).to_string(index=False, na_rep="-"))
    print("\nWhen the model gave a chance, how often it happened:")
    print(bands.round(3).to_string(index=False))
    print("\nWeights fitted on every season:")
    print({name: round(float(weight), 2) for name, weight in weights.items()})
