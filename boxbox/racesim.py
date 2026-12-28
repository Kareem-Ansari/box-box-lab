"""Run one race many times over, lap by lap.

Each lap a car takes its pace, plus its tyre's pace and wear, plus a little noise, plus
the pit loss if it stops. A faster car that catches the one ahead either gets past
or is held behind it, so starting position and overtaking difficulty matter.
Safety cars close the field up and make stops cheaper.

All the luck (noise, safety cars, retirements, passes) is drawn once, so two plans
can be compared on exactly the same races.
"""

from dataclasses import dataclass

import numpy as np

from boxbox.circuits import GREEN, SC

SLOT = 0.25  # seconds between grid slots
PIT_LANE = 15.0  # seconds behind the back of the grid for a pit lane start
START_NOISE = 0.7  # seconds of luck at the start
LAP_NOISE = 0.3  # seconds of luck each lap
HELD = 0.5  # seconds behind a car that could not be passed
CLEAR = 0.2  # seconds in front after a pass
QUEUE = 0.5  # seconds between cars behind the safety car
SLOWER = np.array([0.0, 30.0, 25.0])  # extra seconds a lap: green, SC, VSC
OVER_LIMIT = 0.5  # seconds per lap, growing, on a tyre kept past its longest stint
EARLY = 8  # a stop this many laps ahead is taken early under a safety car or VSC
NEVER = 10_000  # a stop lap that is never reached


@dataclass
class Plans:
    """Every car's plan in every simulated race: arrays of (races, cars, 3)."""

    compound: np.ndarray  # tyre for each stint, as an index into circuits.COMPOUNDS
    stop: np.ndarray  # lap at whose end each stint stops; NEVER for no stop


@dataclass
class Luck:
    states: np.ndarray  # (races, laps): GREEN, SC or VSC
    noise: np.ndarray  # (races, cars, laps) seconds
    pace: np.ndarray  # (races, cars) this race's pace, seconds a lap
    start: np.ndarray  # (races, cars) seconds
    out: np.ndarray  # (races, cars) lap on which the car retires, or NEVER
    passing: np.ndarray  # (races, cars, laps) uniform 0-1


def draw(rng, races, pace, spread, moves, laps, retire_rate):
    """Draw the luck for `races` races. `pace` and `spread` are in seconds a lap."""
    cars = len(pace)
    states = np.zeros((races, laps), dtype=np.int8)
    edges = moves.cumsum(axis=1)
    now = np.zeros(races, dtype=np.int8)
    for lap in range(1, laps):
        now = (rng.random(races)[:, None] > edges[now, :2]).sum(axis=1).astype(np.int8)
        states[:, lap] = now
    out = np.where(
        rng.random((races, cars)) < retire_rate, rng.integers(0, laps, (races, cars)), NEVER
    )
    return Luck(
        states=states,
        noise=rng.normal(0, LAP_NOISE, (races, cars, laps)).astype(np.float32),
        pace=pace + spread * rng.standard_normal((races, cars)),
        start=rng.normal(0, START_NOISE, (races, cars)),
        out=out,
        passing=rng.random((races, cars, laps)).astype(np.float32),
    )


def run(setup, wear, offset, passing, grid, plans, luck):
    """Finishing position (1 is the winner) of every car in every race: (races, cars).

    `wear` and `offset` are (races, 3) from strategy.samples. `grid` holds the starting
    positions, NaN for the pit lane.
    """
    races, cars = luck.pace.shape
    row = np.arange(races)
    back = np.nanmax(grid) * SLOT + PIT_LANE
    total = np.where(np.isnan(grid), back, (grid - 1) * SLOT) + luck.start
    stint = np.zeros((races, cars), dtype=np.int8)
    age = np.ones((races, cars))
    loss = np.asarray(setup.loss)

    for lap in range(1, setup.laps + 1):
        state = luck.states[:, lap - 1]
        compound = np.take_along_axis(plans.compound, stint[..., None], 2)[..., 0]
        tyre = (
            np.take_along_axis(offset, compound, 1)
            + np.take_along_axis(wear, compound, 1) * age
            + OVER_LIMIT * np.maximum(age - setup.limit[compound], 0)
        )
        lap_time = luck.pace + tyre + luck.noise[:, :, lap - 1]
        lap_time = np.where(state[:, None] == GREEN, lap_time, SLOWER[state][:, None])

        planned = np.take_along_axis(plans.stop, stint[..., None], 2)[..., 0]
        early = (state != GREEN)[:, None] & (planned - lap <= EARLY) & (planned < NEVER)
        pits = ((planned <= lap) | early) & (lap < setup.laps)
        new = total + lap_time + pits * loss[state][:, None]

        if lap > 1:
            new = traffic(total, new, lap_time, pits, luck.out > lap, state, passing,
                          luck.passing[:, :, lap - 1], row)  # fmt: skip
        total = new
        stint += pits
        age = np.where(pits, 1.0, age + 1)

    # Cars still running by time, then retirements, the later the better.
    order_key = np.where(luck.out <= setup.laps, 1e9 - luck.out, total)
    return order_key.argsort(axis=1).argsort(axis=1) + 1


def traffic(before, new, lap_time, pits, running, state, passing, rolls, row):
    """Hold cars behind the ones they cannot pass. Walks the field from the front."""
    order = np.where(running, before, np.inf).argsort(axis=1)
    new = new.copy()
    front = np.full(len(row), -np.inf)  # when the last car so far crossed the line
    front_lap = np.zeros(len(row))  # and how long its lap took
    for place in range(order.shape[1]):
        car = order[:, place]
        time = new[row, car]
        takes_part = running[row, car] & ~pits[row, car]
        close = takes_part & (time < front + HELD)
        in_hand = front_lap - lap_time[row, car]
        passes = (state == GREEN) & (rolls[row, car] < passing.chance(in_hand))
        time = np.where(close & passes, np.minimum(time, front - CLEAR), time)
        time = np.where(close & ~passes, front + HELD, time)
        # Behind the safety car the queue closes up.
        queue = takes_part & (state == SC) & np.isfinite(front)
        time = np.where(queue, front + QUEUE, time)
        new[row, car] = time
        slowest = takes_part & (time >= front)
        front = np.where(slowest, time, front)
        front_lap = np.where(slowest, lap_time[row, car], front_lap)
    return new
