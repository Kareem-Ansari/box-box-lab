"""Per-circuit facts the pit window needs: pit loss, safety cars, stint lengths, tyre pace.

Every function that describes a circuit takes `season` and reads only earlier seasons,
so the same code serves a forecast and a fair backtest. These use every lap, not the
clean laps, because in-laps, out-laps and safety car laps are what is being measured.
"""

import numpy as np
import pandas as pd

from boxbox.clean import DRY, RACE
from boxbox.compounds import modern_names
from boxbox.tyre import circuit, design, estimate, fit_fuel, fit_wear, prepare

COMPOUNDS = ["SOFT", "MEDIUM", "HARD"]
GREEN, SC, VSC = 0, 1, 2  # track states
PIT_YEARS = 3  # pit lanes change, so only recent stops count
# Laps, from the in-lap, over which a stop's cost is counted. Behind a safety car the
# stopping car needs a few laps to catch the queue again, so two would overstate it.
STOP_LAPS = {GREEN: 2, SC: 4, VSC: 2}
PRIOR_STOPS = 10  # pull towards the all-circuit pit loss
PRIOR_SC_LAPS = 300  # pull towards the all-circuit safety car rate
PRIOR_STINTS = 20  # pull towards the all-circuit stint length
LIMIT_QUANTILE = 0.95  # no planned stint is longer than this share of past stints
GREEN_LOSS = (10.0, 45.0)  # seconds; outside this a stop had a penalty or a repair
NEUTRAL_LOSS = (-10.0, 45.0)
MAX_OFFSET = 2.0  # seconds; a larger compound gap means the fit failed


def prepare_laps(laps):
    """Add the circuit name and modern compound names. Takes the output of add_context."""
    d = modern_names(laps)
    names = [circuit(s, r) for s, r in zip(d["season"], d["race"], strict=True)]
    status = d["status"].fillna("").astype(str)
    state = np.select(
        [status.str.contains("4"), status.str.contains("[67]")], [SC, VSC], default=GREEN
    )
    return d.assign(circuit=names, state=state, red=status.str.contains("5"))


def pit_stops(d):
    """One row per stop in a dry race: seconds lost compared with the cars staying out."""
    d = d[~d["wet_race"]].sort_values(RACE + ["drv", "lap"], ignore_index=True)
    pitting = d["pin"].notna() | d["pout"].notna()
    field = d[~pitting].groupby(RACE + ["lap"])["time"].median().rename("field")
    d = d.join(field, on=RACE + ["lap"])
    ordinary = d[~pitting & (d["state"] == GREEN)]
    pace = (ordinary["time"] - ordinary["field"]).groupby([ordinary[c] for c in RACE + ["drv"]])
    d = d.join(pace.median().rename("pace"), on=RACE + ["drv"])
    d = d.assign(extra=d["time"] - d["field"] - d["pace"])

    by_driver = d.groupby(RACE + ["drv"])
    loss = pd.Series(np.nan, index=d.index)
    for state, count in STOP_LAPS.items():
        total = sum(by_driver["extra"].shift(-i) for i in range(count))
        # Leave out stops followed by another stop or a red flag within the laps counted.
        usable = d["pin"].notna() & (d["state"] == state) & ~d["red"]
        for i in range(1, count):
            usable &= by_driver["pin"].shift(-i).isna()
            usable &= by_driver["red"].shift(-i).eq(False)
        usable &= by_driver["pout"].shift(-1).notna()
        low, high = GREEN_LOSS if state == GREEN else NEUTRAL_LOSS
        usable &= (total > low) & (total < high)
        loss = loss.mask(usable, total)
    stops = d.assign(loss=loss).dropna(subset=["loss"])
    return stops[RACE + ["circuit", "drv", "lap", "state", "loss"]]


def pit_loss(stops, season, track):
    """Seconds lost by a stop under green, SC and VSC at this circuit."""
    past = stops[(stops["season"] < season) & (stops["season"] >= season - PIT_YEARS)]
    green = past[past["state"] == GREEN]
    everywhere = green["loss"].median()
    here = green[green["circuit"] == track]["loss"]
    middle = here.median() if len(here) else everywhere
    loss = (middle * len(here) + everywhere * PRIOR_STOPS) / (len(here) + PRIOR_STOPS)

    # Too few neutralised stops per circuit, so their saving is pooled over all of them.
    earlier = stops[stops["season"] < season]
    typical = earlier[earlier["state"] == GREEN]["loss"].median()
    ratios = []
    for state in (SC, VSC):
        seen = earlier[earlier["state"] == state]["loss"]
        ratios.append(float(np.clip(seen.median() / typical, 0, 1)) if len(seen) else 1.0)
    return float(loss), float(loss * ratios[0]), float(loss * ratios[1])


def neutralisations(d):
    """One row per dry race: safety car and VSC periods, as seen by the leader.

    Lap 1 is kept apart: `sc_lap1` and `vsc_lap1` say whether one was out on it, `sc_later`
    and `vsc_later` count those that began afterwards, and `quiet_later` counts the green
    laps after lap 1.
    """
    leader = d[~d["wet_race"] & (d["pos"] == 1)].drop_duplicates(RACE + ["lap"])
    rows = []
    for (season, race), laps in leader.sort_values("lap").groupby(RACE):
        state = laps["state"].to_numpy()
        later = laps["lap"].to_numpy() > 1
        row = {"season": season, "race": race, "circuit": laps["circuit"].iat[0]}
        row["laps"] = len(state)
        row["quiet_later"] = int(((state == GREEN) & later).sum())
        for name, code in (("sc", SC), ("vsc", VSC)):
            active = state == code
            begins = active & ~np.r_[False, active[:-1]]
            row[f"{name}_starts"] = int(begins.sum())
            row[f"{name}_later"] = int((begins & later).sum())
            row[f"{name}_lap1"] = bool((active & ~later).any())
            row[f"{name}_laps"] = int(active.sum())
        rows.append(row)
    return pd.DataFrame(rows)


def safety_car(periods, season, track):
    """3 by 3 table: chance of going from one track state to another on the next lap.

    The chance of one beginning is measured after lap 1 only. Lap 1 brings a safety car far
    more often than any other lap, and no plan or simulation starts one there, so counting
    it would put too many into the rest of the race.
    """
    past = periods[periods["season"] < season]
    here = past[past["circuit"] == track]
    start, stay = [], []
    for name in ("sc", "vsc"):
        average = past[f"{name}_later"].sum() / past["quiet_later"].sum()
        starts = here[f"{name}_later"].sum() + average * PRIOR_SC_LAPS
        start.append(starts / (here["quiet_later"].sum() + PRIOR_SC_LAPS))
        length = past[f"{name}_laps"].sum() / max(past[f"{name}_starts"].sum(), 1)
        stay.append(1 - 1 / max(length, 1))
    return np.array(
        [
            [1 - start[0] - start[1], start[0], start[1]],
            [1 - stay[0], stay[0], 0],
            [1 - stay[1], 0, stay[1]],
        ]
    )


def safety_car_summary(periods):
    """One row per circuit: in how many dry races a safety car or VSC came out."""
    seen = periods.assign(
        sc=periods["sc_starts"] > 0, vsc=periods["vsc_starts"] > 0, lap1=periods["sc_lap1"]
    )
    return seen.groupby("circuit", as_index=False).agg(
        races=("season", "size"), sc=("sc", "sum"), vsc=("vsc", "sum"), lap1=("lap1", "sum")
    )


def stint_lengths(d):
    """One row per dry-tyre stint: how much of the race distance the tyre had run."""
    d = d[~d["wet_race"] & d["compound"].isin(DRY)]
    total = d.groupby(RACE)["lap"].max().rename("total")
    stints = d.groupby(RACE + ["circuit", "drv", "stint"], as_index=False).agg(
        compound=("compound", "first"),
        life=("life", "max"),
        pitted=("pin", "count"),
        team=("team", "first"),
    )
    stints = stints.join(total, on=RACE)
    return stints.assign(share=stints["life"] / stints["total"]).dropna(subset=["share"])


def stint_shares(stints, season, track):
    """Typical and longest stint for each compound, as shares of the race distance.

    Typical uses stints that ended with a stop, as those were the team's choice.
    """
    past = stints[stints["season"] < season]
    typical, longest = {}, {}
    for compound in COMPOUNDS:
        used = past[past["compound"] == compound]
        here = used[used["circuit"] == track]
        for result, pick in (
            (typical, lambda s: s[s["pitted"] > 0]["share"].median()),
            (longest, lambda s: s["share"].quantile(LIMIT_QUANTILE)),
        ):
            everywhere = pick(used)
            local = pick(here)
            count = len(here) if np.isfinite(local) else 0
            local = local if count else 0.0
            blend = (local * count + everywhere * PRIOR_STINTS) / (count + PRIOR_STINTS)
            result[compound] = float(min(blend, 1.0))
    return typical, longest


def compound_offsets(d):
    """For each dry race: how much slower a new tyre of each compound is than a new medium."""
    fuel = fit_fuel(d)
    rows = []
    for (season, name), race in d.groupby(RACE):
        X = design(race)
        y = race["time"].to_numpy(float) - fuel[season] * race["lap"].to_numpy(float)
        coef = pd.Series(np.linalg.lstsq(X.to_numpy(), y, rcond=None)[0], index=X.columns)
        counts = race["compound"].value_counts()
        if counts.get("MEDIUM", 0) < 30:
            continue
        for compound in ("SOFT", "HARD"):
            if counts.get(compound, 0) >= 30:
                offset = coef.get(compound, 0.0) - coef.get("MEDIUM", 0.0)
                if abs(offset) <= MAX_OFFSET:
                    rows.append((season, name, circuit(season, name), compound, offset))
    return pd.DataFrame(rows, columns=["season", "race", "circuit", "compound", "offset"])


def pace_offsets(offsets, season):
    """Seconds a new soft and hard are off a new medium, pooled over all earlier races.

    One race says very little about this (the fit often gets the sign wrong), so
    there is no per-circuit value. Softer is never allowed to be slower.
    """
    past = offsets[offsets["season"] < season]
    middle = past.groupby("compound")["offset"].median()
    return {
        "SOFT": float(min(middle["SOFT"], 0.0)),
        "MEDIUM": 0.0,
        "HARD": float(max(middle["HARD"], 0.0)),
    }


def forecast_misses(wear):
    """For every past race: actual change per lap minus what would have been forecast."""
    rows = []
    for x in wear.itertuples():
        expected = estimate(wear, x.season, x.circuit, x.compound)
        if expected is not None:
            rows.append((x.season, x.race, x.compound, x.net - expected))
    return pd.DataFrame(rows, columns=["season", "race", "compound", "miss"])


class History:
    """Everything measured from past laps, ready to describe any season's circuit."""

    def __init__(self, laps):
        """Takes the output of add_context."""
        d = prepare_laps(laps)
        clean_laps = prepare(laps)
        self.laps = d
        self.fuel = fit_fuel(clean_laps)
        self.wear = fit_wear(clean_laps, self.fuel)
        self.offsets = compound_offsets(clean_laps)
        self.stops = pit_stops(d)
        self.periods = neutralisations(d)
        self.stints = stint_lengths(d)

        self.misses = forecast_misses(self.wear)

    def net(self, season, track, compound):
        return estimate(self.wear, season, track, compound)

    def laps_at(self, season, track):
        """Race distance the last time this circuit held a race before `season`."""
        past = self.periods[(self.periods["season"] < season) & (self.periods["circuit"] == track)]
        if past.empty:
            raise ValueError(f"no earlier dry race at {track}: give the number of laps")
        return int(past.sort_values("season")["laps"].iat[-1])

    def uncertainty(self, season):
        """How far wear forecasts have missed before: spread per compound, and how alike.

        The second number is the average correlation between compounds' misses in the
        same race (a track that wears one tyre more than expected tends to wear all).
        """
        past = self.misses[self.misses["season"] < season]
        table = past.pivot_table(index=RACE, columns="compound", values="miss")
        spread = table.std().reindex(COMPOUNDS)
        alike = table.reindex(columns=COMPOUNDS).corr().to_numpy()[np.triu_indices(3, 1)]
        return spread.fillna(spread.max()).to_numpy(), float(np.clip(np.nanmean(alike), 0, 1))
