"""The predictions the web page shows must not depend on what then happened."""

import json
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
from test_quali import DRIVERS, entries, laps

from boxbox import quali, quali_backtest, web_predictions


def two_seasons():
    """Three qualifying sessions in each of 2018 and 2025, and the practice before them."""
    results, practice = [], []
    for season in (2018, 2025):
        results.append(entries().assign(season=season))
        for round_ in range(1, 4):
            for place, (drv, _) in enumerate(DRIVERS):
                sector = 30 + place / 10 + round_ / 100 * (place % 2)
                row = laps(f"Race {round_}", drv, "Practice 3", sector)
                practice.append({**row, "season": season})
    results = pd.concat(results, ignore_index=True)
    return results.assign(driverId=results["drv"].str.lower()), pd.DataFrame(practice)


def published(results, practice):
    rows = quali.table(results, practice)
    predictions = quali_backtest.walk_forward(rows, practice)
    return web_predictions.quali_weekends(predictions, rows)


class Footer(unittest.TestCase):
    def test_every_page_carries_both_sentences_of_the_disclaimer(self):
        pages = sorted((Path(__file__).parents[1] / "site").glob("*.html"))
        self.assertTrue(pages)
        for page in pages:
            text = " ".join(page.read_text(encoding="utf-8").split())
            with self.subTest(page=page.name):
                self.assertIn("is not associated in any way with the Formula 1 companies.", text)
                self.assertIn("are trade marks of Formula One Licensing B.V.", text)


class Qualifying(unittest.TestCase):
    def test_a_sessions_result_changes_nothing_predicted_for_it(self):
        results, practice = two_seasons()
        before = published(results, practice)[(2025, 3)]
        last = (results["season"] == 2025) & (results["round"] == 3)
        for column in ["gap", "position"]:
            results.loc[last, column] = results.loc[last, column].to_numpy()[::-1]
        after = published(results, practice)[(2025, 3)]

        self.assertEqual(before["predictions"], after["predictions"])
        self.assertNotEqual(before["entries"], after["entries"])


class Race(unittest.TestCase):
    def test_favourite_comes_first_and_an_unclassified_car_has_no_finish(self):
        predictions = pd.DataFrame(
            {
                "year": 2024,
                "round": 1,
                "driverId": ["ann", "bob"],
                "finish": [np.nan, 1.0],
                "p_win_rating": [0.3, 0.7],
                "p_podium_rating": [0.8, 0.9],
                "p_points_rating": [0.9, 0.9],
            }
        )
        keys = [(2024, 1, "ann"), (2024, 1, "bob")]
        teams = dict.fromkeys(keys, "red")
        starts = dict(zip(keys, [None, 1], strict=True))
        race = web_predictions.race_weekends(predictions, teams, starts)[(2024, 1)]

        shown = race["predictions"][web_predictions.RACE_MODEL]
        self.assertEqual([x["driver"] for x in shown], ["bob", "ann"])
        self.assertIsNone(race["entries"]["ann"]["finish"])
        json.dumps(race, allow_nan=False)  # plain numbers only


if __name__ == "__main__":
    unittest.main()
