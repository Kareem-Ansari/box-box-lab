"""The weekend that has not finished yet: who is in it and, once run, how they qualified.

    python -m boxbox download-qualifying     # -> data/live.json

F1DB publishes a release after each race, which is too late to predict it. Until then the
lap data has everything needed: who drove in practice, and every lap of qualifying. The
order worked out from those laps is provisional. It does not include grid penalties.

The lap files are third-party input, read through the same checks as in laps.py.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from boxbox import laps, results

LIVE_FILE = Path("data/live.json")
QUALIFYING = "Qualifying"
SPRINT_QUALIFYING = "Sprint Qualifying"
WEEKEND = ["season", "round"]


def calendar(path=results.ARCHIVE):
    """Every race F1DB knows of, past and to come, with the lap data's name for it."""
    races = results.read_table("f1db-races.csv", path)
    races = races[["year", "round", "qualifyingDate", "qualifyingTime", "sprintRaceDate"]]
    races = races.merge(results.race_names(path), on=["year", "round"])
    return races.rename(columns={"year": "season"}).sort_values(WEEKEND, ignore_index=True)


def upcoming(races, completed):
    """The calendar rows after the last race that has results."""
    season, round_ = max(completed)
    later = (races["season"] > season) | ((races["season"] == season) & (races["round"] > round_))
    return races[later]


def classify(table, status):
    """The qualifying order from its laps: drv, position and gap to the fastest.

    `table` is the session's laps and `status` the timing feed's session status. A part of
    qualifying starts at the first "Started" after a "Finished", so a restart after a red
    flag does not count as a new part. Drivers who reached a later part rank ahead, and
    within a part the best lap that was not deleted decides.
    """
    starts, between_parts = [], True
    for time, state in zip(status["Time"], status["Status"], strict=True):
        if state == "Started" and between_parts:
            starts.append(float(time))
            between_parts = False
        between_parts = between_parts or state == "Finished"
    if len(starts) != 3:
        raise ValueError(f"expected 3 parts of qualifying, found {len(starts)}")

    part = np.searchsorted(starts, table["sesT"].to_numpy(float), side="right")
    counted = table["time"].where(~table["del"].fillna(False).astype(bool))
    d = pd.DataFrame({"drv": table["drv"].to_numpy(), "part": part, "time": counted.to_numpy()})
    d = d[table["sesT"].notna().to_numpy()]
    reached = d.groupby("drv")["part"].max()
    best = d.groupby(["drv", "part"])["time"].min()
    order = pd.DataFrame(
        {
            "drv": reached.index,
            "part": reached.to_numpy(),
            "time": [best[(drv, last)] for drv, last in reached.items()],
        }
    ).sort_values(["part", "time", "drv"], ascending=[False, True, True], ignore_index=True)
    fastest = d["time"].min()
    overall = d.groupby("drv")["time"].min()
    return pd.DataFrame(
        {
            "drv": order["drv"],
            "position": np.arange(1, len(order) + 1),
            "gap": (overall.reindex(order["drv"]) / fastest - 1).to_numpy(),
        }
    )


def fetch_sessions(session, season, commit, race):
    """The order of each qualifying session of one weekend that has been run."""
    found = {}
    for name in (SPRINT_QUALIFYING, QUALIFYING):
        table, _ = laps.load_session(session, season, commit, race, name)
        if table is None:
            continue
        info = laps.get_json(session, season, commit, f"{race}/{name}/session_info.json")
        if info is None:
            continue
        try:
            order = classify(table, info["session_status"])
        except ValueError as error:  # an unusual session must not stop the whole site
            print(f"{season} {race} {name}: left out: {error}")
            continue
        found[name] = json.loads(order.to_json(orient="records"))  # NaN becomes null
    return found


def fetch(weekends):
    """Download the qualifying sessions of each (season, race) that has been run."""
    session = laps.make_session()
    indexes, fetched = {}, []
    for season, race in weekends:
        if season not in indexes:
            indexes[season] = laps.season_index(season)
        commit, races = indexes[season]
        if race in races:
            sessions = fetch_sessions(session, season, commit, race)
            fetched.append({"season": season, "race": race, "sessions": sessions})
    return fetched


def waiting_weekends(practice, path=results.ARCHIVE):
    """Weekends with practice laps but no race result yet, as (season, race)."""
    done = results.load(2018, path)
    ahead = upcoming(calendar(path), set(zip(done["year"], done["round"], strict=True)))
    seen = set(zip(practice["season"], practice["race"], strict=True))
    return [(int(x.season), x.race) for x in ahead.itertuples() if (x.season, x.race) in seen]


def download(out=LIVE_FILE):
    """Save the qualifying order of the weekend in progress, if there is one."""
    practice = pd.read_parquet("data/practice.parquet", columns=["season", "race"])
    content = fetch(waiting_weekends(practice))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(content), encoding="utf-8")
    for weekend in content:
        ran = ", ".join(weekend["sessions"]) or "no qualifying yet"
        print(f"{weekend['season']} {weekend['race']}: {ran}")
    if not content:
        print("No weekend in progress.")


def load(path=LIVE_FILE):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def identify(lineup, season, path=results.ARCHIVE):
    """F1DB driver and team ids for the drivers in the lap data.

    `lineup` has drv (three-letter code) and team (the lap data's name). The team id is the
    one most of that team's drivers belong to, so a stand-in counts for the team they
    drove for. Drivers F1DB does not list for the season are left out, and named.
    """
    entrants = results.read_table("f1db-seasons-entrants-drivers.csv", path)
    codes = results.read_table("f1db-drivers.csv", path)[["id", "abbreviation"]]
    entrants = entrants[entrants["year"] == season].merge(codes, left_on="driverId", right_on="id")
    # A regular driver wins over a test driver with the same code or a second team.
    entrants = entrants.sort_values("testDriver", kind="stable").drop_duplicates("abbreviation")

    known = lineup.merge(entrants, left_on="drv", right_on="abbreviation", how="left")
    unknown = sorted(known.loc[known["driverId"].isna(), "drv"])
    if unknown:
        print(f"{season}: not in F1DB yet, left out: {', '.join(unknown)}")
    known = known.dropna(subset=["driverId"])
    teams = known.groupby("team")["constructorId"].agg(lambda ids: ids.mode().iloc[0])
    return known.assign(constructorId=known["team"].map(teams))[
        ["drv", "driverId", "constructorId"]
    ]


def lineup(practice, weekend, order):
    """Who is taking part: the drivers of qualifying if run, else of the latest practice."""
    season, race = weekend
    here = practice[(practice["season"] == season) & (practice["race"] == race)]
    teams = here.sort_values("session").drop_duplicates("drv", keep="last")[["drv", "team"]]
    if order:
        return teams[teams["drv"].isin([row["drv"] for row in order])]
    latest = here.loc[here["session"] == here["session"].max(), "drv"]
    return teams[teams["drv"].isin(latest)]


def quali_rows(drivers, x, order, sprint_order):
    """Rows shaped like results.qualifying() for one weekend; blank where not yet known."""
    d = drivers.merge(pd.DataFrame(order, columns=["drv", "position", "gap"]), how="left")
    sprint = pd.DataFrame(sprint_order, columns=["drv", "gap"]).rename(
        columns={"gap": "sprint_gap"}
    )
    d = d.merge(sprint, how="left", on="drv")
    return pd.DataFrame(
        {
            "season": x.season,
            "round": x.round,
            "race": x.race,
            "drv": d["drv"],
            "driverId": d["driverId"],
            "team": d["constructorId"],
            "gap": d["gap"].astype(float),
            "position": d["position"].astype(float),
            "sprint": pd.notna(x.sprintRaceDate),
            "sprint_gap": d["sprint_gap"].astype(float),
        }
    )


def race_rows(qualified, x, path=results.ARCHIVE):
    """Rows shaped like results.load() for a race not yet run.

    The grid is F1DB's if it is already out, and the qualifying order otherwise.
    """
    grid = results.read_table("f1db-races-starting-grid-positions.csv", path)
    grid = grid[(grid["year"] == x.season) & (grid["round"] == x.round)]
    slots = grid.set_index("driverId")["positionNumber"]
    drivers = qualified["driverId"]
    return pd.DataFrame(
        {
            "year": x.season,
            "round": x.round,
            "driverId": drivers,
            "constructorId": qualified["team"],
            "gridPositionNumber": qualified["position"] if slots.empty else drivers.map(slots),
            "positionNumber": np.nan,
            "positionText": None,
        }
    )


def add(entries, started, practice, fetched, path=results.ARCHIVE):
    """Add the weekend in progress to the F1DB tables.

    `entries` is results.qualifying() and `started` is results.load(). Returns both with the
    new rows, and the (season, round) pairs whose qualifying order came from lap times.
    """
    completed = set(zip(started["year"], started["round"], strict=True))
    ahead = upcoming(calendar(path), completed)
    orders = {(w["season"], w["race"]): w["sessions"] for w in fetched}
    seen = set(zip(practice["season"], practice["race"], strict=True))
    provisional = set()
    for x in ahead.itertuples():
        weekend = (x.season, x.race)
        if weekend not in seen:
            continue
        sessions = orders.get(weekend, {})
        order = sessions.get(QUALIFYING, [])
        official = entries[(entries["season"] == x.season) & (entries["round"] == x.round)]
        if official.empty:
            current = order or sessions.get(SPRINT_QUALIFYING, [])
            drivers = identify(lineup(practice, weekend, current), x.season, path)
            official = quali_rows(drivers, x, order, sessions.get(SPRINT_QUALIFYING, []))
            entries = pd.concat([entries, official], ignore_index=True)
            if order:
                provisional.add((x.season, x.round))
        if official["position"].notna().any():
            started = pd.concat([started, race_rows(official, x, path)], ignore_index=True)
    return entries, started, provisional
