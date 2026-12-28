"""The best lap to pit, and how sure we can be of it.

    python -m boxbox pit-window --race "Bahrain Grand Prix"
    python -m boxbox pit-window --race "Bahrain Grand Prix" --lap 20 --compound MEDIUM \
        --age 20 --track sc                          # during a race

A dry lap costs: compound pace + wear x tyre age. A stop costs the circuit's pit loss,
less behind a safety car. The search works backwards from the last lap and finds the
cheapest choice at every lap, for every tyre, with safety cars arriving at random at
the circuit's usual rate. It is exact, so it needs no random race simulations.

The wear forecast is weak, so the search is repeated over many plausible wear values
and the answer is a range of laps. Track position and traffic are not modelled.
"""

from dataclasses import dataclass, replace

import numpy as np

from boxbox.circuits import (
    COMPOUNDS,
    GREEN,
    SC,
    VSC,
    pace_offsets,
    pit_loss,
    safety_car,
    stint_shares,
)

TRACK = {"green": GREEN, "sc": SC, "vsc": VSC}
MAX_STOPS = 2  # stops the plan may still make
WINDOW = 1.0  # seconds: stopping within this of the best plan counts as in the window
DRAWS = 200  # plausible wear values to try
OFFSET_SPREAD = 0.15  # seconds; assumed doubt about the pace gap between compounds
IMPOSSIBLE = 1e6


@dataclass
class Setup:
    """Everything the search needs about one race. Plain numbers, so it can be exported."""

    laps: int
    loss: tuple  # seconds lost by a stop: green, safety car, VSC
    moves: np.ndarray  # 3x3 chance of each track state on the next lap
    wear: np.ndarray  # seconds per lap of tyre age, per compound
    offset: np.ndarray  # seconds per lap slower than a new medium, per compound
    limit: np.ndarray  # longest stint in laps, per compound
    wear_spread: np.ndarray
    alike: float


@dataclass
class State:
    """Where one car is now. It pits, or not, at the end of `lap`."""

    compound: str | None
    lap: int = 1
    age: int = 1
    used: tuple = ()  # other dry compounds already raced
    stops: int = 0
    track: str = "green"


def race_setup(history, season, track, laps=None):
    """Describe a race at `track` in `season`, using only earlier seasons."""
    laps = laps or history.laps_at(season, track)
    fuel = history.fuel[max(s for s in history.fuel if s < season)]
    nets = [history.net(season, track, c) for c in COMPOUNDS]
    middle = nets[1] if nets[1] is not None else 0.0
    wear = np.array([(middle if n is None else n) - fuel for n in nets])
    offsets = pace_offsets(history.offsets, season)
    _, longest = stint_shares(history.stints, season, track)
    spread, alike = history.uncertainty(season)
    return Setup(
        laps=laps,
        loss=pit_loss(history.stops, season, track),
        moves=safety_car(history.periods, season, track),
        wear=order_wear(wear),
        offset=np.array([offsets[c] for c in COMPOUNDS]),
        limit=np.array([max(1, round(longest[c] * laps)) for c in COMPOUNDS]),
        wear_spread=spread,
        alike=alike,
    )


def order_wear(wear):
    """No tyre loses time backwards, and a softer tyre never wears less than a harder one."""
    wear = np.clip(wear, 0, None)
    return np.maximum.accumulate(wear[..., ::-1], axis=-1)[..., ::-1]


def samples(setup, draws=DRAWS, seed=0):
    """Plausible wear and pace values: (draws, 3) each. The first row is the estimate."""
    rng = np.random.default_rng(seed)
    shared = rng.standard_normal((draws, 1))
    own = rng.standard_normal((draws, 3))
    noise = np.sqrt(setup.alike) * shared + np.sqrt(1 - setup.alike) * own
    wear = setup.wear + setup.wear_spread * noise
    offset = setup.offset + OFFSET_SPREAD * rng.standard_normal((draws, 3)) * [1, 0, 1]
    offset[:, 0] = np.minimum(offset[:, 0], 0)
    offset[:, 2] = np.maximum(offset[:, 2], 0)
    wear[0], offset[0] = setup.wear, setup.offset
    return order_wear(wear), offset


def solve(setup, state, wear, offset):
    """Work backwards from the flag, and price each lap the car could stop on.

    Returns a dict with, per draw (row):
        stop_on  cost of staying out until the end of each lap, then stopping (laps columns)
        no_stop  cost of never stopping again
        pit, stay  cost of the two choices open right now
    Costs are seconds relative to an arbitrary zero; only differences mean anything.
    """
    check(setup, state)
    draws, now = len(wear), state.lap
    held = COMPOUNDS.index(state.compound)
    two = any(c != state.compound for c in state.used)
    stops = max(MAX_STOPS - state.stops, 1)
    ages = int(max(setup.limit.max(), state.age + setup.laps - now)) + 1
    age = np.arange(1, ages + 1)
    lap_cost = offset[:, :, None] + wear[:, :, None] * age  # (draws, compound, age)
    allowed = age[None, :] <= setup.limit[:, None]  # (compound, age)

    # value[draw, track, compound, age-1, used two, stops left]: cost of the laps to come
    value = np.zeros((draws, 3, 3, ages, 2, stops + 1), dtype=np.float32)
    value[:, :, :, :, 0] = IMPOSSIBLE  # the rules require two dry compounds
    stop_on = np.full((draws, setup.laps - now), IMPOSSIBLE)
    pit = np.full(draws, IMPOSSIBLE)
    stay = np.full(draws, IMPOSSIBLE)

    for lap in range(setup.laps - 1, now - 1, -1):
        here = TRACK[state.track] if lap == now else GREEN
        ahead = np.einsum("st,dtcauk->dscauk", setup.moves.astype(np.float32), value)
        best = np.full_like(value, IMPOSSIBLE)
        # stay out: the tyre is one lap older
        older = lap_cost[:, :, 1:]
        best[:, :, :, :-1] = older[:, None, :, :, None, None] + ahead[:, :, :, 1:]
        for c in range(3):
            best[:, :, c, ~np.r_[allowed[c, 1:], False]] = IMPOSSIBLE
        # or stop for a new set of any compound
        fresh = ahead[:, :, :, 0]  # (draws, track, compound, used two, stops left)
        for new in range(3):
            price = np.array(setup.loss, dtype=np.float32)
            entry = price[None, :, None, None] + lap_cost[:, None, new, 0, None, None]
            for c in range(3):
                after = fresh[:, :, new] if new == c else fresh[:, :, new][:, :, [1, 1]]
                option = entry + after[:, :, :, :-1]  # one stop fewer afterwards
                target = best[:, :, c, :, :, 1:]
                np.minimum(target, option[:, :, None], out=target)

        # price stopping (or not) at the end of this lap for the car being followed
        tyre_age = state.age + lap - now
        if tyre_age <= setup.limit[held] or lap == now:
            options = []
            for new in range(3):
                used_two = int(two or new != held)
                cost = setup.loss[here] + lap_cost[:, new, 0]
                options.append(cost + ahead[:, here, new, 0, used_two, stops - 1])
            stop_on[:, lap - now] = np.min(options, axis=0)
        if lap == now:
            pit = stop_on[:, 0].copy()
            if tyre_age < setup.limit[held]:
                stay = lap_cost[:, held, tyre_age] + ahead[:, here, held, tyre_age, int(two), stops]
        value = best

    # add the cost of the laps driven on the current tyre before each possible stop
    path = lap_cost[:, held, state.age : state.age + setup.laps - now - 1]
    before = np.concatenate([np.zeros((draws, 1)), np.cumsum(path, axis=1)], axis=1)
    stop_on = stop_on + before
    stop_on[:, state.age - 1 + np.arange(setup.laps - now) >= setup.limit[held]] = IMPOSSIBLE
    stop_on[:, 0] = pit
    finish = state.age + setup.laps - now
    no_stop = np.full(draws, IMPOSSIBLE)
    if two and finish <= setup.limit[held]:
        no_stop = lap_cost[:, held, state.age : finish].sum(axis=1)
    return {"stop_on": stop_on, "no_stop": no_stop, "pit": pit, "stay": stay}


def check(setup, state):
    """Refuse inputs that would give a meaningless answer."""
    names = {state.compound, *state.used}
    if not names <= set(COMPOUNDS):
        raise ValueError(f"compounds must be one of {COMPOUNDS}")
    if state.track not in TRACK:
        raise ValueError(f"track must be one of {list(TRACK)}")
    if not 1 <= state.lap < setup.laps:
        raise ValueError(f"lap must be from 1 to {setup.laps - 1}")
    if not 1 <= state.age <= 100 or state.stops < 0:
        raise ValueError("tyre age must be from 1 to 100, and stops cannot be negative")


@dataclass
class Window:
    """The answer for one car. Laps are the lap at whose end it stops."""

    window: list  # laps in the window on the central estimate
    best: int | None  # best lap on the central estimate, None for no further stop
    low: int | None  # 80% of wear values put the best lap between low and high
    high: int | None
    no_stop_share: float  # share of wear values for which not stopping is best
    cost: float  # seconds, for comparing starting compounds
    box_now: float  # share of wear values for which pitting now beats staying out
    second_stop_saves: float  # seconds; 0 when one more stop is enough


def pit_window(setup, state, draws=DRAWS):
    wear, offset = samples(setup, draws)
    saving = 0.0
    if state.stops == 0:  # compare with a plan that may stop only once more
        once = solve(setup, replace(state, stops=1), wear[:1], offset[:1])
        saving = float(min(once["stop_on"].min(), once["no_stop"].min()))
    result = solve(setup, state, wear, offset)
    stop_on, no_stop = result["stop_on"], result["no_stop"]
    cheapest = np.minimum(stop_on.min(axis=1), no_stop)
    inside = stop_on <= cheapest[:, None] + WINDOW
    laps = np.arange(state.lap, setup.laps)
    stopping = stop_on.min(axis=1) <= no_stop
    best_laps = laps[stop_on.argmin(axis=1)]
    low = high = None
    if stopping.any():
        low, high = (int(x) for x in np.quantile(best_laps[stopping], [0.1, 0.9]))
    if state.stops == 0:
        saving = max(saving - float(cheapest[0]), 0.0)
    return Window(
        window=[int(x) for x in laps[inside[0]]],
        best=int(best_laps[0]) if stopping[0] else None,
        low=low,
        high=high,
        no_stop_share=float((~stopping).mean()),
        cost=float(cheapest.mean()),
        box_now=float((result["pit"] < result["stay"]).mean()),
        second_stop_saves=saving,
    )


def describe(history, season, track, laps, state):
    """Print the answer. Before the race (lap 1) every starting compound is compared."""
    setup = race_setup(history, season, track, laps)
    check(setup, state if state.compound else replace(state, compound=COMPOUNDS[0]))
    before = state.lap == 1 and state.age == 1 and not state.used
    starts = COMPOUNDS if before and state.compound is None else [state.compound]
    green, sc, vsc = setup.loss
    print(f"{season} {track}, {setup.laps} laps")
    print(f"A stop costs {green:.1f} s, {sc:.1f} s behind a safety car, {vsc:.1f} s under VSC.")
    wears = ", ".join(f"{c} {w:.3f}" for c, w in zip(COMPOUNDS, setup.wear, strict=True))
    print(f"Wear (seconds per lap of tyre age): {wears}")
    results = {c: pit_window(setup, replace(state, compound=c)) for c in starts}
    for compound, found in sorted(results.items(), key=lambda item: item[1].cost):
        print(f"\n{'Start on' if before else 'On'} {compound}:")
        if len(results) > 1:
            extra = found.cost - min(r.cost for r in results.values())
            print(f"  {extra:.1f} s slower than the best start" if extra else "  best start")
        if found.best is None:
            print("  best plan: no further stop")
        else:
            print(f"  best lap to stop: {found.best}")
            print(f"  within {WINDOW:.0f} s of the best plan: laps {spans(found.window)}")
        if found.low is not None:
            print(f"  allowing for wear doubt (8 in 10): laps {found.low} to {found.high}")
        if found.no_stop_share > 0:
            print(f"  not stopping is best for {found.no_stop_share:.0%} of wear values")
        if found.second_stop_saves > 0:
            print(f"  a second stop saves {found.second_stop_saves:.1f} s over one more stop")
        if not before:
            print(f"  pit at the end of this lap: better for {found.box_now:.0%} of wear values")


def spans(laps):
    """[3, 4, 5, 9] -> "3-5, 9"."""
    groups = []
    for lap in laps:
        if groups and lap == groups[-1][1] + 1:
            groups[-1][1] = lap
        else:
            groups.append([lap, lap])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in groups)
