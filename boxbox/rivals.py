"""Other models for the race odds, which visitors to the site can switch to.

    forest  a random forest
    blend   the average of that forest and a logistic regression

Both see what the model in use sees (see race.py) and three things more: the qualifying gap,
race pace in earlier races and this weekend's practice long runs (see pace.py). They are
fitted and scored the same walk-forward way. Neither replaced the model in use: see "Other
model types tried" in docs/race-model.md.
"""

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier

from boxbox import pace, race
from boxbox.clean import add_context

MODELS = ["forest", "blend"]
COLUMNS = race.MODELS["rating"] + pace.INPUTS
# The settings the models were tried with, and not tuned since.
FOREST = {"n_estimators": 200, "min_samples_leaf": 20, "max_features": 0.5, "random_state": 0}
FAR = 0.04  # a pace input further than this from the field counts as this much
SURE = 0.002  # a forest may say 0 or 1, which nothing before a race is


def features(table, qualified, codes, race_names, laps, practice):
    """`table` from race.features() with the three pace inputs added.

    `qualified` is results.qualifying(), `codes` maps driver ids to the lap data's three
    letters, `race_names` is results.race_names(), and `laps` and `practice` are the
    downloaded race and practice laps. No input uses anything from the race it describes.
    """
    starters = table[["year", "round", "driverId", "constructorId"]].rename(
        columns={"year": "season", "constructorId": "team"}
    )
    gaps = qualified[["season", "round", "driverId", "gap"]].rename(columns={"gap": "quali_gap"})
    starters = starters.merge(gaps, on=["season", "round", "driverId"], how="left")
    starters = starters.merge(race_names, left_on=["season", "round"], right_on=["year", "round"])
    starters = starters.drop(columns="year").assign(drv=starters["driverId"].map(codes))

    known = pace.table(starters, pace.race_pace(add_context(laps)), pace.practice_pace(practice))
    known = known[["season", "round", "driverId", *pace.INPUTS]].rename(columns={"season": "year"})
    out = table.merge(known, on=["year", "round", "driverId"], how="left", validate="one_to_one")
    out[pace.INPUTS] = out[pace.INPUTS].clip(-FAR, FAR).fillna(0.0)  # 0: like the rest
    return out


def fit_predict(table, number):
    """Fit on races before race `number`, then predict it: {model: {target: chances}}."""
    finished = table.groupby("race")["finish"].transform("count") > 0
    earlier = (table["race"] < number) & (table["year"] >= race.FIRST_TRAIN_YEAR)
    train, test = table[earlier & finished], table[table["race"] == number]
    weights = 0.5 ** ((number - train["race"].to_numpy()) / race.TRAIN_HALF_LIFE)
    mean, std = train[COLUMNS].mean().to_numpy(), train[COLUMNS].std().to_numpy() + 1e-12
    learn = (train[COLUMNS].to_numpy() - mean) / std
    ask = (test[COLUMNS].to_numpy() - mean) / std

    def design(rows):
        return np.column_stack([np.ones(len(rows)), rows])

    odds = {name: {} for name in MODELS}
    for target, places in race.TARGETS.items():
        happened = train[target].to_numpy()
        total = min(places, len(test) - 1)
        forest = RandomForestClassifier(**FOREST)
        forest.fit(learn, happened, sample_weight=weights / weights.mean())
        said = np.clip(forest.predict_proba(ask)[:, 1], SURE, 1 - SURE)
        odds["forest"][target] = race.shift_to_sum(np.log(said / (1 - said)), total)
        beta = race.fit_logistic(design(learn), happened, weights)
        logistic = race.shift_to_sum(design(ask) @ beta, total)
        odds["blend"][target] = (logistic + odds["forest"][target]) / 2
    for chances in odds.values():
        # A podium can never be less likely than a win, nor points than a podium.
        chances["podium"] = np.maximum(chances["podium"], chances["win"])
        chances["points"] = np.maximum(chances["points"], chances["podium"])
    return odds


def walk_forward(table, years=race.TEST_YEARS):
    """Predict every race of `years`, each from the races before it only.

    `table` comes from features(). The columns are named like race.walk_forward()'s.
    """
    blocks = []
    for number in sorted(table[table["year"].isin(years)]["race"].unique()):
        block = table[table["race"] == number][["race", "year", "round", "driverId"]].copy()
        for model, chances in fit_predict(table, number).items():
            for target in race.TARGETS:
                block[f"p_{target}_{model}"] = chances[target]
        blocks.append(block)
    return pd.concat(blocks, ignore_index=True)
