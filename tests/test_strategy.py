"""Race simulator and strategy advice checks."""

import unittest

import numpy as np
import pandas as pd

from boxbox import overtaking, pace, racesim, recommend, strategy
from boxbox.__main__ import build_parser

NO_SAFETY_CAR = np.array([[1.0, 0, 0], [1, 0, 0], [1, 0, 0]])
NEVER_PASS = overtaking.Passing(-50.0, 0.0)
ALWAYS_PASS = overtaking.Passing(50.0, 0.0)


def make_setup(laps=30):
    return strategy.Setup(
        laps=laps,
        loss=(20.0, 10.0, 14.0),
        moves=NO_SAFETY_CAR,
        wear=np.array([0.12, 0.08, 0.05]),
        offset=np.array([-0.5, 0.0, 0.4]),
        limit=np.array([14, 20, 28]),
        wear_spread=np.zeros(3),
        alike=0.5,
    )


def quiet_luck(races, cars, laps):
    return racesim.Luck(
        states=np.zeros((races, laps), dtype=np.int8),
        noise=np.zeros((races, cars, laps), dtype=np.float32),
        pace=np.zeros((races, cars)),
        start=np.zeros((races, cars)),
        out=np.full((races, cars), racesim.NEVER),
        passing=np.full((races, cars, laps), 0.5, dtype=np.float32),
    )


def finish(passing, pace_values, grid=(1.0, 2.0), luck=None, stops=None):
    setup = make_setup()
    cars = len(grid)
    luck = luck or quiet_luck(1, cars, setup.laps)
    luck.pace = np.array([pace_values], dtype=float)
    stop = np.full((1, cars, recommend.MAX_STINTS), racesim.NEVER)
    if stops:
        stop[0, :, 0] = stops
    plans = racesim.Plans(np.ones_like(stop, dtype=np.int8), stop)
    wear, offset = setup.wear[None], setup.offset[None]
    return racesim.run(setup, wear, offset, passing, np.array(grid), plans, luck)[0].tolist()


class Simulator(unittest.TestCase):
    def test_faster_car_behind_needs_to_pass(self):
        self.assertEqual(finish(NEVER_PASS, [0.0, -0.2]), [1, 2])  # too little to jump it on lap 1
        self.assertEqual(finish(ALWAYS_PASS, [0.0, -0.2]), [2, 1])

    def test_retired_cars_finish_last(self):
        luck = quiet_luck(1, 2, 30)
        luck.out = np.array([[5, racesim.NEVER]])
        self.assertEqual(finish(NEVER_PASS, [-1.0, 0.0], luck=luck), [2, 1])

    def test_an_extra_stop_costs_places(self):
        self.assertEqual(finish(NEVER_PASS, [0.0, 0.0], stops=[10, racesim.NEVER]), [2, 1])


class Advice(unittest.TestCase):
    def test_aim_depends_on_starting_position(self):
        aims = [recommend.aim_for(slot) for slot in (1, 2, 5, 6, 20, np.nan)]
        self.assertEqual(aims, ["win", "podium", "podium", "finish", "finish", "finish"])

    def test_aims_rank_plans_differently(self):
        gamble = recommend.Outcome(None, win=0.3, podium=0.35, points=0.4, finish=9.0)
        steady = recommend.Outcome(None, win=0.2, podium=0.6, points=0.9, finish=4.0)
        self.assertGreater(gamble.score("win"), steady.score("win"))
        self.assertGreater(steady.score("podium"), gamble.score("podium"))
        self.assertGreater(steady.score("finish"), gamble.score("finish"))

    def test_lists_only_real_and_close_alternatives(self):
        def made(compounds, stops, finish):
            plan = recommend.Plan(compounds, stops)
            return recommend.Outcome(plan, win=0.0, podium=0.0, points=0.0, finish=finish)

        best = made((1, 2), (25,), 5.0)
        same_again = made((1, 2), (27,), 5.01)
        close = made((2, 1), (28,), 5.1)
        two_stop = made((1, 2, 2), (15, 36), 6.0)
        found, other = recommend.alternatives([best, same_again, close, two_stop], "finish")
        self.assertEqual(found, [close])
        self.assertIs(other, two_stop)

    def test_shortlist_keeps_each_number_of_stops(self):
        one = [recommend.outcome(recommend.Plan((1, 2), (n,)), np.array([1])) for n in range(8)]
        two = recommend.outcome(recommend.Plan((1, 2, 2), (15, 36)), np.array([5]))
        self.assertIn(two, recommend.shortlist([*one, two]))

    def test_every_candidate_is_legal(self):
        setup = make_setup()
        for plan, _ in recommend.candidates(setup):
            lengths = np.diff((0, *plan.stops, setup.laps))
            self.assertGreaterEqual(len(set(plan.compounds)), 2)
            self.assertTrue((lengths >= recommend.MIN_STINT).all())
            self.assertTrue((lengths <= setup.limit[list(plan.compounds)]).all())

    def test_window_contains_the_chosen_lap(self):
        setup = make_setup()
        plan = recommend.candidates(setup)[0][0]
        for lap, (low, high) in zip(plan.stops, recommend.windows(setup, plan), strict=True):
            self.assertTrue(low <= lap <= high)

    def test_recommends_a_plan_for_every_car(self):
        race = recommend.Race(
            setup=make_setup(),
            drivers=["AAA", "BBB", "CCC"],
            grid=np.array([1.0, 2.0, np.nan]),
            pace=np.zeros(3),
            spread=0.1,
            passing=overtaking.Passing(-2.0, 1.0),
            retire_rate=0.1,
        )
        answers = recommend.recommend(race, screen_races=20, final_races=30)
        self.assertEqual(sorted(answers), [0, 1, 2])
        for outcomes in answers.values():
            self.assertTrue(0 <= outcomes[0].win <= outcomes[0].podium <= 1)


class Pace(unittest.TestCase):
    def rows(self):
        weekends = pd.DataFrame(
            {
                "season": 2020,
                "round": [1, 1, 2, 2],
                "race": ["First", "First", "Second", "Second"],
                "drv": ["AAA", "BBB", "AAA", "BBB"],
                "team": ["x", "y", "x", "y"],
                "grid": [1, 2, 1, 2],
                "quali_gap": [0.0, 0.01, 0.0, 0.01],
                "finish": [1, 2, 1, 2],
            }
        )
        measured = pd.DataFrame(
            {"season": 2020, "race": "Second", "drv": ["AAA", "BBB"], "pace": [-0.01, 0.01]}
        )
        none = pd.DataFrame(columns=["season", "race", "drv", "practice", "laps"])
        return pace.table(weekends, measured, none)

    def test_form_never_uses_the_race_being_predicted(self):
        rows = self.rows()
        later = rows[rows["race"] == "Second"]
        self.assertTrue((later["form"] == later["quali"]).all())

    def test_a_newcomer_never_sees_a_teammates_result_today(self):
        weekends = pd.DataFrame(
            {
                "season": 2020,
                "round": 1,
                "race": "First",
                "drv": ["AAA", "BBB"],
                "team": "x",
                "grid": [1, 2],
                "quali_gap": [0.0, 0.01],
                "finish": [1, 2],
            }
        )
        measured = pd.DataFrame(
            {"season": 2020, "race": "First", "drv": ["AAA", "BBB"], "pace": [-0.01, 0.01]}
        )
        none = pd.DataFrame(columns=["season", "race", "drv", "practice", "laps"])
        rows = pace.table(weekends, measured, none)
        self.assertTrue((rows["form"] == rows["quali"]).all())


class CommandLine(unittest.TestCase):
    def test_commands_parse(self):
        args = build_parser().parse_args(["recommend", "--race", "X", "--driver", "ver"])
        self.assertEqual(args.driver, "VER")
        self.assertTrue(build_parser().parse_args(["recommend-backtest", "--advice"]).advice)


if __name__ == "__main__":
    unittest.main()
