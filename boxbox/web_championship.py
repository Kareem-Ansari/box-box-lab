"""Export the championship odds that the web page replays.

    python -m boxbox web-export     # -> site/data/championship.json

Every round's odds are simulated from what was known after that round (championship.py).

Of the real standings only two names are written out per championship: who led on points
at the time, and who won the season. No points, positions or results, to publish as little
of the championship's data as the page needs.
"""

from boxbox import championship, results
from boxbox.web_predictions import names

SHOWN = 0.001  # anyone with less than this chance of a top three place is left out


def odds(positions, standing):
    """[1st, 2nd, 3rd] chances of everyone with a realistic one, likeliest champion first."""
    table = championship.chances(positions, standing.ids)
    table["top3"] = table.sum(axis=1)
    table = table[table["top3"] >= SHOWN].assign(id=lambda t: t.index)
    table = table.sort_values(["p1", "top3", "id"], ascending=[False, False, True])
    return [
        {"id": x.id, "chances": [round(float(p), 4) for p in (x.p1, x.p2, x.p3)]}
        for x in table.itertuples()
    ]


def season_record(rows, season):
    """How often the favourite and the points leader went on to win one season."""
    found = {}
    for kind, part in rows[rows["season"] == season].groupby("championship"):
        found[kind] = {
            "rounds": len(part),
            "model": int(part["right"].sum()),
            "leader": int(part["right_now"].sum()),
        }
    return found


def build(history=None, seasons=None, simulations=championship.SIMULATIONS):
    """The whole export as plain lists and numbers."""
    history = history or championship.History()
    replayed = list(championship.replay(history, seasons, simulations))
    scored = championship.scored_rounds(history, replayed)
    race_names = results.race_names(history.path).set_index(["year", "round"])["race"].to_dict()
    shown = {}  # season -> its export entry
    teams_of = {}  # season -> {driver: team}, the latest team each drove for
    for season, round_, field, positions in replayed:
        entry = shown.setdefault(
            season, {"season": season, "complete": history.complete(season), "rounds": []}
        )
        cars = zip(field.entry_driver, field.entry_team, strict=True)
        teams_of.setdefault(season, {}).update(
            {field.drivers.ids[d]: field.teams.ids[t] for d, t in cars}
        )
        row = {
            "round": int(round_),
            "name": race_names[(season, round_)],
            "racesLeft": len(field.races_left),
            "sprintsLeft": sum(field.races_left),
        }
        for kind in championship.KINDS:
            standing = getattr(field, kind)
            row[kind] = odds(positions[kind], standing)
            row[f"{kind}Leader"] = min(standing.order, key=standing.order.get)
        entry["rounds"].append(row)

    for season, entry in shown.items():
        entry["champions"] = None
        if entry["complete"]:
            final = championship.final_order(history, season)
            entry["champions"] = {k: min(v, key=v.get) for k, v in final.items()}
            entry["record"] = season_record(scored, season)
        entry["teamOf"] = teams_of[season]
        entry["unseen"] = season >= championship.HELD_BACK

    used = {"drivers": set(), "teams": set()}
    for entry in shown.values():
        for row in entry["rounds"]:
            for kind in championship.KINDS:
                used[kind] |= {x["id"] for x in row[kind]} | {row[f"{kind}Leader"]}
        used["teams"] |= set(entry["teamOf"].values())
        for kind, winner in (entry["champions"] or {}).items():
            used[kind].add(winner)
    return {
        "drivers": names("f1db-drivers.csv", used["drivers"], history.path),
        "teams": names("f1db-constructors.csv", used["teams"], history.path),
        "seasons": [shown[season] for season in sorted(shown)],
    }
