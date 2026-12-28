"""Run with: python -m unittest discover tests"""

import unittest

import numpy as np
import pandas as pd

from boxbox import clean, laps, tyre


class DownloadChecks(unittest.TestCase):
    def test_refuses_driver_codes_that_could_change_the_path(self):
        for bad in ["../x", "A/B", "VER?x=1", "", 5]:
            with self.assertRaises(ValueError):
                laps.driver_codes({"drivers": [{"driver": bad}]})
        self.assertEqual(laps.driver_codes({"drivers": [{"driver": "VER"}]}), ["VER"])

    def test_refuses_folder_names_that_are_not_races(self):
        self.assertTrue(laps.RACE_NAME.fullmatch("São Paulo Grand Prix"))
        for bad in ["Pre-Season Testing", "../Grand Prix", "a/b Grand Prix"]:
            self.assertIsNone(laps.RACE_NAME.fullmatch(bad))

    def test_tidy_blanks_none_and_drops_unknown_columns(self):
        row = {col: ["None"] for col in laps.COLUMNS}
        row.update(time=[90.5], extra=["x"])
        table = laps.tidy(pd.DataFrame(row))
        self.assertEqual(list(table.columns), laps.COLUMNS)
        self.assertTrue(table["pin"].isna().all())
        self.assertEqual(table["time"][0], 90.5)

    def test_tidy_rejects_missing_columns(self):
        with self.assertRaises(ValueError):
            laps.tidy(pd.DataFrame({"time": [1.0]}))


class Cleaning(unittest.TestCase):
    def test_each_rule_removes_its_lap(self):
        table = pd.DataFrame(
            {
                "time": [90, np.nan, 90, 90, 90, 90],
                "lap": [2, 2, 1, 2, 2, 2],
                "pin": [np.nan, np.nan, np.nan, 5, np.nan, np.nan],
                "pout": [np.nan] * 6,
                "status": ["1", "1", "1", "1", "12", "1"],
                "gap_ahead": [3, 3, 3, 3, 3, 0.4],
            }
        )
        self.assertEqual(clean.clean(table).index.tolist(), [0])


class Model(unittest.TestCase):
    def test_recovers_known_fuel_and_wear(self):
        rows = []
        for driver, pace, pit in [("AAA", 90.0, 15), ("BBB", 90.4, 25), ("CCC", 91.0, 20)]:
            for lap in range(2, 40):
                age = lap if lap <= pit else lap - pit
                compound = "SOFT" if lap <= pit else "HARD"
                wear, offset = (0.10, 0.0) if compound == "SOFT" else (0.04, 0.6)
                rows.append(
                    (
                        2024,
                        "Test Grand Prix",
                        driver,
                        compound,
                        age,
                        lap,
                        pace + offset + wear * age - 0.05 * lap,
                    )
                )
        d = pd.DataFrame(rows, columns=["season", "race", "drv", "compound", "life", "lap", "time"])
        fuel = tyre.fit_fuel(d)
        self.assertAlmostEqual(fuel[2024], -0.05, places=6)
        wear = tyre.fit_wear(d, fuel).set_index("compound")["wear"]
        self.assertAlmostEqual(wear["SOFT"], 0.10, places=6)
        self.assertAlmostEqual(wear["HARD"], 0.04, places=6)

    def test_estimate_ignores_the_season_being_predicted(self):
        wear = pd.DataFrame(
            {
                "season": [2024, 2025],
                "circuit": ["A", "A"],
                "compound": ["SOFT", "SOFT"],
                "laps": [100, 100],
                "net": [0.02, 9.0],
            }
        )
        self.assertAlmostEqual(tyre.estimate(wear, 2025, "A", "SOFT"), 0.02)
        self.assertIsNone(tyre.estimate(wear, 2024, "A", "SOFT"))


if __name__ == "__main__":
    unittest.main()
