"""Where will each driver qualify? Predicted from practice, before qualifying starts.

Everything is a share of a lap time against the middle of the field: -0.005 is half
a percent faster, about 0.45 s on a 90 s lap. Four things are known beforehand:
    practice       the driver's best sectors added up, against the others, later
                   sessions counting more (from 2024, sprint weekends average this
                   with sprint qualifying)
    team_practice  the same, averaged over both cars
    form           how the driver qualified at earlier races
    team_form      how the team qualified at earlier races
A weighted sum is fitted on earlier seasons only. Chances of pole and the rest come
from adding the model's past misses to it many times over. See docs/qualifying.md.
"""

import numpy as np
import pandas as pd

from boxbox import pace, results
from boxbox.clean import DRY, RACE

FIRST_SEASON = 2018
INPUTS = ["practice", "team_practice", "form", "team_form"]
SESSION_WEIGHT = {"Practice 1": 1, "Practice 2": 2, "Practice 3": 4}
SECTORS = ["s1", "s2", "s3"]
SLOW = 1.07  # drop practice laps over 107% of the session's fastest
FORM_HALF_LIFE = 5  # races
FAR = 0.04  # a bigger gap from the middle counts as this much (a crash, rain)
NO_HISTORY = 0.01  # assumed for a driver and team with nothing to go on
PLACES = {"pole": 1, "top3": 3, "q3": 10}
# What a driver's predicted gap is made of, for explaining it in words.
FACTORS = {"practice": ["practice", "team_practice"], "form": ["form", "team_form"]}
SIMULATIONS = 20_000


def quick_laps(practice):
    """Practice laps that show speed: dry tyres, not into or out of the pits, not deleted."""
    usable = (
        practice["time"].notna()
        & practice["pin"].isna()
        & practice["pout"].isna()
        & ~practice["del"].fillna(False).astype(bool)
        & practice["compound"].isin(DRY)
    )
    laps = practice[usable.fillna(False).astype(bool)]
    fastest = laps.groupby([*RACE, "session"])["time"].transform("min")
    return laps[laps["time"] <= SLOW * fastest]


def practice_gaps(practice, sprints):
    """Each driver's gap to the middle of the field in practice, one row per weekend.

    `sprints` lists the sprint weekends. Only their first session is used: in some
    seasons the second one was run after qualifying.
    """
    laps = quick_laps(practice)
    sprint = laps.set_index(RACE).index.isin(sprints.set_index(RACE).index)
    laps = laps[~sprint | (laps["session"] == "Practice 1").to_numpy()]

    session = [*RACE, "session"]
    best = laps.groupby([*session, "drv"])[SECTORS].min().sum(axis=1, min_count=len(SECTORS))
    best = best.dropna().rename("ideal").reset_index()
    middle = best.groupby(session)["ideal"].transform("median")
    weight = best["session"].map(SESSION_WEIGHT)
    best = best.assign(weighted=(best["ideal"] / middle - 1) * weight, weight=weight)
    totals = best.groupby([*RACE, "drv"], as_index=False)[["weighted", "weight"]].sum()
    return totals.assign(practice=totals["weighted"] / totals["weight"])[[*RACE, "drv", "practice"]]


def centred(values, table):
    """Values minus the middle value of their qualifying session."""
    return values - values.groupby([table["season"], table["round"]]).transform("median")


def recent(values):
    """Recency-weighted average of everything before each row."""
    return values.shift(1).ewm(halflife=FORM_HALF_LIFE, ignore_na=True).mean()


def table(entries, practice):
    """One row per driver per qualifying: the inputs, and what then happened.

    `entries` is results.qualifying() and `practice` the downloaded practice laps.
    No input uses anything from that qualifying session or a later one.
    """
    sprints = entries.loc[entries["sprint"], RACE].drop_duplicates()
    d = entries.merge(practice_gaps(practice, sprints), on=[*RACE, "drv"], how="left")
    d = d.sort_values(["season", "round", "position"], ignore_index=True)
    d["actual"] = centred(d["gap"], d).clip(-FAR, FAR)

    d["form"] = d.groupby("drv")["actual"].transform(recent)
    # One number per team and race first, so a teammate's result today is never seen.
    teams = d.groupby(["team", "season", "round"], sort=False)["actual"].mean().reset_index()
    teams["team_form"] = teams.groupby("team")["actual"].transform(recent)
    d = d.merge(teams.drop(columns="actual"), on=["team", "season", "round"], how="left")
    d["form"] = d["form"].fillna(d["team_form"]).fillna(NO_HISTORY)
    d["team_form"] = d["team_form"].fillna(d["form"])

    d["has_practice"] = d["practice"].notna()
    both = pd.concat(
        [centred(d["practice"], d), centred(d["sprint_gap"], d).clip(-FAR, FAR)], axis=1
    )
    d["practice"] = both.mean(axis=1).fillna(d["form"])  # no usable lap: go on form
    d["team_practice"] = d.groupby(["season", "round", "team"])["practice"].transform("mean")
    return d


def fit(rows, inputs=INPUTS):
    """Weights for the inputs, and the misses they leave on the rows they learned from."""
    learn = rows.dropna(subset=["actual"])
    weights, _ = pace.fit(learn.rename(columns={"actual": "pace"}), inputs)
    misses = learn["actual"] - sum(learn[name] * weight for name, weight in weights.items())
    return weights, misses.to_numpy(float)


def predict(rows, weights):
    """Expected gap for each driver in one qualifying, against the middle of the field."""
    gap = sum(rows[name] * weight for name, weight in weights.items())
    return gap - gap.median()


def contributions(rows, weights):
    """How much each factor helps each driver. Higher is better, so a smaller gap."""
    return pd.DataFrame(
        {
            name: -sum(rows[column] * weights[column] for column in columns)
            for name, columns in FACTORS.items()
        }
    )


def chances(expected, misses, seed=0):
    """Chance of pole, top three and Q3 (top ten) for each expected gap.

    Each simulated session adds a randomly chosen past miss to every driver.
    """
    random = np.random.default_rng(seed)
    times = np.asarray(expected) + random.choice(misses, (SIMULATIONS, len(expected)))
    places = times.argsort(axis=1).argsort(axis=1)
    return pd.DataFrame(
        {name: (places < count).mean(axis=0) for name, count in PLACES.items()},
        index=getattr(expected, "index", None),
    )


def load():
    """The table of every qualifying since FIRST_SEASON, from the downloaded data."""
    practice = pd.read_parquet("data/practice.parquet")
    return table(results.qualifying(FIRST_SEASON), practice)


def forecast(rows, season, race):
    """The prediction for one weekend, fitted on earlier seasons only."""
    here = rows[(rows["season"] == season) & (rows["race"] == race)]
    if here.empty:
        known = sorted(rows.loc[rows["season"] == season, "race"].unique())
        raise ValueError(f"no qualifying for {race!r} in {season}. Known: {', '.join(known)}")
    earlier = rows[rows["season"] < season]
    if earlier.empty:
        raise ValueError(f"nothing to learn from before {season}")
    here = here.sort_values("drv")  # the rows arrive in finishing order
    weights, misses = fit(earlier)
    expected = predict(here, weights)
    shown = here[["drv", "team", "position", "has_practice"]].assign(
        behind=expected - expected.min(), **chances(expected, misses)
    )
    return shown.iloc[np.argsort(expected.to_numpy(), kind="stable")]


def describe(rows, season, race):
    """Print the predicted qualifying order beside what happened."""
    shown = forecast(rows, season, race)
    print(f"{season} {race}: predicted before qualifying\n")
    print("     driver  team           behind   pole  top 3     Q3   actual")
    for place, x in enumerate(shown.itertuples(), start=1):
        note = "" if x.has_practice else "  (no usable practice lap)"
        print(
            f"{place:>3}. {x.drv:<7} {x.team:<14} {x.behind:>5.2%}  {x.pole:>5.0%}"
            f"  {x.top3:>5.0%}  {x.q3:>5.0%}   {x.position:>5}{note}"
        )
