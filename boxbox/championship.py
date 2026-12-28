"""Championship odds: play the rest of a season thousands of times and count who wins.

For the standings after any round:
    1. Rate every driver and car on the races so far (the form ratings in race.py).
    2. Turn the ratings into one strength per driver, with two weights learned from the
       finishing orders of earlier races.
    3. Simulate every race and sprint still on the calendar. Each car's speed wanders a
       little from one race to the next, both team cars with it, and cars break down.
    4. Add the points to the real standings and break ties the way the rules do.

A driver's title chance is the share of simulated seasons they win. Nothing from after
the chosen round is used, except which races are on the calendar.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from boxbox import race, results

OUT = Path("results/championship")

# Chosen on 2019-2024 only. See docs/championship.md.
DRIFT = 0.2  # how far a car's speed wanders between races, in strength units
SPRINT_RETIREMENT = 0.5  # a sprint is shorter, so about half as many cars stop

SIMULATIONS = 10_000
SEED = 0
FIRST_SEASON = 2019  # the weights need at least one earlier season to learn from
TEST_SEASONS = [2022, 2023, 2024, 2025, 2026]
HELD_BACK = 2025  # no setting was chosen on this season or later
TOP = 10  # places-off scores cover the drivers or teams who finished this high
COUNTBACK = 4  # ties on points go to most wins, then 2nds, 3rds and 4ths
RACE_POINTS = np.array([25, 18, 15, 12, 10, 8, 6, 4, 2, 1])
SPRINT_POINTS = np.arange(8, 0, -1)
SPRINT_POINTS_2021 = np.array([3, 2, 1])
FASTEST_LAP_SEASONS = range(2019, 2025)  # one extra point, for a top ten finisher
NOT_ENTERED = ["DNQ", "DNPQ", "EX"]
KINDS = ["drivers", "teams"]


@dataclass
class Standing:
    """A championship as it stands: points and high finishes so far, by id."""

    ids: list
    points: np.ndarray
    places: np.ndarray  # (entrant, COUNTBACK): how many 1sts, 2nds, ...
    order: dict  # id -> official position, for those the standings list


@dataclass
class Field:
    """Everything known after one round that the simulation needs."""

    season: int
    drivers: Standing
    teams: Standing
    entry_driver: np.ndarray  # for each car still racing: its row in `drivers`
    entry_team: np.ndarray  # and its row in `teams`
    strength: np.ndarray
    retirement: np.ndarray  # chance of not finishing a race
    races_left: list  # one entry per weekend: True if it also has a sprint


class History:
    """Results, standings and calendar from F1DB, and the form ratings after each race."""

    def __init__(self, path=results.ARCHIVE):
        self.path = path
        self.results = results.load(race.FIRST_RATING_YEAR, path)
        everyone = results.read_table(results.RACE_RESULTS, path)
        self.entries = everyone[~everyone["positionText"].isin(NOT_ENTERED)]
        self.driver_table = results.read_table("f1db-races-driver-standings.csv", path)
        self.team_table = results.read_table("f1db-races-constructor-standings.csv", path)
        self.calendar = results.read_table("f1db-races.csv", path)
        self.table = race.features(self.results)
        self.ratings = dict(self._walk())
        self._weights = {}

    def _walk(self):
        """The driver, car and retirement ratings as they stood after every race."""
        driver = race.Rating(race.DRIVER_HALF_LIFE, race.PRIOR_SCORE)
        car = race.Rating(race.CAR_HALF_LIFE, race.PRIOR_SCORE)
        retirement = race.Rating(race.RETIREMENT_HALF_LIFE, race.PRIOR_RETIREMENT_RATE)
        season = None
        for (year, round_), here in self.results.groupby(["year", "round"]):
            if year != season:
                season = year
                kept = race.CAR_KEPT_INTO_2026 if year == 2026 else race.CAR_KEPT_OVER_WINTER
                driver.new_season(race.DRIVER_KEPT_OVER_WINTER)
                car.new_season(kept)
                retirement.new_season(kept)
            race.record(here, driver, car, retirement)
            entry = self.entries[(self.entries["year"] == year) & (self.entries["round"] == round_)]
            entry = entry.drop_duplicates("driverId")
            yield (
                (int(year), int(round_)),
                {
                    "drivers": entry["driverId"].tolist(),
                    "teams": entry["constructorId"].tolist(),
                    "driver": np.array([driver.get(x) for x in entry["driverId"]]),
                    "car": np.array([car.get(x) for x in entry["constructorId"]]),
                    "retirement": np.array([retirement.get(x) for x in entry["constructorId"]]),
                },
            )

    def seasons(self):
        return sorted({year for year, _ in self.ratings if year >= FIRST_SEASON})

    def rounds(self, season):
        """The rounds of a season that have results."""
        return sorted(round_ for year, round_ in self.ratings if year == season)

    def complete(self, season):
        calendar = self.calendar[self.calendar["year"] == season]
        return bool(self.rounds(season)[-1] >= calendar["round"].max())

    def weights(self, season, round_):
        """How much driver form and car form count, learned from the races so far."""
        here = self.table[(self.table["year"] == season) & (self.table["round"] == round_)]
        upto = int(here["race"].iloc[0]) + 1
        if upto not in self._weights:
            self._weights[upto] = fit_ranking(self.table, upto)
        return self._weights[upto]

    def standing(self, table, key, season, round_, extra):
        """The official standings after a round, with `extra` ids added on zero points."""
        here = table[(table["year"] == season) & (table["round"] == round_)]
        points = here.groupby(key)["points"].sum()  # a team can have one row per engine
        ids = sorted(set(points.index) | set(extra))
        done = self.results[(self.results["year"] == season) & (self.results["round"] <= round_)]
        places = np.zeros((len(ids), COUNTBACK))
        row = {name: i for i, name in enumerate(ids)}
        for name, place in zip(done[key], done["positionNumber"], strict=True):
            if place <= COUNTBACK and name in row:
                places[row[name], int(place) - 1] += 1
        order = here.groupby(key)["positionDisplayOrder"].min()
        return Standing(ids, points.reindex(ids).fillna(0).to_numpy(float), places, order.to_dict())

    def field(self, season, round_):
        """The championship after `round_`, as it could be known then."""
        now = self.ratings[(season, round_)]
        drivers = self.standing(self.driver_table, "driverId", season, round_, now["drivers"])
        teams = self.standing(self.team_table, "constructorId", season, round_, now["teams"])
        driver_weight, car_weight = self.weights(season, round_)
        strength = driver_weight * (now["driver"] - now["driver"].mean())
        strength = strength + car_weight * (now["car"] - now["car"].mean())
        calendar = self.calendar[
            (self.calendar["year"] == season) & (self.calendar["round"] > round_)
        ].sort_values("round")
        return Field(
            season=season,
            drivers=drivers,
            teams=teams,
            entry_driver=np.array([drivers.ids.index(x) for x in now["drivers"]]),
            entry_team=np.array([teams.ids.index(x) for x in now["teams"]]),
            strength=strength,
            retirement=now["retirement"],
            races_left=calendar["sprintRaceDate"].notna().tolist(),
        )


def ranking_loss(weights, inputs, present, race_weights):
    """Plackett-Luce loss of finishing orders, with its gradient.

    `inputs` is (races, places, inputs) in finishing order and `present` marks the places
    filled. The winner is drawn from the whole field with chances proportional to
    exp(strength), then 2nd from those left, and so on.
    """
    strength = np.where(present, inputs @ weights, -np.inf)
    # log of the sum of exp(strength) over this finisher and everyone behind
    behind = np.logaddexp.accumulate(strength[:, ::-1], axis=1)[:, ::-1]
    strength, behind = np.where(present, strength, 0), np.where(present, behind, 0)
    loss = -np.sum(race_weights[:, None] * np.where(present, strength - behind, 0))
    picked = np.cumsum(np.where(present, np.exp(-behind), 0), axis=1)
    slope = -race_weights[:, None] * np.where(present, 1 - np.exp(strength) * picked, 0)
    gradient = np.einsum("ij,ijk->k", slope, inputs)
    penalty = race.RIDGE * weights
    return loss + 0.5 * weights @ penalty, gradient + penalty


def fit_ranking(table, upto):
    """Weights for driver form and car form, from races numbered below `upto`.

    Recent races count more. Cars that did not finish are left out, because retirements
    are simulated separately.
    """
    past = table[(table["race"] < upto) & (table["year"] >= race.FIRST_TRAIN_YEAR)]
    past = past[past["finish"].notna()]
    groups = [(number, here.sort_values("finish")) for number, here in past.groupby("race")]
    longest = max(len(here) for _, here in groups)
    inputs = np.zeros((len(groups), longest, 2))
    present = np.zeros((len(groups), longest), dtype=bool)
    for i, (_, here) in enumerate(groups):
        inputs[i, : len(here)] = here[["driver", "car"]].to_numpy()
        present[i, : len(here)] = True
    ages = upto - np.array([number for number, _ in groups])
    race_weights = 0.5 ** (ages / race.TRAIN_HALF_LIFE)
    fitted = minimize(
        ranking_loss,
        np.zeros(2),
        args=(inputs, present, race_weights),
        jac=True,
        method="BFGS",
    )
    return fitted.x


def sprint_points(season):
    return SPRINT_POINTS_2021 if season == 2021 else SPRINT_POINTS


def final_positions(points, places, random):
    """Each entrant's final position (1 is champion) in every simulated season.

    `points` is (seasons, entrants) and `places` (seasons, entrants, COUNTBACK).
    A tie that survives the countback is settled at random.
    """
    key = np.round(points * 2).astype(np.int64)  # half points are possible
    for column in range(places.shape[2]):
        key = key * 100 + places[..., column].astype(np.int64)
    order = np.lexsort((random.random(key.shape), -key), axis=1)
    return np.argsort(order, axis=1) + 1


def simulate(field, simulations=SIMULATIONS, seed=SEED):
    """Play out the rest of the season. Returns final positions for drivers and teams."""
    random = np.random.default_rng(seed)
    cars = len(field.strength)
    rows = np.arange(simulations)[:, None]
    teams_racing, team_of = np.unique(field.entry_team, return_inverse=True)
    wander = np.zeros((simulations, len(teams_racing)))
    points = [np.tile(s.points, (simulations, 1)) for s in (field.drivers, field.teams)]
    places = [np.tile(s.places, (simulations, 1, 1)) for s in (field.drivers, field.teams)]
    owners = (field.entry_driver, field.entry_team)

    def run(scale, retirement):
        """One event: the finishing order, and who was still running."""
        nonlocal wander
        # Sorting strength plus Gumbel noise draws a Plackett-Luce finishing order.
        score = field.strength + wander[:, team_of] + random.gumbel(size=(simulations, cars))
        finished = random.random((simulations, cars)) >= field.retirement * retirement
        order = np.argsort(-np.where(finished, score, -np.inf), axis=1)
        scorers = order[:, : len(scale)]
        counted = np.take_along_axis(finished, scorers, axis=1)
        for total, owner in zip(points, owners, strict=True):
            np.add.at(total, (rows, owner[scorers]), scale[: scorers.shape[1]] * counted)
        return order, finished

    for has_sprint in field.races_left:
        wander = wander + random.normal(0, DRIFT, wander.shape)
        if has_sprint:
            run(sprint_points(field.season), SPRINT_RETIREMENT)
        order, finished = run(RACE_POINTS, 1.0)
        for column in range(min(COUNTBACK, cars)):
            car = order[:, column]
            for count, owner in zip(places, owners, strict=True):
                np.add.at(count, (rows[:, 0], owner[car], column), finished[rows[:, 0], car])
        if field.season in FASTEST_LAP_SEASONS:
            car = order[rows[:, 0], random.integers(0, min(10, cars), simulations)]
            for total, owner in zip(points, owners, strict=True):
                np.add.at(total, (rows[:, 0], owner[car]), finished[rows[:, 0], car])
    return {
        kind: final_positions(total, count, random)
        for kind, total, count in zip(KINDS, points, places, strict=True)
    }


def chances(positions, ids):
    """Each entrant's chance of finishing 1st, 2nd and 3rd."""
    return pd.DataFrame(
        {f"p{place}": (positions == place).mean(axis=0) for place in (1, 2, 3)}, index=ids
    )


def score(positions, standing, final):
    """How good one round's odds were, beside "they will finish as they stand now".

    `final` is the official position of everyone at the end of the season.
    """
    ids = standing.ids
    actual = np.array([final.get(name, len(ids)) for name in ids])
    now = np.array([standing.order.get(name, len(ids)) for name in ids])
    leader = (now == now.min()).astype(float)
    title = (positions == 1).mean(axis=0)
    podium = (positions <= 3).mean(axis=0)
    expected = positions.mean(axis=0)
    ranked = actual <= TOP
    return {
        "right": bool(actual[np.argmax(title)] == 1),
        "right_now": bool(actual[np.argmin(now)] == 1),
        "title_brier": float(((title - (actual == 1)) ** 2).sum()),
        "title_brier_now": float(((leader - (actual == 1)) ** 2).sum()),
        "top3_brier": float(((podium - (actual <= 3)) ** 2).sum()),
        "top3_brier_now": float(((now <= 3) != (actual <= 3)).sum()),
        "places_off": float(np.abs(expected - actual)[ranked].mean()),
        "places_off_now": float(np.abs(now - actual)[ranked].mean()),
    }


def replay(history, seasons=None, simulations=SIMULATIONS):
    """Simulate from after every round. Yields (season, round, field, positions)."""
    for season in seasons or history.seasons():
        rounds = history.rounds(season)
        if history.complete(season):
            rounds = rounds[:-1]  # nothing is left to predict after the last race
        for round_ in rounds:
            field = history.field(season, round_)
            yield season, round_, field, simulate(field, simulations)


def final_order(history, season):
    """Official finishing positions of a finished season, for drivers and for teams."""
    last = history.rounds(season)[-1]
    found = {}
    for kind, table, key in (
        ("drivers", history.driver_table, "driverId"),
        ("teams", history.team_table, "constructorId"),
    ):
        here = table[(table["year"] == season) & (table["round"] == last)]
        found[kind] = here.groupby(key)["positionDisplayOrder"].min().to_dict()
    return found


def scored_rounds(history, replayed):
    """One row of scores per championship, season and round, for finished seasons."""
    finals = {s: final_order(history, s) for s in history.seasons() if history.complete(s)}
    rows = []
    for season, round_, field, positions in replayed:
        if season not in finals:
            continue
        for kind in KINDS:
            standing = getattr(field, kind)
            row = score(positions[kind], standing, finals[season][kind])
            rows.append({"championship": kind, "season": season, "round": round_, **row})
    return pd.DataFrame(rows)


def summarise(rows, seasons=TEST_SEASONS):
    """Average scores per championship over some seasons, with a 95% interval.

    The interval is for model minus baseline and resamples whole seasons, because the
    rounds of one season share one outcome.
    """
    random = np.random.default_rng(SEED)
    out = []
    for kind, part in rows[rows["season"].isin(seasons)].groupby("championship"):
        for measure in ["title_brier", "top3_brier", "places_off"]:
            difference = part[measure] - part[f"{measure}_now"]
            by_season = difference.groupby(part["season"]).agg(["sum", "count"]).to_numpy()
            pick = random.integers(0, len(by_season), (5000, len(by_season)))
            resampled = by_season[pick, 0].sum(1) / by_season[pick, 1].sum(1)
            out.append(
                {
                    "championship": kind,
                    "measure": measure,
                    "model": part[measure].mean(),
                    "baseline": part[f"{measure}_now"].mean(),
                    "diff_lo": np.quantile(resampled, 0.025),
                    "diff_hi": np.quantile(resampled, 0.975),
                }
            )
    return pd.DataFrame(out)


def reliability(replayed, history):
    """For bands of predicted chance, how often it happened (finished test seasons)."""
    finals = {s: final_order(history, s) for s in TEST_SEASONS if history.complete(s)}
    rows = []
    for season, _, field, positions in replayed:
        if season not in finals:
            continue
        for kind in KINDS:
            ids = getattr(field, kind).ids
            actual = np.array([finals[season][kind].get(name, len(ids)) for name in ids])
            for target, places in (("title", 1), ("top 3", 3)):
                predicted = (positions[kind] <= places).mean(axis=0)
                for p, happened in zip(predicted, actual <= places, strict=True):
                    rows.append((target, p, happened))
    table = pd.DataFrame(rows, columns=["target", "predicted", "happened"])
    bands = pd.cut(table["predicted"], [0, 0.02, 0.2, 0.5, 0.8, 0.98, 1], include_lowest=True)
    return (
        table.groupby(["target", bands], observed=True)
        .agg(n=("happened", "size"), predicted=("predicted", "mean"), actual=("happened", "mean"))
        .reset_index(names=["target", "band"])
    )


def backtest():
    """Score the simulator after every past round and write the results to OUT."""
    history = History()
    replayed = list(replay(history))
    rows = scored_rounds(history, replayed)
    bands = reliability(replayed, history)
    OUT.mkdir(parents=True, exist_ok=True)
    rows.to_csv(OUT / "rounds.csv", index=False)
    bands.to_csv(OUT / "reliability.csv", index=False)

    by_season = rows.groupby(["championship", "season"]).mean().drop(columns="round")
    print(by_season.round(3).to_string())
    for seasons in (TEST_SEASONS, [s for s in TEST_SEASONS if s >= HELD_BACK]):
        print(f"\n{seasons[0]}-{seasons[-1]}")
        print(summarise(rows, seasons).round(3).to_string(index=False))
    print()
    print(bands.round(3).to_string(index=False))


def describe(season, round_):
    """Print the title odds as they stood after one round."""
    history = History()
    if season < FIRST_SEASON or (season, round_) not in history.ratings:
        raise ValueError(f"no results for round {round_} of {season}")
    field = history.field(season, round_)
    positions = simulate(field)
    print(f"{season}, after round {round_}: {len(field.races_left)} race weekends left")
    for kind in KINDS:
        standing = getattr(field, kind)
        table = chances(positions[kind], standing.ids).assign(points=standing.points)
        table = table.sort_values(["p1", "points"], ascending=False).head(TOP)
        for column in ["p1", "p2", "p3"]:
            table[column] = (100 * table[column]).round(1)
        print(f"\n{kind} (chance in % of finishing 1st, 2nd, 3rd)")
        print(table.to_string())
