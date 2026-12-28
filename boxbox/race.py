"""Win, podium and points (top 10) odds, predicted once the starting grid is known.

Two logistic regression models per target:
    grid    sees the grid position only (the baseline to beat)
    rating  adds driver form, car form and how often the car retires

Every number used for a race comes from earlier races, apart from its grid.
A later race simulator only has to replace `fit_predict`.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from boxbox import results

OUT = Path("results/race")

# Fixed before the first backtest, and not tuned on the tested seasons.
FIRST_RATING_YEAR = 2014
FIRST_TRAIN_YEAR = 2018
TRAIN_HALF_LIFE = 44  # races, about two seasons
DRIVER_HALF_LIFE = 10  # races
CAR_HALF_LIFE = 5  # races
RETIREMENT_HALF_LIFE = 10  # races
DRIVER_KEPT_OVER_WINTER = 0.8
CAR_KEPT_OVER_WINTER = 0.6
CAR_KEPT_INTO_2026 = 0.3  # new rules, so old car form says little
PRIOR_SCORE = 0.4  # assumed form of a new driver or team
PRIOR_RETIREMENT_RATE = 0.15
PRIOR_WEIGHT = 2.0  # how many races the assumption is worth
RIDGE = 1.0

TEST_YEARS = [2024, 2025, 2026]
# What a driver's chance is made of, for explaining it in words.
FACTORS = {
    "start": ["log_grid", "grid"],
    "driver": ["driver"],
    "car": ["car"],
    "reliability": ["car_dnf"],
}
TARGETS = {"win": 1, "podium": 3, "points": 10}  # how many drivers achieve each
MODELS = {
    "grid": ["log_grid", "grid"],
    "rating": ["log_grid", "grid", "driver", "car", "car_dnf"],
}


class Rating:
    """A recency-weighted average per driver or team, pulled towards a prior."""

    def __init__(self, half_life, prior):
        self.decay = 0.5 ** (1 / half_life)
        self.prior = prior
        self.sums = {}  # name -> (weighted total, total weight)

    def get(self, name):
        total, weight = self.sums.get(name, (0.0, 0.0))
        return (total + PRIOR_WEIGHT * self.prior) / (weight + PRIOR_WEIGHT)

    def add(self, name, score):
        total, weight = self.sums.get(name, (0.0, 0.0))
        self.sums[name] = (total * self.decay + score, weight * self.decay + 1)

    def new_season(self, kept):
        """Trust last season's form only partly."""
        self.sums = {name: (t * kept, w * kept) for name, (t, w) in self.sums.items()}


def features(race_results):
    """One row per driver per race. Ratings describe the form before that race."""
    driver = Rating(DRIVER_HALF_LIFE, PRIOR_SCORE)
    car = Rating(CAR_HALF_LIFE, PRIOR_SCORE)
    retirements = Rating(RETIREMENT_HALF_LIFE, PRIOR_RETIREMENT_RATE)
    blocks, season = [], None
    races = race_results.groupby(["year", "round"], sort=True)
    for number, ((year, round_), race) in enumerate(races):
        if year != season:
            season = year
            car_kept = CAR_KEPT_INTO_2026 if year == 2026 else CAR_KEPT_OVER_WINTER
            driver.new_season(DRIVER_KEPT_OVER_WINTER)
            car.new_season(car_kept)
            retirements.new_season(car_kept)
        blocks.append(describe(race, number, year, round_, driver, car, retirements))
        if race["positionNumber"].notna().any():  # not a race still to be run
            record(race, driver, car, retirements)  # only after the race is described
    return pd.concat(blocks, ignore_index=True)


def describe(race, number, year, round_, driver, car, retirements):
    """What is known about each driver before the race, plus what then happened."""
    grid = race["gridPositionNumber"].fillna(len(race))  # pit lane start: back of grid
    block = pd.DataFrame(
        {
            "race": number,
            "year": year,
            "round": round_,
            "driverId": race["driverId"].to_numpy(),
            "constructorId": race["constructorId"].to_numpy(),
            "grid": grid.to_numpy(),
            "log_grid": np.log(grid.to_numpy()),
            "driver": [driver.get(name) for name in race["driverId"]],
            "car": [car.get(name) for name in race["constructorId"]],
            "car_dnf": [retirements.get(name) for name in race["constructorId"]],
            "finish": race["positionNumber"].to_numpy(),
        }
    )
    for column in ["driver", "car", "car_dnf"]:  # compare with the rest of the field
        block[column] -= block[column].mean()
    for target, places in TARGETS.items():
        block[target] = (block["finish"] <= places).astype(float)
    return block


def record(race, driver, car, retirements):
    """Update the ratings with a finished race. `race` is in finishing order."""
    starters = len(race)
    for position, row in enumerate(race.itertuples(), start=1):
        retired = row.positionText == "DNF"
        if not retired:  # a retirement says nothing about pace
            score = (starters - position) / (starters - 1)
            driver.add(row.driverId, score)
            car.add(row.constructorId, score)
        retirements.add(row.constructorId, float(retired))


def sigmoid(z):
    return 1 / (1 + np.exp(-z))


def fit_logistic(x, y, weights):
    """Weighted ridge logistic regression. The first column is the intercept."""

    def loss(beta):
        z = x @ beta
        value = np.sum(weights * (np.logaddexp(0, z) - y * z)) + 0.5 * RIDGE * np.sum(beta[1:] ** 2)
        gradient = x.T @ (weights * (sigmoid(z) - y))
        gradient[1:] += RIDGE * beta[1:]
        return value, gradient

    return minimize(loss, np.zeros(x.shape[1]), jac=True, method="BFGS").x


def shift_to_sum(logits, places):
    """Shift all logits by one constant so the probabilities add up to `places`."""
    low, high = -30.0, 30.0
    for _ in range(60):
        middle = (low + high) / 2
        if sigmoid(logits + middle).sum() > places:
            high = middle
        else:
            low = middle
    return sigmoid(logits + low)


def fit_predict(table, race, model):
    """Fit on races before `race`, then predict it.

    Returns (probabilities for each target, the fitted model).
    """
    columns = MODELS[model]
    finished = table.groupby("race")["finish"].transform("count") > 0
    train = table[(table["race"] < race) & (table["year"] >= FIRST_TRAIN_YEAR) & finished]
    test = table[table["race"] == race]
    weights = 0.5 ** ((race - train["race"].to_numpy()) / TRAIN_HALF_LIFE)
    mean, std = train[columns].mean().to_numpy(), train[columns].std().to_numpy()

    def design(rows):
        scaled = (rows[columns].to_numpy() - mean) / std
        return np.column_stack([np.ones(len(rows)), scaled])

    odds, coefficients = {}, {}
    for target, places in TARGETS.items():
        beta = fit_logistic(design(train), train[target].to_numpy(), weights)
        odds[target] = shift_to_sum(design(test) @ beta, min(places, len(test) - 1))
        coefficients[target] = beta.tolist()
    # A podium can never be less likely than a win, nor points than a podium.
    odds["podium"] = np.maximum(odds["podium"], odds["win"])
    odds["points"] = np.maximum(odds["points"], odds["podium"])
    fitted = {"features": columns, "mean": mean.tolist(), "std": std.tolist(), "coef": coefficients}
    return odds, fitted


def contributions(rows, fitted, target="win"):
    """How much each factor pushes each driver's chance up or down (log odds)."""
    scaled = (rows[fitted["features"]] - fitted["mean"]) / fitted["std"]
    parts = scaled * fitted["coef"][target][1:]  # the first coefficient is the intercept
    return pd.DataFrame({name: parts[inputs].sum(axis=1) for name, inputs in FACTORS.items()})


def scores(actual, predicted):
    """Log loss and Brier score of each prediction. Lower is better."""
    p = np.clip(predicted, 1e-6, 1 - 1e-6)
    log_loss = -(actual * np.log(p) + (1 - actual) * np.log(1 - p))
    return log_loss, (actual - p) ** 2


def walk_forward(table, years=TEST_YEARS):
    """Predict every race of the test years using only the races before it."""
    blocks = []
    for race in sorted(table[table["year"].isin(years)]["race"].unique()):
        keep = ["race", "year", "round", "driverId", "grid", "finish", *TARGETS]
        block = table[table["race"] == race][keep].copy()
        for model in MODELS:
            odds, fitted = fit_predict(table, race, model)
            for target in TARGETS:
                block[f"p_{target}_{model}"] = odds[target]
            if model == "rating":
                for name, part in contributions(table[table["race"] == race], fitted).items():
                    block[f"why_{name}"] = part
        blocks.append(block)
    return pd.concat(blocks, ignore_index=True)


def summarise(predictions):
    """Compare the two models by season, with a 95% interval for the difference."""
    periods = [(str(year), predictions[predictions["year"] == year]) for year in TEST_YEARS]
    periods.append((f"{TEST_YEARS[0]}-{TEST_YEARS[-1] % 100}", predictions))
    random = np.random.default_rng(0)
    rows = []
    for period, part in periods:
        if part.empty:
            continue
        for target in TARGETS:
            actual = part[target].to_numpy()
            grid_loss, grid_brier = scores(actual, part[f"p_{target}_grid"].to_numpy())
            rating_loss, rating_brier = scores(actual, part[f"p_{target}_rating"].to_numpy())
            # Resample whole races, because drivers in one race are not independent.
            difference = pd.Series(rating_loss - grid_loss, index=part.index)
            by_race = difference.groupby(part["race"]).agg(["sum", "count"]).to_numpy()
            pick = random.integers(0, len(by_race), (5000, len(by_race)))
            resampled = by_race[pick, 0].sum(1) / by_race[pick, 1].sum(1)
            rows.append(
                {
                    "period": period,
                    "target": target,
                    "races": len(by_race),
                    "logloss_grid": grid_loss.mean(),
                    "logloss_rating": rating_loss.mean(),
                    "diff": (rating_loss - grid_loss).mean(),
                    "diff_lo": np.quantile(resampled, 0.025),
                    "diff_hi": np.quantile(resampled, 0.975),
                    "brier_grid": grid_brier.mean(),
                    "brier_rating": rating_brier.mean(),
                }
            )
    return pd.DataFrame(rows)


def reliability(predictions):
    """For bands of predicted chance, how often the thing actually happened."""
    edges = [0, 0.05, 0.1, 0.2, 0.35, 0.5, 0.7, 1.0]
    rows = []
    for target in TARGETS:
        for model in MODELS:
            column = f"p_{target}_{model}"
            bands = pd.cut(predictions[column], edges, include_lowest=True)
            for band, part in predictions.groupby(bands, observed=True):
                rows.append(
                    {
                        "target": target,
                        "model": model,
                        "bin": f"{max(band.left, 0):.2f}-{band.right:.2f}",
                        "n": len(part),
                        "predicted": part[column].mean(),
                        "actual": part[target].mean(),
                    }
                )
    return pd.DataFrame(rows)


def load_features():
    return features(results.load(FIRST_RATING_YEAR))


def backtest():
    """Score both models on the test years and write the results to OUT."""
    table = load_features()
    predictions = walk_forward(table)
    summary, bands = summarise(predictions), reliability(predictions)
    _, latest = fit_predict(table, table["race"].max(), "rating")

    OUT.mkdir(parents=True, exist_ok=True)
    predictions.to_parquet(OUT / "backtest_predictions.parquet", index=False)
    summary.to_csv(OUT / "backtest_summary.csv", index=False)
    bands.to_csv(OUT / "reliability.csv", index=False)
    (OUT / "model_coefficients.json").write_text(json.dumps(latest, indent=1), encoding="utf-8")

    print(summary.round(4).to_string(index=False))
    print(bands[bands["target"] != "points"].round(3).to_string(index=False))
    for model in MODELS:
        favourites = predictions.loc[predictions.groupby("race")[f"p_win_{model}"].idxmax()]
        by_year = favourites.groupby("year")["win"].sum().astype(int).to_dict()
        won = sum(by_year.values())
        print(f"{model} favourite won {won} of {len(favourites)} {by_year}")


def predict(year, round_):
    """Print the odds for one race."""
    table = load_features()
    race = table[(table["year"] == year) & (table["round"] == round_)]
    if race.empty:
        raise SystemExit("No results for that race in the data.")
    odds, _ = fit_predict(table, race["race"].iloc[0], "rating")
    percent = {target: (100 * p).round(1) for target, p in odds.items()}
    shown = race[["driverId", "grid", "finish"]].assign(**percent)
    print(shown.sort_values("win", ascending=False).to_string(index=False))
