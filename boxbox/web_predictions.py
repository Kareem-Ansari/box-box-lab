"""Export the qualifying predictions and race odds that the web page shows.

    python -m boxbox web-export     # -> site/data/predictions.json

The page shows past races beside what happened, so every prediction here comes from the
backtests: each one is fitted and fed with only what was known before it.

Of the real results, only two things per session are written out: who came first, and
where each model's favourite ended up. Full classifications and starting grids are left out
on purpose, to publish as little of the championship's results as the page needs.

Predictions are listed under a model id. Adding a second model is another entry there,
and in site/js/models.js, which names them.
"""

import pandas as pd

from boxbox import quali, quali_backtest, race, results

SEASONS = race.TEST_YEARS  # both models are scored on these
QUALI_MODEL = "practice-form"
RACE_MODEL = "grid-ratings"
# The names the backtests use, and the ids the page uses. The first is the one shown.
QUALI_COMPARED = {"model": QUALI_MODEL, "form": "recent-form", "practice": "last-practice"}
RACE_COMPARED = {"rating": RACE_MODEL, "grid": "grid-only"}


def names(table_name, ids, path=results.ARCHIVE):
    """Full names for F1DB driver or team ids."""
    table = results.read_table(table_name, path).set_index("id")["name"]
    return {i: table[i] for i in sorted(ids)}


def outcome(here, column):
    """The real winner and where the favourite came. `here` has the favourite first."""
    winner = here.loc[here[column] == 1, "driverId"]
    place = here[column].iloc[0]
    return {
        "winner": None if winner.empty else winner.iloc[0],
        "favourite": None if pd.isna(place) else int(place),  # None: did not finish
    }


def quali_weekends(predictions, rows):
    """Each qualifying session: the model's order and chances, and the outcome.

    `predictions` is quali_backtest.walk_forward() and `rows` the table it came from.
    """
    keys = ["season", "round", "drv"]
    d = predictions.merge(rows[[*keys, "driverId", "team", "has_practice"]], on=keys)
    d = d[d["season"].isin(SEASONS)]
    sessions = {}
    for key, here in d.groupby(["season", "round"]):
        # Ties are broken by name, never by where the driver really finished.
        here = here.sort_values(["score_model", "driverId"])
        sessions[key] = {
            "entries": {
                x.driverId: {"team": x.team, "practice": bool(x.has_practice)}
                for x in here.itertuples()
            },
            "results": {QUALI_MODEL: outcome(here, "position")},
            "predictions": {
                QUALI_MODEL: [
                    {
                        "driver": x.driverId,
                        "chances": [
                            round(float(p), 4) for p in (x.pole_model, x.top3_model, x.q3_model)
                        ],
                    }
                    for x in here.itertuples()
                ]
            },
        }
    return sessions


def race_weekends(predictions, teams):
    """Each race: the odds, favourite first, and the outcome.

    `predictions` is race.walk_forward(). `teams` gives each driver's team,
    keyed by (year, round, driverId).
    """
    races = {}
    for key, here in predictions.groupby(["year", "round"]):
        here = here.sort_values(
            ["p_win_rating", "p_podium_rating", "driverId"], ascending=[False, False, True]
        )
        races[key] = {
            "entries": {d: {"team": teams[(*key, d)]} for d in here["driverId"]},
            "results": {RACE_MODEL: outcome(here, "finish")},
            "predictions": {
                RACE_MODEL: [
                    {
                        "driver": x.driverId,
                        "chances": [
                            round(float(p), 4)
                            for p in (x.p_win_rating, x.p_podium_rating, x.p_points_rating)
                        ],
                    }
                    for x in here.itertuples()
                ]
            },
        }
    return races


def quali_record(predictions):
    """How often each way of predicting qualifying was right, season by season."""
    record = []
    for season in SEASONS:
        part = predictions[predictions["season"] == season]
        if part.empty:
            continue
        sessions = part["round"].nunique()
        models = {}
        for name, model in QUALI_COMPARED.items():
            scores = quali_backtest.order_scores(part, name)
            models[model] = {
                "poleRight": round(float(scores["pole right"]) * sessions),
                "top10Right": round(float(scores["Q3 right"]), 1),
                "placesOff": round(float(scores["places off"]), 2),
            }
            if f"pole_{name}" in part:
                brier = ((part[f"pole_{name}"] - (part["position"] == 1)) ** 2).mean()
                models[model]["poleBrier"] = round(float(brier), 4)
        record.append(
            {
                "season": int(season),
                "sessions": int(sessions),
                # Seasons before this one helped choose what goes into the model.
                "unseen": bool(season >= quali_backtest.HELD_BACK),
                "models": models,
            }
        )
    return record


def race_record(predictions):
    """How often each model's favourites came through, season by season."""
    record = []
    for season in SEASONS:
        part = predictions[predictions["year"] == season]
        if part.empty:
            continue
        races = part["round"].nunique()
        models = {}
        for name, model in RACE_COMPARED.items():
            totals = dict.fromkeys(race.TARGETS, 0.0)
            for _, here in part.groupby("round"):
                for target, places in race.TARGETS.items():
                    picks = here.nlargest(places, f"p_{target}_{name}")
                    totals[target] += picks[target].sum()
            models[model] = {
                "winnerRight": int(totals["win"]),
                "podiumRight": round(float(totals["podium"]) / races, 1),
                "pointsRight": round(float(totals["points"]) / races, 1),
            }
        record.append({"season": int(season), "races": int(races), "models": models})
    return record


def race_scores(predictions):
    """Log loss over every season shown, with a 95% interval for the difference."""
    summary = race.summarise(predictions)
    pooled = summary[summary["period"] == summary["period"].iloc[-1]]
    return [
        {
            "target": x.target,
            "model": round(float(x.logloss_rating), 4),
            "baseline": round(float(x.logloss_grid), 4),
            "low": round(float(x.diff_lo), 4),
            "high": round(float(x.diff_hi), 4),
        }
        for x in pooled.itertuples()
    ]


def combine(sessions, races, race_names):
    """One entry per weekend that has a qualifying prediction, race odds or both."""
    return [
        {
            "season": int(season),
            "round": int(round_),
            "name": race_names[(season, round_)],
            "quali": sessions.get((season, round_)),
            "race": races.get((season, round_)),
        }
        for season, round_ in sorted(sessions.keys() | races.keys())
    ]


def ids_used(weekends, key):
    """Every driver or team id that appears in the weekends."""
    found = set()
    for weekend in weekends:
        for part in (weekend["quali"], weekend["race"]):
            if part:
                for driver, entry in part["entries"].items():
                    found.add(driver if key == "driver" else entry["team"])
    return found


def build():
    """Run both backtests on the downloaded data and collect what the page shows."""
    rows = quali.load()
    quali_predictions = quali_backtest.walk_forward(rows, pd.read_parquet("data/practice.parquet"))
    race_predictions = race.walk_forward(race.load_features())

    started = results.load(min(SEASONS))
    keys = list(zip(started["year"], started["round"], started["driverId"], strict=True))
    teams = dict(zip(keys, started["constructorId"], strict=True))
    race_names = results.race_names().set_index(["year", "round"])["race"].to_dict()
    weekends = combine(
        quali_weekends(quali_predictions, rows),
        race_weekends(race_predictions, teams),
        race_names,
    )
    weights, _ = quali.fit(rows)
    return {
        "drivers": names("f1db-drivers.csv", ids_used(weekends, "driver")),
        "teams": names("f1db-constructors.csv", ids_used(weekends, "team")),
        "weekends": weekends,
        "record": {
            "quali": quali_record(quali_predictions),
            "race": race_record(race_predictions),
            "raceScores": race_scores(race_predictions),
        },
        "qualiWeights": {name: round(float(weight), 2) for name, weight in weights.items()},
    }
