"""Export the qualifying predictions and race odds that the web page shows.

    python -m boxbox web-export     # -> site/data/predictions.json

The page shows past races beside what happened, so every prediction here comes from the
backtests: each one is fitted and fed with only what was known before it.

Of the real results, only two things per session are written out: who came first, and
where each model's favourite ended up. Full classifications and starting grids are left out
on purpose, to publish as little of the championship's results as the page needs.

The weekend in progress is included as soon as it has practice laps (see live.py). It has
predictions and no result, and is left out of the scores until its race is official.

Each driver also gets a "why": for each factor, a level from -2 (counts heavily against them)
to +2 (counts heavily for them). Levels, not numbers, because the starting order is one of the
factors and is not published.

Predictions are listed under a model id. Adding a second model is another entry there,
and in site/js/models.js, which names them.
"""

import numpy as np
import pandas as pd

from boxbox import live, quali, quali_backtest, race, results, web_scorecard

FIRST_SEASON = min(race.TEST_YEARS)  # the first season the page shows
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
    """The real winner and where the favourite came. `here` has the favourite first.

    None if the session has no result yet.
    """
    if here[column].isna().all():
        return None
    winner = here.loc[here[column] == 1, "driverId"]
    place = here[column].iloc[0]
    return {
        "winner": None if winner.empty else winner.iloc[0],
        "favourite": None if pd.isna(place) else int(place),  # None: did not finish
    }


def levels(here, factors):
    """Each factor as -2 to +2 for every driver of one session, against the field.

    The yardstick is how much the whole field differs overall, so a factor that hardly
    matters stays near 0 for everyone.
    """
    parts = here[[f"why_{name}" for name in factors]].to_numpy(float)
    parts = parts - parts.mean(axis=0)
    spread = parts.sum(axis=1).std() or 1.0
    size = parts / spread
    found = np.sign(size) * ((np.abs(size) > 0.2).astype(int) + (np.abs(size) > 0.75))
    return found.astype(int).tolist()


def quali_weekends(predictions, rows):
    """Each qualifying session: the model's order and chances, and the outcome.

    `predictions` is quali_backtest.walk_forward() and `rows` the table it came from.
    """
    keys = ["season", "round", "drv"]
    d = predictions.merge(rows[[*keys, "driverId", "team", "has_practice"]], on=keys)
    d = d[d["season"] >= FIRST_SEASON]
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
                        "why": why,
                    }
                    for x, why in zip(here.itertuples(), levels(here, quali.FACTORS), strict=True)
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
                        "why": why,
                    }
                    for x, why in zip(here.itertuples(), levels(here, race.FACTORS), strict=True)
                ]
            },
        }
    return races


def quali_record(predictions):
    """How often each way of predicting qualifying was right, season by season."""
    record = []
    for season in sorted(predictions.loc[predictions["season"] >= FIRST_SEASON, "season"].unique()):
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
    for season in sorted(predictions["year"].unique()):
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


def official(predictions, season_column, completed):
    """Only the weekends whose race has an official result: the ones that are scored."""
    keys = zip(predictions[season_column], predictions["round"], strict=True)
    return predictions[[key in completed for key in keys]]


def next_race(races, completed, shown):
    """The first race still to come that has no predictions yet, or None."""
    for x in live.upcoming(races, completed).itertuples():
        if (x.season, x.round) not in shown:
            when = None
            if pd.notna(x.qualifyingDate):
                clock = x.qualifyingTime if pd.notna(x.qualifyingTime) else "12:00"
                when = f"{x.qualifyingDate}T{clock}Z"  # F1DB times are UTC
            return {
                "season": int(x.season),
                "round": int(x.round),
                "name": x.race,
                "qualifying": when,
            }
    return None


def load_inputs():
    """What build() works from: results, practice laps and the weekend in progress."""
    return {
        "entries": results.qualifying(quali.FIRST_SEASON),
        "started": results.load(race.FIRST_RATING_YEAR),
        "practice": pd.read_parquet("data/practice.parquet"),
        "fetched": live.load(),
    }


def replay_inputs(season, name, stage):
    """The inputs as they would have been part way through a past weekend.

    Everything from that weekend's result onwards is thrown away, and its qualifying is
    read from lap times exactly as for a live one.
    """
    inputs = load_inputs()
    races = live.calendar()
    here = races[(races["season"] == season) & (races["race"] == name)]
    if here.empty:
        raise ValueError(f"no {name!r} in {season}")
    round_ = here["round"].iloc[0]

    def before(table, year, column):
        earlier = table[year] < season
        return table[earlier | ((table[year] == season) & (table[column] < round_))]

    practice = inputs["practice"]
    past = races[
        (races["season"] < season) | ((races["season"] == season) & (races["round"] <= round_))
    ]
    practice = practice.merge(past[["season", "race"]], on=["season", "race"])
    fetched = live.fetch([(season, name)])
    if stage == "practice":  # sprint qualifying comes before qualifying, so it stays
        for weekend in fetched:
            weekend["sessions"].pop(live.QUALIFYING, None)
    return {
        "entries": before(inputs["entries"], "season", "round"),
        "started": before(inputs["started"], "year", "round"),
        "practice": practice,
        "fetched": fetched,
    }


def build(inputs=None):
    """Run both backtests on the downloaded data and collect what the page shows."""
    inputs = inputs or load_inputs()
    practice, started = inputs["practice"], inputs["started"]
    completed = set(zip(started["year"], started["round"], strict=True))
    entries, started, provisional = live.add(
        inputs["entries"], started, practice, inputs["fetched"]
    )
    rows = quali.table(entries, practice)
    quali_predictions = quali_backtest.walk_forward(rows, practice)
    table = race.features(started)
    years = [year for year in table["year"].unique() if year >= FIRST_SEASON]
    race_predictions = race.walk_forward(table, years)

    keys = list(zip(started["year"], started["round"], started["driverId"], strict=True))
    teams = dict(zip(keys, started["constructorId"], strict=True))
    races = live.calendar()
    race_names = races.set_index(["season", "round"])["race"].to_dict()
    weekends = combine(
        quali_weekends(quali_predictions, rows),
        race_weekends(race_predictions, teams),
        race_names,
    )
    for weekend in weekends:
        weekend["provisional"] = (weekend["season"], weekend["round"]) in provisional
    shown = {(w["season"], w["round"]) for w in weekends}
    weights, _ = quali.fit(rows)
    scored_quali = official(quali_predictions, "season", completed)
    scored_races = official(race_predictions, "year", completed)
    return {
        "drivers": names("f1db-drivers.csv", ids_used(weekends, "driver")),
        "teams": names("f1db-constructors.csv", ids_used(weekends, "team")),
        "weekends": weekends,
        "next": next_race(races, completed, shown),
        "record": {
            "quali": quali_record(scored_quali),
            "race": race_record(scored_races),
            "raceScores": race_scores(scored_races),
        },
        "scorecard": web_scorecard.build(scored_quali, scored_races, FIRST_SEASON),
        "qualiWeights": {name: round(float(weight), 2) for name, weight in weights.items()},
    }
