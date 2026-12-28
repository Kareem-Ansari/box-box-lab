"""When will the team actually stop?

    python -m boxbox likely-stop --race "Bahrain Grand Prix" --compound MEDIUM
    python -m boxbox likely-stop --race "Bahrain Grand Prix" --compound MEDIUM \
        --lap 20 --age 20 --track sc --gap-ahead 1.2 --gap-behind 4

A logistic regression looks at one car on one lap and says how likely it is to pit at
the end of it: tyre age against the usual stint length, how far the race has run,
safety car, gaps, and whether the cars around it just stopped. Chaining laps gives the
chance of stopping within 3 laps and the lap the stop will probably come.

Gradient boosted trees were tried and scored about the same, so the simpler model is
used: it needs no extra package and is a short list of numbers to export.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import expit

from boxbox.circuits import COMPOUNDS, GREEN, SC, VSC, pit_loss, stint_shares
from boxbox.clean import DRY, RACE

GAP_CAP = 30.0  # seconds; beyond this another car makes no difference
USUAL_GAP = 1.5  # seconds; assumed before the race, when gaps are not known
RIDGE = 1.0
# Points where an input's effect may change slope.
BENDS = {
    "past_usual": [-15, -10, -5, 0, 5, 10],
    "race_share": [0.15, 0.3, 0.5, 0.7, 0.85],
    "age": [3, 8, 15, 25],
    "laps_left": [5, 10, 20],
}
NOW_ONLY = ["sc", "vsc", "ahead_pitted", "behind_pitted"]  # unknown for later laps


def lap_rows(d):
    """One row per car and lap in dry races, with what was known during that lap.

    Takes the output of circuits.prepare_laps. `pits` says it stopped at the end.
    """
    d = d[~d["wet_race"]].sort_values(RACE + ["drv", "lap"], ignore_index=True)
    total = d.groupby(RACE)["lap"].transform("max")
    by_driver = d.groupby(RACE + ["drv"])
    pits = d["pin"].notna() & by_driver["pout"].shift(-1).notna()

    # Who was just ahead and behind when this lap started, and did they stop?
    order = d.sort_values(RACE + ["lap", "sesT"])
    on_lap = order.groupby(RACE + ["lap"])["sesT"]
    stopped = order["pin"].notna().astype(float)
    near = order.groupby(RACE + ["lap"])
    around = pd.DataFrame(
        {
            "gap_ahead": on_lap.diff(),
            "gap_behind": -on_lap.diff(-1),
            "ahead_pitted": stopped.groupby([order[c] for c in RACE + ["lap"]]).shift(1),
            "behind_pitted": stopped.groupby([order[c] for c in RACE + ["lap"]]).shift(-1),
        },
        index=near.obj.index,
    ).reindex(d.index)
    before = around.groupby([d[c] for c in RACE + ["drv"]]).shift(1)

    new_stint = d["compound"].where(d["compound"].isin(DRY))
    first = new_stint.groupby([d[c] for c in RACE + ["drv"]]).transform("first")
    other = new_stint.ne(first) & new_stint.notna()
    two_used = other.astype(int).groupby([d[c] for c in RACE + ["drv"]]).cummax()

    rows = d[["season", "race", "circuit", "drv", "stint", "lap", "compound", "life"]]
    rows = rows.assign(
        total=total,
        pits=pits,
        sc=(d["state"] == SC).astype(float),
        vsc=(d["state"] == VSC).astype(float),
        two_used=two_used.astype(float),
        gap_ahead=before["gap_ahead"].clip(0, GAP_CAP).fillna(GAP_CAP),
        gap_behind=before["gap_behind"].clip(0, GAP_CAP).fillna(GAP_CAP),
        ahead_pitted=before["ahead_pitted"].fillna(0),
        behind_pitted=before["behind_pitted"].fillna(0),
    )
    usable = (
        rows["compound"].isin(COMPOUNDS)
        & rows["life"].notna()
        & (rows["lap"] > 1)
        & (rows["lap"] < rows["total"])
        & ~d["red"]
    )
    return rows[usable.astype(bool)].astype({"compound": str})


class Circumstances:
    """What the model knows about each circuit, from earlier seasons only."""

    def __init__(self, history, season):
        self.history = history
        # The first season has nothing earlier, so it describes itself (training only).
        self.cut = max(season, int(history.stints["season"].min()) + 1)
        self.known = {}

    def circuit(self, track):
        """Usual stint (share of the race), wear and green-flag pit loss."""
        if track not in self.known:
            typical, _ = stint_shares(self.history.stints, self.cut, track)
            nets = [self.history.net(self.cut, track, c) for c in COMPOUNDS]
            fuel = self.history.fuel[max(s for s in self.history.fuel if s < self.cut)]
            wear = {
                c: max((n if n is not None else 0.0) - fuel, 0.0)
                for c, n in zip(COMPOUNDS, nets, strict=True)
            }
            loss = pit_loss(self.history.stops, self.cut, track)[GREEN]
            self.known[track] = {"usual": typical, "wear": wear, "pit_loss": loss}
        return self.known[track]


def features(rows, known):
    """The model's inputs for rows from one season."""
    facts = [known.circuit(track) for track in rows["circuit"]]
    pairs = list(zip(facts, rows["compound"], strict=True))
    total, lap = rows["total"].to_numpy(float), rows["lap"].to_numpy(float)
    life = rows["life"].to_numpy(float)
    return pd.DataFrame(
        {
            "age": life,
            "past_usual": life - np.array([f["usual"][c] for f, c in pairs]) * total,
            "age_share": life / total,
            "race_share": lap / total,
            "laps_left": total - lap,
            "soft": (rows["compound"] == "SOFT").to_numpy(float),
            "hard": (rows["compound"] == "HARD").to_numpy(float),
            "stops_done": rows["stint"].to_numpy(float) - 1,
            "two_used": rows["two_used"].to_numpy(float),
            **{
                name: rows[name].to_numpy(float)
                for name in ["sc", "vsc", "gap_ahead", "gap_behind"]
            },
            "ahead_pitted": rows["ahead_pitted"].to_numpy(float),
            "behind_pitted": rows["behind_pitted"].to_numpy(float),
            "wear": np.array([f["wear"][c] for f, c in pairs]),
            "pit_loss": np.array([f["pit_loss"] for f in facts]),
        },
        index=rows.index,
    )


def table(history, rows):
    """Features for rows from any seasons, each described using only earlier ones."""
    parts = [
        features(season_rows, Circumstances(history, season))
        for season, season_rows in rows.groupby("season")
    ]
    return pd.concat(parts).reindex(rows.index)


def expand(x):
    """Add the bends and the few combinations a straight-line model cannot find itself."""
    columns = [x.to_numpy(float)]
    for name, points in BENDS.items():
        value = x[name].to_numpy(float)
        columns += [np.maximum(value - point, 0)[:, None] for point in points]
    share = x["age_share"].to_numpy(float)
    for extra in (
        x["sc"] * share,  # a safety car matters more on old tyres
        x["vsc"] * share,
        x["sc"] * x["two_used"],
        (1 - x["two_used"]) * (x["laps_left"] < 15),  # the rules force a stop soon
        np.minimum(x["gap_ahead"], 3),
        np.minimum(x["gap_behind"], 3),
    ):
        columns.append(np.asarray(extra, dtype=float)[:, None])
    return np.column_stack(columns)


@dataclass
class Model:
    """Logistic regression as plain numbers."""

    mean: np.ndarray
    scale: np.ndarray
    weights: np.ndarray  # first one is the constant

    def chance(self, inputs):
        """Chance of pitting at the end of the lap, for rows of expanded inputs."""
        z = (inputs - self.mean) / self.scale
        return expit(self.weights[0] + z @ self.weights[1:])


def fit_logistic(inputs, pitted):
    mean, scale = inputs.mean(axis=0), inputs.std(axis=0)
    scale = np.where(scale > 0, scale, 1.0)
    z = np.column_stack([np.ones(len(inputs)), (inputs - mean) / scale])

    def loss(weights):
        score = z @ weights
        penalty = 0.5 * RIDGE * weights[1:] @ weights[1:]
        value = np.sum(np.logaddexp(0, score) - pitted * score) + penalty
        slope = z.T @ (expit(score) - pitted)
        slope[1:] += RIDGE * weights[1:]
        return value, slope

    found = minimize(loss, np.zeros(z.shape[1]), jac=True, method="L-BFGS-B",
                     options={"maxiter": 1000})  # fmt: skip
    return Model(mean, scale, found.x)


def later_rows(row, laps):
    """The same car on each of the next `laps` laps, if it stays out and stays green."""
    rows = pd.DataFrame([row] * laps).reset_index(drop=True)
    ahead = np.arange(laps)
    rows["lap"] += ahead
    rows["life"] += ahead
    rows.loc[1:, NOW_ONLY] = 0.0
    return rows


def outlook(model, known, row):
    """For one car: chance of stopping within 3 laps, and when the stop will probably come.

    `row` is one row like lap_rows gives. Returns (within 3, chance for each lap).
    """
    rows = later_rows(row, int(row["total"] - row["lap"]))
    hazard = model.chance(expand(features(rows, known)))
    still_out = np.cumprod(1 - hazard)
    first_time = hazard * np.r_[1.0, still_out[:-1]]
    return float(1 - still_out[: min(3, len(still_out))][-1]), first_time


def likely_lap(first_time, lap):
    """The lap by which the stop is more likely than not, or None."""
    reached = np.nonzero(np.cumsum(first_time) >= 0.5)[0]
    return int(lap + reached[0]) if len(reached) else None


def live_row(track, total, state, gap_ahead, gap_behind):
    """One row, like lap_rows gives, for a car the user describes."""
    return {
        "circuit": track,
        "total": total,
        "lap": max(state.lap, 2),
        "life": state.age + (state.lap == 1),
        "compound": state.compound,
        "stint": state.stops + 1,
        "two_used": float(any(c != state.compound for c in state.used)),
        "sc": float(state.track == "sc"),
        "vsc": float(state.track == "vsc"),
        "gap_ahead": min(max(gap_ahead, 0.0), GAP_CAP),
        "gap_behind": min(max(gap_behind, 0.0), GAP_CAP),
        "ahead_pitted": 0.0,
        "behind_pitted": 0.0,
    }


def describe(history, season, track, laps, state, gap_ahead, gap_behind):
    """Fit on all earlier seasons and print what one car will probably do."""
    rows = lap_rows_before(history, season)
    model = fit_logistic(expand(table(history, rows)), rows["pits"].to_numpy(float))
    total = laps or history.laps_at(season, track)
    if not 1 <= state.lap < total or not 1 <= state.age <= 100:
        raise ValueError(f"lap must be from 1 to {total - 1}, tyre age from 1 to 100")
    row = live_row(track, total, state, gap_ahead, gap_behind)
    soon, first_time = outlook(model, Circumstances(history, season), row)
    lap = likely_lap(first_time, row["lap"])
    print(f"{season} {track}, {total} laps, {state.compound}, lap {state.lap}")
    print(f"  chance of stopping within 3 laps: {soon:.0%}")
    print(f"  stops by the flag: {first_time.sum():.0%}")
    if lap is not None:
        print(f"  the stop is more likely than not by lap {lap}")


def lap_rows_before(history, season):
    rows = lap_rows(history.laps)
    rows = rows[rows["season"] < season]
    if rows.empty:
        raise ValueError(f"no races before {season} to learn from")
    return rows
