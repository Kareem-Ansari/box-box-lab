# Strategy advice

After qualifying, a plan for every driver: starting tyre, lap range for each stop, next tyres.

    python -m boxbox recommend --race "Bahrain Grand Prix" --year 2025
    python -m boxbox recommend --race "Monaco Grand Prix" --year 2025 --driver NOR

## Aims
| Starting position | The plan chosen is the one with |
|---|---|
| 1st | the best chance to win |
| 2nd to 5th | the best chance to win plus chance of a podium (so a win counts twice) |
| 6th and below, or pit lane | the best average finishing position |

The position is where the driver actually starts, so grid penalties count.

## How it works
1. **Pace** (`pace.py`). How fast each car will be in the race, from three things: the
   qualifying gap, the driver's race pace over earlier races, and this weekend's practice long
   runs compared with others on the same tyre. The weights are fitted on earlier seasons. A small
   extra bonus for starting further forward was added because the simulator needed it.
2. **Overtaking** (`overtaking.py`). For each circuit, how often a car within 1 s got past,
   given how much faster it was.
3. **Simulator** (`racesim.py`). The race lap by lap, thousands of times: tyre wear, pit loss,
   getting stuck behind slower cars, safety cars, retirements and luck.
4. **Plans** (`recommend.py`). Up to 60 sensible one and two stop plans per driver. All are tried
   on the same simulated races, then the best 6 again on fresh ones. Rivals follow usual plans.

Tyre wear, pit loss and safety car rates are the same as for the pit window (`pit-window.md`).

## What practice adds
| Predicting race pace, average miss in seconds a lap | 2020-24 | 2025-26 |
|---|---|---|
| Qualifying only | 0.47 | 0.42 |
| Qualifying and practice | 0.45 | 0.41 |
| Qualifying and earlier races | 0.375 | 0.375 |
| All three | 0.371 | 0.367 |

The gain is small. It makes **no measurable difference** to predicted finishing positions.
Practice is not used for tyre wear (see `tyre-model.md`) or for the pace gap between compounds,
where it was no better than the all-race average. Fuel loads and engine modes are not public.

## How well it does
`recommend-backtest` gives every car the plan its team really used, using only information from
before each race, and compares the simulated finish with the real one. Dry races only.

| | 2020-24 (settings chosen here) | 2025-26 (held back) |
|---|---|---|
| Average miss in finishing position: simulator | 2.45 | 2.54 |
| Same: "finishes where they started" | 2.92 | 2.74 |
| Win chance, Brier score: simulator / grid history (lower is better) | 0.029 / 0.034 | 0.027 / 0.026 |
| Podium chance, Brier score: simulator / grid history | 0.065 / 0.072 | 0.059 / 0.062 |
| Pole sitter won: real / simulator | 54% / 53% | 68% / 48% |

On 2025-26 the simulator is slightly better than the grid order, but **not clearly** (the 95%
interval includes no difference). It has not kept up with how often pole won lately.

**Against what teams did**, 2025-26 (`--advice`): share of drivers where both matched.

| | This advice | The fastest plan ignoring other cars |
|---|---|---|
| Same starting tyre | 58% | 57% |
| Same number of stops | 49% | 51% |
| First stop within 5 laps | 37% | 35% |

Taking other cars into account does **not** bring the advice closer to what teams do.

## How much the starting position changes the plan
Often not at all. Where passing is fairly easy (Bahrain, for example) the fastest plan is best
from anywhere on the grid. It matters more where passing is hard: at Monaco the simulator moves
the stop earlier for cars further back.

## What this does and does not show
- It shows the simulator is a reasonable picture of a race. It does **not** show the advised plan
  is the best one: that cannot be known, because only one plan was ever run for each car.
- Plans are fixed before the race, apart from stopping early under a safety car. Rivals do not
  react to each other, so undercuts are only partly captured.
- Tyre wear is a weak forecast (see `tyre-model.md`), and the advice leans on it heavily.
- One-off rules are not known to it, such as the two stops required at Monaco in 2025.
- Dry races only. In sprint weekends there is only one practice session, so practice counts less.
- 2025 and 2026 have been looked at several times in this project, so they are not fully unseen.
- A race needs its starting grid in the pinned results release. A new weekend needs a newer
  release (`results.py`) and a fresh practice download.
