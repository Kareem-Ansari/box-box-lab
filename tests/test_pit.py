"""Pit window checks: the search, the circuit tables and the likely-stop model."""

import itertools
import unittest

import numpy as np
import pandas as pd

from boxbox import circuits, pit_backtest, stops, strategy
from boxbox.__main__ import build_parser

SOFT, MEDIUM, HARD = circuits.COMPOUNDS
NO_SAFETY_CAR = np.array([[1.0, 0, 0], [1, 0, 0], [1, 0, 0]])


def make_setup(laps=20, moves=NO_SAFETY_CAR):
    return strategy.Setup(
        laps=laps,
        loss=(3.0, 1.0, 2.0),
        moves=moves,
        wear=np.array([0.3, 0.15, 0.08]),
        offset=np.array([-0.5, 0.0, 0.4]),
        limit=np.array([8, 12, 20]),
        wear_spread=np.array([0.02, 0.02, 0.02]),
        alike=0.5,
    )


def cost_by_hand(setup, plan):
    """Total cost of [(compound index, laps), ...], ignoring the pit loss."""
    return sum(setup.offset[c] * n + setup.wear[c] * n * (n + 1) / 2 for c, n in plan) + setup.loss[
        0
    ] * (len(plan) - 1)


def best_by_hand(setup, start, first_stop=None):
    """Try every legal plan with up to two stops."""
    best = np.inf
    for count in (1, 2):
        for others in itertools.product(range(3), repeat=count):
            compounds = (start, *others)
            if len(set(compounds)) < 2:
                continue
            for cuts in itertools.combinations(range(1, setup.laps), count):
                lengths = np.diff((0, *cuts, setup.laps))
                if (lengths > setup.limit[list(compounds)]).any():
                    continue
                if first_stop is None or cuts[0] == first_stop:
                    plan = list(zip(compounds, lengths, strict=True))
                    best = min(best, cost_by_hand(setup, plan))
    return best


class Search(unittest.TestCase):
    def test_matches_trying_every_plan(self):
        setup = make_setup()
        for start, compound in enumerate(circuits.COMPOUNDS):
            result = strategy.solve(
                setup, strategy.State(compound), setup.wear[None], setup.offset[None]
            )
            first_lap = setup.offset[start] + setup.wear[start]  # already under way
            for lap, cost in enumerate(result["stop_on"][0], start=1):
                expected = best_by_hand(setup, start, first_stop=lap)
                if np.isinf(expected):
                    self.assertGreaterEqual(cost, strategy.IMPOSSIBLE / 2)
                else:
                    self.assertAlmostEqual(cost + first_lap, expected, places=3)

    def test_must_use_a_second_compound(self):
        setup = make_setup()
        state = strategy.State(HARD, lap=18, age=18)
        found = strategy.pit_window(setup, state, draws=5)
        self.assertIsNotNone(found.best)
        self.assertEqual(found.no_stop_share, 0)

    def test_safety_car_makes_stopping_now_worthwhile(self):
        setup = make_setup()
        state = strategy.State(MEDIUM, lap=5, age=5)
        green = strategy.solve(setup, state, setup.wear[None], setup.offset[None])
        state.track = "sc"
        behind = strategy.solve(setup, state, setup.wear[None], setup.offset[None])
        self.assertAlmostEqual(green["pit"][0] - behind["pit"][0], 2.0, places=3)

    def test_possible_safety_cars_never_make_a_race_slower(self):
        moves = np.array([[0.9, 0.05, 0.05], [0.3, 0.7, 0], [0.5, 0, 0.5]])
        state = strategy.State(MEDIUM)
        costs = [
            strategy.pit_window(make_setup(moves=m), state, draws=3).cost
            for m in (NO_SAFETY_CAR, moves)
        ]
        self.assertLessEqual(costs[1], costs[0])

    def test_softer_tyres_never_wear_less(self):
        ordered = strategy.order_wear(np.array([0.02, 0.05, -0.01]))
        np.testing.assert_allclose(ordered, [0.05, 0.05, 0.0])

    def test_refuses_meaningless_inputs(self):
        setup = make_setup()
        for state in [
            strategy.State("WET"),
            strategy.State(SOFT, lap=20),
            strategy.State(SOFT, age=0),
            strategy.State(SOFT, stops=-1),
            strategy.State(SOFT, track="red"),
        ]:
            with self.assertRaises(ValueError):
                strategy.pit_window(setup, state, draws=2)

    def test_spans(self):
        self.assertEqual(strategy.spans([3, 4, 5, 9]), "3-5, 9")


def race_laps(season=2024, stop_lap=10, loss=20.0):
    """Three drivers lapping at 90 s; AAA stops once and loses `loss` seconds in total."""
    rows = []
    for number, drv in enumerate(["AAA", "BBB", "CCC"]):
        for lap in range(1, 21):
            pitted = drv == "AAA"
            extra = loss / 2 if pitted and lap in (stop_lap, stop_lap + 1) else 0.0
            after = pitted and lap > stop_lap
            rows.append(
                {
                    "season": season,
                    "race": "Test Grand Prix",
                    "circuit": "Test Grand Prix",
                    "drv": drv,
                    "team": "Team",
                    "lap": lap,
                    "time": 90.0 + extra,
                    "sesT": lap * 90.0 + number + extra,
                    "pin": 1.0 if pitted and lap == stop_lap else np.nan,
                    "pout": 1.0 if pitted and lap == stop_lap + 1 else np.nan,
                    "stint": 2 if after else 1,
                    "life": lap - stop_lap if after else lap,
                    "compound": HARD if after else MEDIUM,
                    "state": circuits.GREEN,
                    "red": False,
                    "wet_race": False,
                    "pos": number + 1,
                }
            )
    return pd.DataFrame(rows)


class Circuits(unittest.TestCase):
    def test_measures_the_time_a_stop_costs(self):
        found = circuits.pit_stops(race_laps(loss=21.0))
        self.assertEqual(found[["drv", "lap"]].to_numpy().tolist(), [["AAA", 10]])
        self.assertAlmostEqual(found["loss"].iat[0], 21.0)

    def test_pit_loss_ignores_the_season_being_forecast(self):
        past = circuits.pit_stops(race_laps(2024, loss=20.0))
        now = circuits.pit_stops(race_laps(2025, loss=30.0))
        both = pd.concat([past, now])
        self.assertAlmostEqual(circuits.pit_loss(both, 2025, "Test Grand Prix")[0], 20.0, places=6)

    def test_track_state_chances_add_up_to_one(self):
        laps = race_laps()
        laps.loc[laps["lap"].isin([5, 6]), "state"] = circuits.SC
        periods = circuits.neutralisations(laps)
        self.assertEqual(periods[["sc_starts", "sc_laps"]].to_numpy().tolist(), [[1, 2]])
        moves = circuits.safety_car(periods, 2025, "Test Grand Prix")
        np.testing.assert_allclose(moves.sum(axis=1), 1)

    def test_lap_one_is_left_out_of_the_safety_car_rate(self):
        laps = race_laps()
        laps.loc[laps["lap"].isin([1, 2]), "state"] = circuits.SC
        periods = circuits.neutralisations(laps)
        self.assertEqual(
            periods[["sc_starts", "sc_later", "quiet_later"]].iloc[0].tolist(), [1, 0, 18]
        )
        self.assertTrue(periods["sc_lap1"].iat[0])
        moves = circuits.safety_car(periods, 2025, "Test Grand Prix")
        self.assertEqual(moves[circuits.GREEN, circuits.SC], 0)
        self.assertAlmostEqual(moves[circuits.SC, circuits.SC], 0.5)

    def test_safety_car_summary_counts_races(self):
        laps = race_laps()
        laps.loc[laps["lap"].isin([5, 6]), "state"] = circuits.SC
        found = circuits.safety_car_summary(circuits.neutralisations(laps))
        self.assertEqual(found[["races", "sc", "vsc", "lap1"]].to_numpy().tolist(), [[1, 1, 0, 0]])


class LikelyStop(unittest.TestCase):
    def test_labels_stops_and_gaps(self):
        rows = stops.lap_rows(race_laps())
        self.assertEqual(rows[rows["pits"]][["drv", "lap"]].to_numpy().tolist(), [["AAA", 10]])
        self.assertEqual(rows["lap"].min(), 2)
        second = rows[(rows["drv"] == "BBB") & (rows["lap"] == 5)].iloc[0]
        self.assertAlmostEqual(second["gap_ahead"], 1.0)
        self.assertAlmostEqual(second["gap_behind"], 1.0)

    def test_retiring_into_the_pits_is_not_a_stop(self):
        laps = race_laps()
        laps = laps[~((laps["drv"] == "AAA") & (laps["lap"] > 10))]
        self.assertFalse(stops.lap_rows(laps)["pits"].any())

    def test_within_three_laps(self):
        rows = stops.lap_rows(race_laps())
        truth = pit_backtest.within(rows)
        car = rows["drv"] == "AAA"
        self.assertEqual(rows[car & (truth == 1)]["lap"].tolist(), [8, 9, 10])
        self.assertTrue(truth[car & (rows["lap"] == 19)].isna().all())  # race ends too soon

    def test_learns_that_old_tyres_get_changed(self):
        rng = np.random.default_rng(0)
        age = rng.uniform(0, 30, 2000)
        pitted = (rng.uniform(size=2000) < age / 60).astype(float)
        model = stops.fit_logistic(age[:, None], pitted)
        young, old = model.chance(np.array([[2.0], [28.0]]))
        self.assertLess(young, old)

    def test_likely_lap(self):
        self.assertEqual(stops.likely_lap(np.array([0.2, 0.4, 0.3]), 10), 11)
        self.assertIsNone(stops.likely_lap(np.array([0.1, 0.1]), 10))


class Commands(unittest.TestCase):
    def test_reads_a_live_situation(self):
        args = build_parser().parse_args(
            ["pit-window", "--race", "X Grand Prix", "--lap", "20", "--compound", "medium"]
        )
        self.assertEqual((args.lap, args.compound, args.used), (20, "MEDIUM", []))


if __name__ == "__main__":
    unittest.main()
