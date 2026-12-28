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
                self.assertIn('href="terms.html"', text)


class Qualifying(unittest.TestCase):
    def test_a_sessions_result_changes_nothing_predicted_for_it(self):
        results, practice = two_seasons()
        before = published(results, practice)[(2025, 3)]
        last = (results["season"] == 2025) & (results["round"] == 3)
        for column in ["gap", "position"]:
            results.loc[last, column] = results.loc[last, column].to_numpy()[::-1]
        after = published(results, practice)[(2025, 3)]

        self.assertEqual(before["predictions"], after["predictions"])
        self.assertNotEqual(before["results"], after["results"])


class Race(unittest.TestCase):
    def test_only_the_winner_and_the_favourites_place_are_written_out(self):
        predictions = pd.DataFrame(
            {
                "year": 2024,
                "round": 1,
                "driverId": ["ann", "bob"],
                "finish": [1.0, np.nan],
                "p_win_rating": [0.3, 0.7],
                "p_podium_rating": [0.8, 0.9],
                "p_points_rating": [0.9, 0.9],
                "why_start": [-1.0, 1.0],
                "why_driver": [0.0, 0.0],
                "why_car": [0.0, 0.0],
                "why_reliability": [0.0, 0.0],
            }
        )
        teams = dict.fromkeys([(2024, 1, "ann"), (2024, 1, "bob")], "red")
        race = web_predictions.race_weekends(predictions, teams)[(2024, 1)]

        shown = race["predictions"][web_predictions.RACE_MODEL]
        self.assertEqual([x["driver"] for x in shown], ["bob", "ann"])
        # Levels only: the starting order behind "start" is not written out.
        self.assertEqual([x["why"] for x in shown], [[2, 0, 0, 0], [-2, 0, 0, 0]])
        result = race["results"][web_predictions.RACE_MODEL]
        self.assertEqual(result, {"winner": "ann", "favourite": None})  # bob did not finish
        self.assertEqual(race["entries"], {"ann": {"team": "red"}, "bob": {"team": "red"}})
        json.dumps(race, allow_nan=False)  # plain numbers only


if __name__ == "__main__":
    unittest.main()
