"""What should each driver do on Sunday? Run after qualifying.

    python -m boxbox recommend --race "Bahrain Grand Prix" --year 2026
    python -m boxbox recommend --race "Bahrain Grand Prix" --year 2026 --driver VER

Every likely plan (starting tyre, stop laps, next tyres) is raced many times in the
simulator against rivals on usual plans, and the one that best serves the driver's aim
is picked. The aim depends on the starting position: see AIMS. Only information
available before the race is used. See docs/strategy.md.
"""

import itertools
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import pandas as pd

from boxbox import overtaking, pace, racesim, results, strategy
from boxbox.circuits import COMPOUNDS, GREEN, History
from boxbox.clean import add_context

FIRST_YEAR = 2018
MIN_STINT = 5  # laps
MAX_STINTS = 4  # room for a plan of up to three stops
SHIFT = 6  # laps: also try the first stop this much earlier and later
KEEP = 12.0  # seconds: plans slower than this in clean air are not worth racing
MOST_PLANS = 60
WINDOW = 1.0  # seconds in clean air that moving a stop may cost
RIVAL_SPREAD = 3.0  # seconds: how readily rivals take a slower plan
RIVAL_JITTER = 3.0  # laps of doubt about when a rival stops
SCREEN_RACES = 400  # races to shortlist plans
FINAL_RACES = 3000  # fresh races to choose among the shortlist and report
SHORTLIST = 6
RECENT_YEARS = 3  # seasons used for the retirement rate
USUAL_LAP = 90.0  # seconds, for a circuit never raced before
# Both chosen on 2020-24 with recommend-backtest.
PACE_DOUBT = 0.5  # share of the measured pace misses that is real difference between cars
GRID_EDGE = 0.002  # share of a lap: what each step up the grid (in logs) is worth

SAME_LAP = 5  # laps: stops closer than this are not worth listing as another plan
# Gaps in score too small to believe, given how rough the inputs are (a judgement).
CLOSE = {"win": 0.02, "podium": 0.03, "finish": 0.2}
ALTERNATIVES = 2

AIMS = {"win": "win the race", "podium": "win or reach the podium", "finish": "finish higher"}


def aim_for(grid):
    """Pole aims to win, 2nd to 5th for a win or podium, the rest for the best finish."""
    if grid == 1:
        return "win"
    return "podium" if grid <= 5 else "finish"  # a pit lane start (NaN) lands in "finish"


@dataclass(frozen=True)
class Plan:
    compounds: tuple  # indexes into COMPOUNDS, one per stint
    stops: tuple  # lap at whose end each stint but the last ends


def cost(setup, compounds, lengths):
    """Clean-air seconds for stints of the given lengths (rows of laps)."""
    c = list(compounds)
    tyres = setup.offset[c] * lengths + setup.wear[c] * lengths * (lengths + 1) / 2
    return tyres.sum(axis=1) + setup.loss[GREEN] * (len(c) - 1)


def stop_choices(setup, stints):
    """Every way to split the race into `stints` stints: an array of stop laps."""
    laps = range(MIN_STINT, setup.laps - MIN_STINT + 1)
    cuts = np.array(list(itertools.combinations(laps, stints - 1)), dtype=int)
    return cuts.reshape(-1, stints - 1)


def lengths_of(setup, cuts):
    edges = np.column_stack([np.zeros(len(cuts)), cuts, np.full(len(cuts), setup.laps)])
    return np.diff(edges, axis=1)


def candidates(setup):
    """Plans worth racing, cheapest in clean air first, as (plan, seconds) pairs."""
    if setup.laps < 3 * MIN_STINT:
        raise ValueError(f"race too short to plan: {setup.laps} laps")
    found = []
    for stints in (2, 3):
        cuts = stop_choices(setup, stints)
        lengths = lengths_of(setup, cuts)
        for compounds in itertools.product(range(3), repeat=stints):
            if len(set(compounds)) < 2:  # the rules require two dry compounds
                continue
            fits = (lengths <= setup.limit[list(compounds)]).all(axis=1)
            fits &= (lengths >= MIN_STINT).all(axis=1)
            if not fits.any():
                continue
            seconds = cost(setup, compounds, lengths[fits])
            first = cuts[fits][:, 0]
            best = first[seconds.argmin()]
            for keep in (first >= 0, first <= best - SHIFT, first >= best + SHIFT):
                if keep.any():
                    at = np.flatnonzero(keep)[seconds[keep].argmin()]
                    stops = tuple(int(x) for x in cuts[fits][at])
                    found.append((Plan(compounds, stops), float(seconds[at])))
    if not found:  # past stints are too short to cover this distance, so allow longer ones
        return candidates(replace(setup, limit=np.ceil(setup.limit * 1.25).astype(int)))
    found.sort(key=lambda pair: pair[1])
    cheapest = found[0][1]
    return [pair for pair in found if pair[1] <= cheapest + KEEP][:MOST_PLANS]


def windows(setup, plan):
    """For each stop: the laps it could move to for at most WINDOW seconds in clean air."""
    cuts = np.array(plan.stops)
    base = cost(setup, plan.compounds, lengths_of(setup, cuts[None]))[0]
    out = []
    for index in range(len(cuts)):
        moved = np.tile(cuts, (setup.laps - 1, 1))
        moved[:, index] = np.arange(1, setup.laps)
        lengths = lengths_of(setup, moved)
        legal = (lengths >= MIN_STINT).all(axis=1)
        legal &= (lengths <= setup.limit[list(plan.compounds)]).all(axis=1)
        good = legal & (cost(setup, plan.compounds, lengths) <= base + WINDOW)
        laps = moved[good, index]
        out.append((int(laps.min()), int(laps.max())) if len(laps) else (cuts[index],) * 2)
    return out


def as_arrays(plan):
    """A plan as fixed-size rows of compounds and stop laps, for the simulator."""
    compounds = np.full(MAX_STINTS, plan.compounds[-1], dtype=np.int8)
    compounds[: len(plan.compounds)] = plan.compounds[:MAX_STINTS]
    stops = np.full(MAX_STINTS, racesim.NEVER)
    stops[: len(plan.stops[: MAX_STINTS - 1])] = plan.stops[: MAX_STINTS - 1]
    return compounds, stops


def rival_plans(rng, setup, pool, races, cars):
    """Give every car in every race a usual plan, the quicker ones more often."""
    seconds = np.array([s for _, s in pool])
    weight = np.exp(-(seconds - seconds.min()) / RIVAL_SPREAD)
    pick = rng.choice(len(pool), size=(races, cars), p=weight / weight.sum())
    arrays = [as_arrays(plan) for plan, _ in pool]
    compound = np.stack([c for c, _ in arrays])[pick]
    stop = np.stack([s for _, s in arrays])[pick]
    jitter = np.rint(rng.normal(0, RIVAL_JITTER, (races, cars, 1))).astype(int)
    moved = np.clip(stop + jitter, 2, setup.laps - 2)
    return racesim.Plans(compound, np.where(stop == racesim.NEVER, stop, moved))


class Past:
    """Everything learned from earlier races. Slow to build, so build it once."""

    def __init__(self, laps, practice, weekends):
        """`laps` is the output of add_context; `weekends` is results.weekends()."""
        self.history = History(laps)
        self.weekends = weekends
        self.pace_table = pace.table(weekends, pace.race_pace(laps), pace.practice_pace(practice))
        self.chances = overtaking.chances(self.history.laps, overtaking.expected_times(laps))

    def lap_time(self, season, track):
        d = self.history.laps
        past = d[(d["season"] < season) & (d["circuit"] == track) & (d["status"] == "1")]
        past = past[past["season"] == past["season"].max()]
        return float(past["time"].median()) if len(past) else USUAL_LAP

    def retire_rate(self, season):
        w = self.weekends
        past = w[(w["season"] < season) & (w["season"] >= season - RECENT_YEARS)]
        return float(past["finish"].isna().mean())


@dataclass
class Race:
    """One race, ready to simulate."""

    setup: strategy.Setup
    drivers: list
    grid: np.ndarray
    pace: np.ndarray  # seconds a lap against the middle of the field
    spread: float
    passing: overtaking.Passing
    retire_rate: float


def build_race(past, season, race, track, laps=None, inputs=pace.INPUTS):
    """Describe one weekend using its qualifying and practice, and earlier races only."""
    rows = past.pace_table
    entry = rows[(rows["season"] == season) & (rows["race"] == race)]
    if entry.empty:
        raise ValueError(f"no starting grid for the {season} {race} in the results data")
    coef, spread = pace.fit(rows[rows["season"] < season], inputs)
    second = past.lap_time(season, track)
    grid = entry["grid"].to_numpy(float)
    # Starting further forward goes with being quicker on the day, and with cleaner air.
    slot = np.log(np.where(np.isnan(grid), len(grid), grid))
    share = pace.predict(entry, coef).to_numpy() + GRID_EDGE * (slot - np.median(slot))
    return Race(
        setup=strategy.race_setup(past.history, season, track, laps),
        drivers=entry["drv"].tolist(),
        grid=grid,
        pace=share * second,
        spread=PACE_DOUBT * spread * second,
        passing=overtaking.fit(past.chances, season, track),
        retire_rate=past.retire_rate(season),
    )


class Simulation:
    """A batch of simulated races that every plan is tried in, for a fair comparison."""

    def __init__(self, race, pool, races, seed):
        rng = np.random.default_rng(seed)
        setup = race.setup
        self.race = race
        self.wear, self.offset = strategy.samples(setup, races, seed)
        self.rivals = rival_plans(rng, setup, pool, races, len(race.drivers))
        self.luck = racesim.draw(
            rng, races, race.pace, race.spread, setup.moves, setup.laps, race.retire_rate
        )

    def positions(self, plans):
        r = self.race
        return racesim.run(r.setup, self.wear, self.offset, r.passing, r.grid, plans, self.luck)

    def try_plan(self, car, plan):
        """Finishing positions of `car` across the races if it follows `plan`."""
        compound, stop = self.rivals.compound.copy(), self.rivals.stop.copy()
        compound[:, car], stop[:, car] = as_arrays(plan)
        return self.positions(racesim.Plans(compound, stop))[:, car]


@dataclass
class Outcome:
    plan: Plan
    win: float
    podium: float
    points: float
    finish: float  # average finishing position

    def score(self, aim):
        """Higher is better. The average finish settles ties."""
        tie = -self.finish / 1000
        if aim == "win":
            return self.win + tie
        if aim == "podium":
            return self.win + self.podium + tie
        return -self.finish


def outcome(plan, positions):
    return Outcome(
        plan,
        float((positions == 1).mean()),
        float((positions <= 3).mean()),
        float((positions <= 10).mean()),
        float(positions.mean()),
    )


def shortlist(tried):
    """The best screened plans, plus the best for each number of stops."""
    chosen = tried[:SHORTLIST]
    for stops in (1, 2):
        first = next((o for o in tried if len(o.plan.stops) == stops), None)
        if first and first not in chosen:
            chosen.append(first)
    return chosen


def differs(a, b):
    """Is plan `b` another choice from `a`, not just the same one a few laps apart?"""
    if a.compounds != b.compounds:
        return True
    return any(abs(x - y) >= SAME_LAP for x, y in zip(a.stops, b.stops, strict=True))


def alternatives(outcomes, aim):
    """Plans about as good as the first, and the best one with another number of stops.

    `outcomes` is best first. The second answer is None if one of the close plans
    already has another number of stops, or none was tried.
    """
    best, rest = outcomes[0], outcomes[1:]
    close = []
    for o in rest:
        near = best.score(aim) - o.score(aim) <= CLOSE[aim]
        if near and all(differs(shown.plan, o.plan) for shown in [best, *close]):
            close.append(o)
    close = close[:ALTERNATIVES]
    stops = len(best.plan.stops)
    if any(len(o.plan.stops) != stops for o in close):
        return close, None
    return close, next((o for o in rest if len(o.plan.stops) != stops), None)


def recommend(race, cars=None, screen_races=SCREEN_RACES, final_races=FINAL_RACES):
    """For each car (index into race.drivers): the shortlisted plans, best first."""
    pool = candidates(race.setup)
    screen = Simulation(race, pool, screen_races, seed=1)
    final = Simulation(race, pool, final_races, seed=2)  # fresh luck, to report honestly
    answers = {}
    for car in range(len(race.drivers)) if cars is None else cars:
        aim = aim_for(race.grid[car])
        tried = [outcome(plan, screen.try_plan(car, plan)) for plan, _ in pool]
        tried.sort(key=lambda o: o.score(aim), reverse=True)
        best = [outcome(o.plan, final.try_plan(car, o.plan)) for o in shortlist(tried)]
        answers[car] = sorted(best, key=lambda o: o.score(aim), reverse=True)
    return answers


def tell(setup, plan):
    """ "start SOFT, stop lap 18 (16-21) for HARD"."""
    names = [COMPOUNDS[c] for c in plan.compounds]
    text = f"start {names[0]}"
    for lap, (low, high), name in zip(plan.stops, windows(setup, plan), names[1:], strict=True):
        span = f" ({low}-{high})" if low != high else ""
        text += f", stop lap {lap}{span} for {name}"
    return text


def load_past():
    """Read the downloaded laps, practice and results."""
    for path, command in (("data/laps.parquet", "laps"), ("data/practice.parquet", "practice")):
        if not Path(path).exists():
            raise FileNotFoundError(f"{path} not found. Run: python -m boxbox download-{command}")
    return Past(
        add_context(pd.read_parquet("data/laps.parquet")),
        pd.read_parquet("data/practice.parquet"),
        results.weekends(FIRST_YEAR),
    )


def describe(past, season, race_name, track, laps=None, driver=None):
    """Print a plan for every driver, or the best few plans for one."""
    race = build_race(past, season, race_name, track, laps)
    if driver and driver not in race.drivers:
        raise ValueError(f"unknown driver {driver!r}. On the grid: {', '.join(race.drivers)}")
    cars = [race.drivers.index(driver)] if driver else None
    answers = recommend(race, cars)
    weekend = past.history.laps
    here = weekend[(weekend["season"] == season) & (weekend["race"] == race_name)]
    print(f"{season} {race_name}, {race.setup.laps} laps: suggested strategies")
    if here["wet_race"].any():
        print("This was a wet race. These are dry-weather plans.")
    print("Tyre wear is the same for every car here, so many drivers get the same first choice.")
    print('Plans listed as "about as good" are too close to tell apart.')
    for car, outcomes in answers.items():
        slot = "pit lane" if np.isnan(race.grid[car]) else f"P{race.grid[car]:.0f}"
        aim = aim_for(race.grid[car])
        print(f"\n{slot:>8}  {race.drivers[car]}  (aim: {AIMS[aim]})")
        print(f"          {tell(race.setup, outcomes[0].plan)}")
        print(f"             {chances_of(outcomes[0])}")
        close, other = alternatives(outcomes, aim)
        for o in close:
            print(f"          about as good: {tell(race.setup, o.plan)}")
            if driver:
                print(f"             {chances_of(o)}")
        if other:
            label = "another number of stops, worse"
            if outcomes[0].score(aim) - other.score(aim) <= CLOSE[aim]:
                label = "another number of stops, about as good"
            print(f"          {label}: {tell(race.setup, other.plan)}")
            print(f"             {chances_of(other)}")


def chances_of(o):
    return (
        f"win {o.win:.0%}, podium {o.podium:.0%}, points {o.points:.0%},"
        f" average finish {o.finish:.1f}"
    )
