"""The scorecard's numbers: right, and too coarse to give results away."""

import json
import unittest

import numpy as np
import pandas as pd

from boxbox import web_scorecard


def races(model_errors, baseline_errors):
    """One entry per race, with the given errors."""
    frame = pd.DataFrame({"season": 2025, "round": range(1, len(model_errors) + 1)})
    return web_scorecard.by_race(frame, np.array(model_errors), np.array(baseline_errors))


class Grade(unittest.TestCase):
    def test_lead_is_the_share_of_the_simple_guesss_error_saved(self):
        graded = web_scorecard.grade(races([0.9] * 8, [1.0] * 8))
        self.assertEqual((graded["lead"], graded["low"], graded["high"]), (10.0, 10.0, 10.0))
        self.assertEqual((graded["model"], graded["baseline"]), (0.9, 1.0))

    def test_running_lead_is_whole_numbers_and_skips_the_first_races(self):
        errors = [0.5, 1.5, 0.7, 1.1, 0.9, 0.8131, 0.9417, 0.2]
        graded = web_scorecard.grade(races(errors, [1.0] * 8))
        self.assertEqual(len(graded["running"]), 8 - web_scorecard.FIRST_POINT + 1)
        self.assertTrue(all(type(x) is int for x in graded["running"]))
        json.dumps(graded, allow_nan=False)

    def test_each_season_is_also_graded_alone(self):
        table = races([0.9] * 8, [1.0] * 8)
        self.assertEqual(sorted(web_scorecard.periods(table)), ["2025", web_scorecard.ALL])


class Bands(unittest.TestCase):
    def test_counts_how_often_each_size_of_chance_happened(self):
        bands = web_scorecard.bands([0.02, 0.02, 0.6, 0.6], [0, 0, 1, 0])
        self.assertEqual(bands, [[0.02, 0.0, 2], [0.6, 0.5, 2]])


if __name__ == "__main__":
    unittest.main()
