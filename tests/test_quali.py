import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from boxbox import quali, results

DRIVERS = [("AAA", "red"), ("BBB", "red"), ("CCC", "blue"), ("DDD", "blue")]


def entries(rounds=3, sprint=False, sprint_gap=np.nan):
    rows = []
    for round_ in range(1, rounds + 1):
        for position, (drv, team) in enumerate(DRIVERS, start=1):
            rows.append(
                (2024, round_, f"Race {round_}", drv, team, position / 1000, position, sprint)
            )
    columns = ["season", "round", "race", "drv", "team", "gap", "position", "sprint"]
    return pd.DataFrame(rows, columns=columns).assign(sprint_gap=sprint_gap)


def laps(race, drv, session, sector, **changes):
    row = {
        "season": 2024, "race": race, "session": session, "drv": drv, "time": 3 * sector,
        "s1": sector, "s2": sector, "s3": sector, "pin": np.nan, "pout": np.nan,
        "del": False, "compound": "SOFT",
    }  # fmt: skip
    return {**row, **changes}


def practice(rounds=3, session="Practice 3"):
    """Drivers get slower in the order they are listed."""
    return pd.DataFrame(
        [
            laps(f"Race {round_}", drv, session, 30 + place / 10)
            for round_ in range(1, rounds + 1)
            for place, (drv, _) in enumerate(DRIVERS)
        ]
    )


class RaceNames(unittest.TestCase):
    def test_mexico_keeps_its_old_name_before_2020(self):
        files = {
            "f1db-races.csv": "year,round,grandPrixId\n2019,1,mexico\n2021,1,mexico\n",
            "f1db-grands-prix.csv": "id,fullName\nmexico,Mexican Grand Prix\n",
        }
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "f1db.zip"
            with zipfile.ZipFile(path, "w") as archive:
                for name, content in files.items():
                    archive.writestr(name, content)
            names = results.race_names(path)["race"].tolist()
        self.assertEqual(names, ["Mexican Grand Prix", "Mexico City Grand Prix"])


class QuickLaps(unittest.TestCase):
    def test_pit_deleted_wet_and_slow_laps_are_left_out(self):
        rows = [
            laps("Race 1", "AAA", "Practice 1", 30),
            laps("Race 1", "AAA", "Practice 1", 29, pin=100.0),
            laps("Race 1", "AAA", "Practice 1", 29, pout=100.0),
            laps("Race 1", "AAA", "Practice 1", 29, **{"del": True}),
            laps("Race 1", "AAA", "Practice 1", 29, compound="WET"),
            laps("Race 1", "AAA", "Practice 1", 40),
        ]
        self.assertEqual(quali.quick_laps(pd.DataFrame(rows))["time"].tolist(), [90])


class Table(unittest.TestCase):
    def test_no_input_sees_the_result_being_predicted(self):
        before = quali.table(entries(), practice())
        changed = entries()
        last = changed["round"] == 3
        changed.loc[last, "gap"] = changed.loc[last, "gap"].to_numpy()[::-1]
        after = quali.table(changed, practice())
        pd.testing.assert_frame_equal(
            before.loc[before["round"] == 3, quali.INPUTS],
            after.loc[after["round"] == 3, quali.INPUTS],
        )

    def test_sprint_weekends_use_only_the_first_practice(self):
        late = practice(session="Practice 2").assign(s1=1.0)
        both = pd.concat([practice(session="Practice 1"), late])
        rows = quali.table(entries(sprint=True), both)
        alone = quali.table(entries(sprint=True), practice(session="Practice 1"))
        np.testing.assert_allclose(rows["practice"], alone["practice"])

    def test_sprint_qualifying_is_averaged_with_practice(self):
        plain = quali.table(entries(1), practice(1))
        both = quali.table(entries(1, sprint=True, sprint_gap=0.0), practice(1, "Practice 1"))
        np.testing.assert_allclose(both["practice"], plain["practice"] / 2)

    def test_a_driver_without_practice_is_judged_on_form(self):
        missing = practice()
        missing = missing[~((missing["race"] == "Race 3") & (missing["drv"] == "AAA"))]
        rows = quali.table(entries(), missing)
        driver = rows[(rows["round"] == 3) & (rows["drv"] == "AAA")].iloc[0]
        self.assertFalse(driver["has_practice"])
        self.assertEqual(driver["practice"], driver["form"])


class Odds(unittest.TestCase):
    def test_chances_add_up_and_follow_the_order(self):
        expected = pd.Series(np.linspace(0, 0.02, 20))
        odds = quali.chances(expected, np.random.default_rng(1).normal(0, 0.004, 500))
        for name, places in quali.PLACES.items():
            self.assertAlmostEqual(odds[name].sum(), places)
        self.assertEqual(odds["pole"].idxmax(), 0)
        self.assertTrue((odds["pole"] <= odds["top3"]).all())
        self.assertTrue((odds["top3"] <= odds["q3"]).all())


if __name__ == "__main__":
    unittest.main()
