"""Score the pit window models on races they have not seen.

    python -m boxbox pit-backtest   # results/pit/*.csv and a summary (a few minutes)

Each season is predicted from earlier seasons only. Three questions:
    1. Will this car pit within 3 laps?              (likely-stop model)
    2. On which lap will its first stop be?          (likely-stop model and best plan)
    3. Was the team's stop inside the model's window? (best plan)
The baseline to beat is stopping at the usual stint length for that compound and circuit.
The best plan is what the model thinks teams should do, not a prediction of what they
will do, so questions 2 and 3 measure how far apart those are.
"""

from pathlib import Path

import numpy as np
import pandas as pd

from boxbox import stops, strategy
from boxbox.circuits import History
from boxbox.clean import RACE, add_context

OUT = Path("results/pit")
TEST_SEASONS = range(2020, 2027)
TUNING_SEASONS = range(2020, 2025)  # choices were made on these
SOON = 3  # laps
EPSILON = 1e-6


def within(rows):
    """True where the car stopped on this lap or the next two; None if it left first."""
    by_car = rows.groupby(RACE + ["drv"])
    stopped = rows["pits"].to_numpy(bool).copy()
    complete = np.ones(len(rows), dtype=bool)
    for ahead in range(1, SOON):
        next_lap = by_car["lap"].shift(-ahead)
        here = (next_lap == rows["lap"] + ahead).to_numpy()
        stopped |= here & by_car["pits"].shift(-ahead).eq(True).to_numpy()
        complete &= here
    return pd.Series(np.where(stopped | complete, stopped, np.nan), index=rows.index)


def chance_soon(model, rows, known, inputs):
    """Chance of a stop within SOON laps, for many rows at once."""
    staying = np.ones(len(rows))
    for ahead in range(SOON):
        later = rows.assign(lap=rows["lap"] + ahead, life=rows["life"] + ahead)
        if ahead:
            later[stops.NOW_ONLY] = 0.0
        hazard = model.chance(inputs(stops.features(later, known)))
        staying *= np.where(later["lap"] < later["total"], 1 - hazard, 1.0)
    return 1 - staying


def usual_inputs(x):
    """The baseline sees only how far the tyre is past its usual stint length."""
    past = x["past_usual"].to_numpy(float)
    return np.column_stack([past, past**2 / 100])


def first_stops(rows):
    """Each car's first stint, as it looked early in the race, and the lap it stopped."""
    stopped = rows[rows["pits"] & (rows["stint"] == 1)].drop_duplicates(RACE + ["drv"])
    start = rows[(rows["stint"] == 1) & (rows["lap"] == 2)]
    start = start.merge(stopped[RACE + ["drv", "lap"]], on=RACE + ["drv"], suffixes=("", "_stop"))
    return start.assign(
        sc=0.0,
        vsc=0.0,
        ahead_pitted=0.0,
        behind_pitted=0.0,
        gap_ahead=stops.USUAL_GAP,
        gap_behind=stops.USUAL_GAP,
    )


def score_season(history, rows, season):
    """Fit on earlier seasons, then score one season. Returns (lap scores, first stops)."""
    train, test = rows[rows["season"] < season], rows[rows["season"] == season]
    learned = stops.table(history, train)
    pitted = train["pits"].to_numpy(float)
    model = stops.fit_logistic(stops.expand(learned), pitted)
    baseline = stops.fit_logistic(usual_inputs(learned), pitted)
    known = stops.Circumstances(history, season)

    truth = within(test)
    laps = test.loc[truth.notna(), RACE].assign(
        stopped=truth.dropna(),
        model=chance_soon(model, test, known, stops.expand)[truth.notna()],
        usual=chance_soon(baseline, test, known, usual_inputs)[truth.notna()],
    )

    first = first_stops(test)
    answers = []
    plans = {}
    for row in first.to_dict("records"):
        key = (row["race"], row["compound"])
        if key not in plans:
            # One plan per race and starting compound: it does not depend on the driver.
            setup = strategy.race_setup(history, season, row["circuit"], int(row["total"]))
            plans[key] = strategy.pit_window(setup, strategy.State(row["compound"]))
        plan = plans[key]
        car = {name: value for name, value in row.items() if name != "lap_stop"}
        likely = stops.likely_lap(stops.outlook(model, known, car)[1], row["lap"])
        usual = known.circuit(row["circuit"])["usual"][row["compound"]]
        answers.append(
            {
                "season": season,
                "race": row["race"],
                "drv": row["drv"],
                "actual": row["lap_stop"],
                "likely": likely or row["total"] - 1,
                "best": plan.best or row["total"] - 1,
                "usual": round(usual * row["total"]),
                "in_window": row["lap_stop"] in plan.window,
                "in_range": plan.low is not None and plan.low <= row["lap_stop"] <= plan.high,
                "range_width": 0 if plan.low is None else plan.high - plan.low + 1,
            }
        )
    return laps, pd.DataFrame(answers)


def brier(p, y):
    return (p - y) ** 2


def log_loss(p, y):
    p = np.clip(p, EPSILON, 1 - EPSILON)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def area_under_curve(p, y):
    """Chance that a lap with a stop coming is ranked above one without."""
    ranks = pd.Series(p).rank().to_numpy()
    positive = y.sum()
    return (ranks[y == 1].sum() - positive * (positive + 1) / 2) / (positive * (len(y) - positive))


def gain(table, model, other):
    """Mean of model minus other, with a 95% interval from resampling whole races."""
    sums = table.assign(d=table[model] - table[other]).groupby(RACE)["d"].agg(["sum", "size"])
    totals, counts = sums["sum"].to_numpy(), sums["size"].to_numpy()
    pick = np.random.default_rng(0).integers(0, len(sums), (5000, len(sums)))
    spread = totals[pick].sum(1) / counts[pick].sum(1)
    low, high = np.percentile(spread, [2.5, 97.5])
    return f"{totals.sum() / counts.sum():+.4f} (95% {low:+.4f} to {high:+.4f})"


def summarise(laps, first, title):
    y = laps["stopped"].to_numpy(float)
    print(f"\n{title}: {laps.groupby(RACE).ngroups} dry races, {len(laps)} laps")
    print(f"  Pits within {SOON} laps (it happened on {y.mean():.1%} of laps)")
    for name in ("model", "usual"):
        p = laps[name].to_numpy()
        print(
            f"    {name:<6} Brier {brier(p, y).mean():.4f}  log loss {log_loss(p, y).mean():.4f}"
            f"  AUC {area_under_curve(p, y):.3f}"
        )
    scored = laps.assign(a=brier(laps["model"], y), b=brier(laps["usual"], y))
    print(f"    Brier, model minus usual: {gain(scored, 'a', 'b')}")

    errors = first.assign(
        **{name: (first[name] - first["actual"]).abs() for name in ("likely", "best", "usual")}
    )
    print(f"  Lap of the first stop, {len(first)} stops: average miss in laps")
    for name in ("likely", "best", "usual"):
        print(f"    {name:<6} {errors[name].mean():.2f}")
    print(f"    likely minus usual: {gain(errors, 'likely', 'usual')}")
    print(
        f"  Team's first stop inside the 1 s window: {first['in_window'].mean():.0%}; inside the "
        f"8-in-10 range: {first['in_range'].mean():.0%} "
        f"(range is {first['range_width'].mean():.0f} laps wide on average)"
    )


def backtest():
    OUT.mkdir(parents=True, exist_ok=True)
    history = History(add_context(pd.read_parquet("data/laps.parquet")))
    rows = stops.lap_rows(history.laps)
    results = []
    for season in TEST_SEASONS:
        print(f"scoring {season}...")
        results.append(score_season(history, rows, season))
    laps = pd.concat([r[0] for r in results], ignore_index=True)
    first = pd.concat([r[1] for r in results], ignore_index=True)
    laps.to_csv(OUT / "within_3_laps.csv", index=False)
    first.to_csv(OUT / "first_stops.csv", index=False)
    for title, seasons in (
        ("Used to make choices, 2020 to 2024", TUNING_SEASONS),
        ("Held back, 2025 and 2026", [2025, 2026]),
    ):
        summarise(laps[laps["season"].isin(seasons)], first[first["season"].isin(seasons)], title)
