"""The weekend in progress: its qualifying order, and where it appears."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

from boxbox import laps, live, race, sources

STATUS = {
    "Time": [10, 100, 130, 200, 300, 400, 500, 600],
    "Status": ["Started", "Aborted", "Started", "Finished", "Started", "Finished"]
    + ["Started", "Finished"],
}


def lap(drv, ends, time, deleted=False):
    return {"drv": drv, "sesT": ends, "time": time, "del": deleted}


class Classify(unittest.TestCase):
    def test_later_parts_rank_first_and_deleted_laps_do_not_count(self):
        table = pd.DataFrame(
            [
                lap("ANN", 50, 80.0),
                lap("BOB", 60, 81.0),
                lap("CAT", 150, 79.0),  # after a red flag: still the first part
                lap("ANN", 350, 82.0),
                lap("BOB", 360, 83.0),
                lap("ANN", 550, 85.0),
                lap("BOB", 540, 84.0, deleted=True),
                lap("BOB", 560, 86.0),
            ]
        ).astype({"del": "boolean"})
        order = live.classify(table, STATUS)

        self.assertEqual(list(order["drv"]), ["ANN", "BOB", "CAT"])
        self.assertEqual(list(order["position"]), [1, 2, 3])
        self.assertAlmostEqual(order.set_index("drv").loc["CAT", "gap"], 0.0)

    def test_a_session_without_three_parts_is_refused(self):
        with self.assertRaises(ValueError):
            live.classify(pd.DataFrame([lap("ANN", 5, 80.0)]), {"Time": [1], "Status": ["Started"]})


class Upcoming(unittest.TestCase):
    def test_only_races_after_the_last_result_are_waiting(self):
        races = pd.DataFrame({"season": [2026, 2026, 2027], "round": [1, 2, 1]})
        ahead = live.upcoming(races, {(2026, 1)})
        self.assertEqual(
            list(zip(ahead["season"], ahead["round"], strict=True)), [(2026, 2), (2027, 1)]
        )


def finishes(round_, order):
    return [
        {
            "year": 2024,
            "round": round_,
            "driverId": name,
            "constructorId": name,
            "gridPositionNumber": float(slot),
            "positionNumber": np.nan if order is None else float(order.index(name) + 1),
            "positionText": None if order is None else str(order.index(name) + 1),
        }
        for slot, name in enumerate(["ann", "bob"], start=1)
    ]


class PendingRace(unittest.TestCase):
    def test_a_race_not_yet_run_teaches_the_ratings_and_the_model_nothing(self):
        done = finishes(1, ["ann", "bob"]) + finishes(2, ["bob", "ann"])
        table = race.features(pd.DataFrame(done + finishes(3, None) + finishes(4, None)))

        third, fourth = (table[table["round"] == r].reset_index(drop=True) for r in (3, 4))
        pd.testing.assert_series_equal(third["driver"], fourth["driver"])
        pd.testing.assert_series_equal(third["car_dnf"], fourth["car_dnf"])
        pending = table["race"].max()
        # The grid-only model: two drivers give the other inputs too little to vary.
        odds, _ = race.fit_predict(table, pending, "grid")
        without, _ = race.fit_predict(table[table["round"] != 3], pending, "grid")
        self.assertTrue(np.isfinite(odds["win"]).all())
        np.testing.assert_allclose(odds["win"], without["win"])


class LiveSeason(unittest.TestCase):
    def test_a_session_not_held_yet_is_not_a_problem(self):
        season = laps.LAST_COMPLETE_SEASON + 1
        held = pd.DataFrame({"season": [season], "race": ["Test Grand Prix"], "lap": [1.0]})

        def load(session, year, commit, race, name):
            return (held if race == "Run Grand Prix" else None), []

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "races"
            with (
                mock.patch.object(laps, "SEASONS", [season]),
                mock.patch.object(laps, "season_exists", return_value=True),
                mock.patch.object(
                    laps, "season_index", return_value=("c", ["Run Grand Prix", "Next Grand Prix"])
                ),
                mock.patch.object(laps, "load_session", load),
                mock.patch("builtins.print") as printed,
            ):
                laps.download_sessions(["Race"], folder, Path(tmp) / "all", Path(tmp) / "src")
        lines = [str(call.args[0]) for call in printed.call_args_list]
        self.assertIn("Problems: 0", lines)


class Sources(unittest.TestCase):
    def test_a_change_in_the_sources_is_reported_to_the_workflow(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "output"
            with (
                mock.patch.dict("os.environ", {"GITHUB_OUTPUT": str(output)}),
                mock.patch.object(sources, "fingerprint", return_value="new"),
                mock.patch.object(sources, "published_fingerprint", side_effect=["new", "old"]),
                mock.patch("builtins.print"),
            ):
                sources.check("https://example.invalid/status.json")
                sources.check("https://example.invalid/status.json")
            written = output.read_text(encoding="utf-8").splitlines()
        self.assertEqual(written[1::2], ["changed=false", "changed=true"])


if __name__ == "__main__":
    unittest.main()
