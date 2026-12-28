"""Check the race simulator and its advice against past races.

    python -m boxbox recommend-backtest            # about 10 minutes
    python -m boxbox recommend-backtest --advice   # also compare advice with teams (slower)

Nobody knows the ideal strategy, so two different things are checked.
    1. Is the simulator realistic? Give every car the plan its team really used, using
       only information from before the race, and compare the simulated finishing order
       with the real one. The baseline is "everyone finishes where they started".
    2. How often does the advice match what teams did? This is agreement, not
       correctness: a team can be wrong, and reacts to things that happen in the race.
"""

from pathlib import Path

import numpy as np
import pandas as pd

from boxbox import pace, racesim, recommend, tyre
from boxbox.circuits import COMPOUNDS
from boxbox.clean import RACE

OUT = Path("results/strategy")
TEST_SEASONS = range(2020, 2027)
TUNING_SEASONS = range(2020, 2025)  # settings were chosen on these
HELD_BACK = [2025, 2026]
RACES = 1000  # simulations of each race
SHORTEST = 30  # laps: anything shorter was stopped early
NEAR = 5  # laps: a first stop this close counts as the same


def actual_plans(history_laps):
    """(season, race, driver) -> the plan the team really ran in a dry race."""
    d = history_laps[~history_laps["wet_race"]].sort_values(RACE + ["drv", "lap"])
    stints = d.groupby(RACE + ["drv", "stint"], as_index=False).agg(
        compound=("compound", "first"), last=("lap", "max"), pitted=("pin", "count")
    )
    plans = {}
    for key, group in stints.groupby(RACE + ["drv"]):
        names = [c if c in COMPOUNDS else "MEDIUM" for c in group["compound"]]
        compounds = tuple(COMPOUNDS.index(c) for c in names)
        ends = group.iloc[:-1]
        stops = tuple(int(x) for x in ends[ends["pitted"] > 0]["last"])
        plans[key] = recommend.Plan(compounds[: len(stops) + 1], stops)
    return plans


def dry_races(past):
    """The dry races that can be tested: (season, race, circuit)."""
    d = past.history.laps
    d = d[~d["wet_race"] & d["season"].isin(TEST_SEASONS)]
    graded = set(map(tuple, past.pace_table[RACE].drop_duplicates().to_numpy()))
    return [
        (season, race, tyre.circuit(season, race), int(group["lap"].max()))
        for (season, race), group in d.groupby(RACE)
        if (season, race) in graded and group["lap"].max() >= SHORTEST
    ]


def simulate(race, teams, seed=0):
    """Finishing positions when every car follows its team's real plan."""
    pool = recommend.candidates(race.setup)
    sim = recommend.Simulation(race, pool, RACES, seed)
    compound, stop = sim.rivals.compound.copy(), sim.rivals.stop.copy()
    for car, drv in enumerate(race.drivers):
        if drv in teams:
            compound[:, car], stop[:, car] = recommend.as_arrays(teams[drv])
    return sim.positions(racesim.Plans(compound, stop))


def grid_odds(weekends, season, grid):
    """Baseline: how often this grid slot won and reached the podium before."""
    past = weekends[weekends["season"] < season]
    slot = past["grid"].fillna(20).clip(upper=20)
    here = past[slot == min(np.nan_to_num(grid, nan=20), 20)]["finish"]
    return float((here == 1).mean()), float((here <= 3).mean())


def score_race(past, plans, season, name, track, laps, inputs=pace.INPUTS):
    """One row per classified driver: simulated against real finish."""
    race = recommend.build_race(past, season, name, track, laps, inputs)
    teams = {drv: plan for (s, r, drv), plan in plans.items() if (s, r) == (season, name)}
    positions = simulate(race, teams)
    entry = past.weekends
    entry = entry[(entry["season"] == season) & (entry["race"] == name)]
    real = dict(zip(entry["drv"], entry["finish"], strict=True))
    order = np.argsort(np.argsort(race.pace)) + 1
    rows = []
    for car, drv in enumerate(race.drivers):
        win, podium = grid_odds(past.weekends, season, race.grid[car])
        rows.append(
            {
                "season": season,
                "race": name,
                "drv": drv,
                "grid": np.nan_to_num(race.grid[car], nan=len(race.drivers)),
                "finish": real.get(drv, np.nan),
                "sim": positions[:, car].mean(),
                "pace_order": order[car],
                "p_win": (positions[:, car] == 1).mean(),
                "p_podium": (positions[:, car] <= 3).mean(),
                "grid_win": win,
                "grid_podium": podium,
            }
        )
    return pd.DataFrame(rows)


def interval(table, difference):
    """Mean of `difference`, with a 95% interval from resampling whole races."""
    sums = table.assign(d=difference).groupby(RACE)["d"].agg(["sum", "size"])
    totals, counts = sums["sum"].to_numpy(), sums["size"].to_numpy()
    pick = np.random.default_rng(0).integers(0, len(sums), (5000, len(sums)))
    low, high = np.percentile(totals[pick].sum(1) / counts[pick].sum(1), [2.5, 97.5])
    return f"{totals.sum() / counts.sum():+.4f} (95% {low:+.4f} to {high:+.4f})"


def summarise(table, title):
    finished = table[table["finish"].notna()]
    print(f"\n{title}: {table.groupby(RACE).ngroups} dry races")
    print("  Average miss in finishing position (cars that finished)")
    misses = {}
    for label, column in (("simulator", "sim"), ("grid", "grid"), ("pace only", "pace_order")):
        misses[column] = (finished[column] - finished["finish"]).abs()
        print(f"    {label:<10} {misses[column].mean():.2f}")
    print(f"    simulator minus grid: {interval(finished, misses['sim'] - misses['grid'])}")
    print("  Brier score (lower is better): simulator, then grid slot history")
    for target, places in (("win", 1), ("podium", 3)):
        happened = (table["finish"] <= places).astype(float)
        sim = (table[f"p_{target}"] - happened) ** 2
        grid = (table[f"grid_{target}"] - happened) ** 2
        print(f"    {target:<7} {sim.mean():.4f}  {grid.mean():.4f}  {interval(table, sim - grid)}")
    pole = table[table["grid"] == 1]
    print(f"  Pole sitter won {(pole['finish'] == 1).mean():.0%}; simulator said "
          f"{pole['p_win'].mean():.0%}")  # fmt: skip


def advice(past, plans, season, name, track, laps):
    """One row per driver: the advice beside the team's real plan and a simple plan."""
    race = recommend.build_race(past, season, name, track, laps)
    cars = [c for c, drv in enumerate(race.drivers) if (season, name, drv) in plans]
    answers = recommend.recommend(race, cars, screen_races=200, final_races=600)
    simple = recommend.candidates(race.setup)[0][0]
    rows = []
    for car, outcomes in answers.items():
        team = plans[season, name, race.drivers[car]]
        for label, plan in (("advice", outcomes[0].plan), ("clean air", simple)):
            rows.append(
                {
                    "model": label,
                    "start": plan.compounds[0] == team.compounds[0],
                    "stops": len(plan.stops) == len(team.stops),
                    "first": bool(team.stops) and abs(plan.stops[0] - team.stops[0]) <= NEAR,
                }
            )
    return rows


def backtest(with_advice=False):
    OUT.mkdir(parents=True, exist_ok=True)
    past = recommend.load_past()
    plans = actual_plans(past.history.laps)
    races = dry_races(past)
    print(f"simulating {len(races)} races...")
    for label, inputs in (("with practice", pace.INPUTS), ("without practice", ["quali", "form"])):
        table = pd.concat(
            [score_race(past, plans, *race, inputs=inputs) for race in races], ignore_index=True
        )
        table.to_csv(OUT / f"finishes_{label.replace(' ', '_')}.csv", index=False)
        print(f"\n===== {label.upper()} =====")
        summarise(table[table["season"].isin(TUNING_SEASONS)], "Used to choose settings, 2020-24")
        summarise(table[table["season"].isin(HELD_BACK)], "Held back, 2025 and 2026")
    if with_advice:
        recent = [race for race in races if race[0] in HELD_BACK]
        print(f"\ncomparing advice with teams in {len(recent)} races...")
        rows = [row for race in recent for row in advice(past, plans, *race)]
        table = pd.DataFrame(rows)
        table.to_csv(OUT / "advice.csv", index=False)
        print("\nMatches the team, 2025-26 (same start tyre, same number of stops,")
        print(f"first stop within {NEAR} laps). 'clean air' ignores other cars.")
        print(table.groupby("model").mean().map("{:.0%}".format).to_string())
