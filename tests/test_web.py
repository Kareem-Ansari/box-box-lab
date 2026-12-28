"""The web page repeats the models in JavaScript: check it gives the same answers."""

import dataclasses
import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from boxbox import circuits, clean, stops, strategy, web

SCRIPT = Path(__file__).with_name("web_answers.mjs")
NODE = shutil.which("node")
TRACKS = ["Alpha Grand Prix", "Beta Grand Prix"]


def made_up_laps():
    """Two seasons at two circuits, with stops, safety cars and three tyres."""
    rng = np.random.default_rng(0)
    compounds = circuits.COMPOUNDS
    rows = []
    for season, (number, race) in ((s, t) for s in (2024, 2025) for t in enumerate(TRACKS)):
        for d in range(12):
            stop = int(rng.integers(8, 30))
            first, second = compounds[d % 3], compounds[(d + 1) % 3]
            clock = d * 5.0
            for lap in range(1, 41):
                after = lap > stop
                compound = second if after else first
                life = lap - stop if after else lap
                neutral = "4" if lap in (20, 21, 22) and number == 0 else "1"
                neutral = "6" if lap == 30 and season == 2024 else neutral
                time = 90 - 0.03 * lap + (0.12 - 0.03 * compounds.index(compound)) * life
                time += 0.4 * compounds.index(compound) + d * 0.05 + rng.normal(0, 0.05)
                time += 11 if lap in (stop, stop + 1) else 0
                clock += time
                rows.append(
                    {
                        "season": season,
                        "race": race,
                        "drv": f"D{d:02}",
                        "team": "Team",
                        "lap": float(lap),
                        "time": time,
                        "sesT": clock,
                        "pin": 1.0 if lap == stop else np.nan,
                        "pout": 1.0 if lap == stop + 1 else np.nan,
                        "stint": 2.0 if after else 1.0,
                        "life": float(life),
                        "compound": compound,
                        "status": neutral,
                        "pos": float(d + 1),
                    }
                )
    return pd.DataFrame(rows)


def made_up_states():
    soft, medium, hard = circuits.COMPOUNDS
    return [
        strategy.State(soft),
        strategy.State(medium),
        strategy.State(hard),
        strategy.State(medium, lap=15, age=15),
        strategy.State(soft, lap=20, age=9, track="sc"),
        strategy.State(hard, lap=25, age=12, used=(medium,), stops=1, track="vsc"),
        strategy.State(medium, lap=39, age=39),
        strategy.State(soft, lap=30, age=5, used=(soft,), stops=3),
    ]


@unittest.skipUnless(NODE or os.environ.get("CI"), "node is not installed")
class SameAnswers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.history = circuits.History(clean.add_context(made_up_laps()))
        cls.season = 2026
        rows = stops.lap_rows_before(cls.history, cls.season)
        inputs = stops.expand(stops.table(cls.history, rows))
        cls.stop_model = stops.fit_logistic(inputs, rows["pits"].to_numpy(float))
        model = web.build(cls.history, cls.season, TRACKS, cls.stop_model)
        cls.questions = [
            {"circuit": track, "state": dataclasses.asdict(state), "gaps": [0.8, 45.0]}
            for track in TRACKS
            for state in made_up_states()
        ]
        payload = json.dumps({"model": model, "questions": cls.questions}, allow_nan=False)
        result = subprocess.run(
            [NODE, str(SCRIPT)], input=payload, capture_output=True, encoding="utf-8", timeout=120
        )
        if result.returncode:
            raise RuntimeError(result.stderr)
        cls.answers = json.loads(result.stdout)

    def test_pit_window(self):
        for question, answer in zip(self.questions, self.answers, strict=True):
            with self.subTest(**question):
                track, state = question["circuit"], strategy.State(**question["state"])
                setup = strategy.race_setup(self.history, self.season, track)
                expected = dataclasses.asdict(strategy.pit_window(setup, state))
                found = answer["window"]
                for mine, theirs in [
                    ("window", "window"),
                    ("best", "best"),
                    ("low", "low"),
                    ("high", "high"),
                    ("no_stop_share", "noStopShare"),
                    ("box_now", "boxNow"),
                ]:
                    self.assertEqual(found[theirs], expected[mine], mine)
                self.assertAlmostEqual(found["cost"], expected["cost"], places=2)
                self.assertAlmostEqual(
                    found["secondStopSaves"], expected["second_stop_saves"], places=2
                )

    def test_safety_car_history(self):
        past = web.past_safety_cars(self.history.periods, self.season, TRACKS[0])
        self.assertEqual([race["season"] for race in past], [2025, 2024])
        self.assertEqual([race["sc"] for race in past], [1, 1])

    def test_likely_stop(self):
        known = stops.Circumstances(self.history, self.season)
        for question, answer in zip(self.questions, self.answers, strict=True):
            with self.subTest(**question):
                track, state = question["circuit"], strategy.State(**question["state"])
                laps = self.history.laps_at(self.season, track)
                row = stops.live_row(track, laps, state, *question["gaps"])
                soon, first_time = stops.outlook(self.stop_model, known, row)
                found = answer["likely"]
                self.assertAlmostEqual(found["soon"], soon, places=9)
                self.assertAlmostEqual(found["byFlag"], first_time.sum(), places=9)
                self.assertEqual(found["likelyLap"], stops.likely_lap(first_time, row["lap"]))


if __name__ == "__main__":
    unittest.main()
