"""Checks for the race results download and the race odds model."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

from boxbox import race, results


def results_table(finishing_orders):
    """Race results where each driver starts in the order listed in `drivers`."""
    drivers = ["ann", "bob", "cat", "dan"]
    rows = []
    for round_, order in enumerate(finishing_orders, start=1):
        for position, driver in enumerate(order, start=1):
            rows.append(
                {
                    "year": 2024,
                    "round": round_,
                    "driverId": driver,
                    "constructorId": f"team-{driver}",
                    "gridPositionNumber": drivers.index(driver) + 1,
                    "positionNumber": position,
                    "positionText": str(position),
                }
            )
    return pd.DataFrame(rows)


class ResultsDownload(unittest.TestCase):
    def test_refuses_a_file_with_the_wrong_checksum(self):
        with self.assertRaisesRegex(ValueError, "checksum"):
            results.verify(b"not the pinned release")

    def test_does_not_save_a_refused_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "results.zip"
            with mock.patch.object(results, "fetch", return_value=b"tampered"):
                with self.assertRaises(ValueError):
                    results.download(path)
            self.assertFalse(path.exists())


class RaceModel(unittest.TestCase):
    def test_features_never_use_the_race_being_predicted(self):
        history = [["ann", "bob", "cat", "dan"], ["bob", "ann", "dan", "cat"]]
        usual = race.features(results_table([*history, ["ann", "bob", "cat", "dan"]]))
        upset = race.features(results_table([*history, ["dan", "cat", "bob", "ann"]]))
        known = ["grid", "driver", "car", "car_dnf"]

        def before_race_3(table):
            return table[table["round"] == 3].set_index("driverId")[known].sort_index()

        pd.testing.assert_frame_equal(before_race_3(usual), before_race_3(upset))

    def test_probabilities_add_up_to_the_places_available(self):
        odds = race.shift_to_sum(np.array([3.0, 1.0, 0.0, -1.0, -2.0]), 3)
        self.assertAlmostEqual(odds.sum(), 3, places=6)
        self.assertTrue(((odds > 0) & (odds < 1)).all())


if __name__ == "__main__":
    unittest.main()
