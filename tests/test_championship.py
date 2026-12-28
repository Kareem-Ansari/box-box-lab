"""The season simulator: rules, ties, and nothing learned from the future."""

import unittest

import numpy as np
import pandas as pd

from boxbox import championship, web_championship


def standing(ids, points, wins=None):
    places = np.zeros((len(ids), championship.COUNTBACK))
    places[:, 0] = wins if wins is not None else 0
    order = {name: i + 1 for i, name in enumerate(ids)}
    return championship.Standing(ids, np.array(points, float), places, order)


def field(points, races_left, strength=(5.0, 0.0, 0.0, -5.0), season=2025):
    """Two teams of two cars that never break down."""
    drivers = ["ann", "bob", "cat", "dan"]
    return championship.Field(
        season=season,
        drivers=standing(drivers, points),
        teams=standing(["red", "blue"], [points[0] + points[1], points[2] + points[3]]),
        entry_driver=np.arange(4),
        entry_team=np.array([0, 0, 1, 1]),
        strength=np.array(strength),
        retirement=np.zeros(4),
        races_left=races_left,
    )


class Positions(unittest.TestCase):
    def test_points_come_first_then_wins_then_second_places(self):
        points = np.array([[50.0, 60.0, 50.0, 50.0]])
        places = np.zeros((1, 4, championship.COUNTBACK))
        places[0, 0] = [1, 0, 0, 0]
        places[0, 2] = [2, 0, 0, 0]
        places[0, 3] = [1, 1, 0, 0]
        found = championship.final_positions(points, places, np.random.default_rng(0))
        self.assertEqual(found.tolist(), [[4, 1, 2, 3]])

    def test_half_a_point_is_enough(self):
        points = np.array([[10.0, 10.5]])
        places = np.zeros((1, 2, championship.COUNTBACK))
        found = championship.final_positions(points, places, np.random.default_rng(0))
        self.assertEqual(found.tolist(), [[2, 1]])


class Simulate(unittest.TestCase):
    def test_with_no_races_left_the_standings_are_final(self):
        positions = championship.simulate(field([10, 40, 30, 25], []), simulations=100)
        self.assertTrue((positions["drivers"] == [4, 1, 2, 3]).all())
        self.assertTrue((positions["teams"] == [2, 1]).all())
        self.assertEqual(positions["teams"].shape, (100, 2))

    def test_a_lead_too_big_to_catch_always_wins(self):
        positions = championship.simulate(field([0, 0, 0, 100], [True]), simulations=500)
        self.assertTrue((positions["drivers"][:, 3] == 1).all())  # 25 + 8 cannot close 100

    def test_the_stronger_driver_wins_more_and_the_same_seed_repeats(self):
        start = field([0, 0, 0, 0], [False] * 5)
        first = championship.simulate(start, simulations=500)
        again = championship.simulate(start, simulations=500)
        self.assertGreater((first["drivers"][:, 0] == 1).mean(), 0.9)
        np.testing.assert_array_equal(first["drivers"], again["drivers"])

    def test_a_car_that_always_breaks_down_scores_nothing(self):
        start = field([0, 0, 0, 0], [False] * 3)
        start.retirement = np.array([1.0, 0.0, 0.0, 0.0])
        positions = championship.simulate(start, simulations=200)
        self.assertTrue((positions["drivers"][:, 0] == 4).all())

    def test_sprint_points_follow_the_season(self):
        self.assertEqual(championship.sprint_points(2021).tolist(), [3, 2, 1])
        self.assertEqual(championship.sprint_points(2026).tolist(), [8, 7, 6, 5, 4, 3, 2, 1])


class Ranking(unittest.TestCase):
    def test_the_input_that_decides_races_gets_the_weight(self):
        rows = [
            {"race": r, "year": 2018, "finish": i + 1.0, "driver": 0.0, "car": 1.0 - i / 2}
            for r in range(30)
            for i in range(5)
        ]
        driver, car = championship.fit_ranking(pd.DataFrame(rows), upto=30)
        self.assertAlmostEqual(driver, 0.0, places=3)
        self.assertGreater(car, 1.0)


class Export(unittest.TestCase):
    def test_chances_are_written_without_any_points(self):
        positions = np.array([[1, 2, 3, 4], [2, 1, 3, 4]])
        shown = web_championship.odds(positions, standing(["b", "a", "c", "d"], [9, 8, 7, 6]))
        self.assertEqual([x["id"] for x in shown], ["a", "b", "c"])  # d cannot make the top 3
        self.assertEqual(set(shown[0]), {"id", "chances"})
        self.assertEqual(shown[0]["chances"], [0.5, 0.5, 0.0])


if __name__ == "__main__":
    unittest.main()
