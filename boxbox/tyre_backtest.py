"""Score the tyre model on races it has not seen.

    python -m boxbox tyre-backtest             # results/tyre/backtest.csv and a summary
    python -m boxbox tyre-backtest --traffic   # also compare traffic rules (slower)
    python -m boxbox tyre-backtest --practice  # also try practice long runs

For every stint of at least MIN_STINT clean laps, predict how lap time moves around
the stint's own average. Driver and car pace therefore do not enter the score.
A season is predicted from earlier seasons only.
"""

import numpy as np
import pandas as pd

from boxbox import practice
from boxbox.clean import RACE, add_context
from boxbox.tyre import OUT, circuit, estimate, fit_fuel, fit_wear, prepare

TEST_SEASONS = range(2020, 2027)
TUNING_SEASONS = range(2020, 2025)  # the model's settings were chosen on these
MIN_STINT = 5
FLAT, PLAN, NEW = "flat stint", "same race last year", "circuit history"
PRACTICE = "history + practice"


def last_year_net(wear, season, race, compound, fuel):
    """The project plan's baseline: this race's wear last year, plus last year's fuel."""
    last = wear[(wear["season"] == season - 1) & (wear["compound"] == compound)]
    if last.empty:
        return None
    same = last[last["circuit"] == circuit(season, race)]
    chosen = same if not same.empty else last
    return float(np.average(chosen["wear"], weights=chosen["laps"])) + fuel[season - 1]


def score(train, test, runs=None):
    """One row per test race and model: total absolute error and number of laps.

    Pass practice long runs to score the blend with practice as well.
    """
    fuel = fit_fuel(train)
    wear = fit_wear(train, fuel)
    rows = []
    for (season, race), laps in test[test["season"].isin(TEST_SEASONS)].groupby(RACE):
        new, plan = {}, {}
        for compound in laps["compound"].unique():
            new[compound] = estimate(wear, season, circuit(season, race), compound)
            plan[compound] = last_year_net(wear, season, race, compound, fuel)
        usable = [c for c in new if new[c] is not None and plan[c] is not None]
        laps = laps[laps["compound"].isin(usable)]
        laps = laps[laps.groupby(["drv", "stint"])["lap"].transform("size") >= MIN_STINT]
        if laps.empty:
            continue
        means = laps.groupby(["drv", "stint"])[["time", "life"]].transform("mean")
        actual, age = laps["time"] - means["time"], laps["life"] - means["life"]
        slopes = {
            FLAT: 0.0,
            PLAN: laps["compound"].map(plan).astype(float),
            NEW: laps["compound"].map(new).astype(float),
        }
        if runs is not None:
            mixed = {c: practice.blend(new[c], runs, wear, season, race, c) for c in usable}
            slopes[PRACTICE] = laps["compound"].map(mixed).astype(float)
        for model, slope in slopes.items():
            error = (actual - slope * age).abs()
            rows.append((season, race, model, error.sum(), len(error)))
    return pd.DataFrame(rows, columns=["season", "race", "model", "abs_error", "laps"])


def mean_error(scores):
    totals = scores.groupby("model")[["abs_error", "laps"]].sum()
    return totals["abs_error"] / totals["laps"]


def summarise(scores, title):
    """Print each model's error, and how sure we are that the new one is better."""
    errors = scores.pivot_table(index=RACE, columns="model", values="abs_error")
    laps = scores.pivot_table(index=RACE, columns="model", values="laps")[NEW].to_numpy()
    pick = np.random.default_rng(0).integers(0, len(laps), (5000, len(laps)))
    print(f"\n{title}: {len(laps)} races, {int(laps.sum())} laps")
    print(mean_error(scores).round(4).to_string())
    pairs = [(NEW, FLAT), (NEW, PLAN)]
    if PRACTICE in errors:
        pairs.append((PRACTICE, NEW))
    for model, other in pairs:
        diff = (errors[model] - errors[other]).to_numpy()
        boot = diff[pick].sum(1) / laps[pick].sum(1)
        low, high = np.percentile(boot, [2.5, 97.5])
        print(
            f"  {model} minus {other}: {diff.sum() / laps.sum():+.4f} "
            f"(95% {low:+.4f} to {high:+.4f}), better in {(diff < 0).sum()} races"
        )


def compare_traffic_rules(laps):
    """Train with different traffic rules, always scoring on the same test laps."""
    test = prepare(laps, 1.5)
    rows = []
    for gap in [0, 0.5, 1.0, 1.5, 2.0, 3.0]:
        train = prepare(laps, gap)
        errors = mean_error(score(train, test))
        rows.append({"gap_rule": gap, "training_laps": len(train), **errors.round(4)})
    table = pd.DataFrame(rows)
    table.to_csv(OUT / "traffic.csv", index=False)
    print("\nTraffic rules:\n" + table.to_string(index=False))


def backtest(traffic=False, with_practice=False):
    """Score the model season by season; optionally compare traffic rules and practice."""
    OUT.mkdir(parents=True, exist_ok=True)
    laps = add_context(pd.read_parquet("data/laps.parquet"))
    data = prepare(laps)
    runs = None
    if with_practice:
        runs = practice.long_runs(pd.read_parquet("data/practice.parquet"))
    scores = score(data, data, runs)
    scores.to_csv(OUT / "backtest.csv", index=False)
    tuned = scores["season"].isin(TUNING_SEASONS)
    summarise(scores[tuned], "Used to choose settings, 2020 to 2024")
    summarise(scores[~tuned], "Held back, 2025 and 2026")
    summarise(scores, "All")
    if traffic:
        compare_traffic_rules(laps)
