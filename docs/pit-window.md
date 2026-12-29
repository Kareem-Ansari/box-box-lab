# Pit window

Two different questions, two models.

| Question | Command | Code |
|---|---|---|
| When is it best to stop? | `pit-window` | `boxbox/strategy.py` |
| When will the team probably stop? | `likely-stop` | `boxbox/stops.py` |

Both read the per-circuit facts in `boxbox/circuits.py`, always from earlier seasons only.

## Per-circuit facts
| Fact | How it is measured |
|---|---|
| Pit loss | In-lap plus out-lap against cars staying out, last 3 seasons |
| Pit loss behind a safety car | The same over 4 laps, so the car can rejoin the queue; pooled over all circuits |
| Safety car and VSC | How often one starts per lap after lap 1, and how long it lasts, all dry races since 2018 |
| Wear | The tyre model's forecast (see `tyre-model.md`) with the fuel effect taken out |
| New tyre pace | Soft and hard against medium, pooled over all races |
| Longest stint | 95% of past stints at the circuit were no longer than this |

A circuit with little data is pulled towards the all-circuit average.

## Safety cars

    python -m boxbox safety-cars                              # every circuit
    python -m boxbox safety-cars --race "Monaco Grand Prix"   # one circuit, race by race

Tested on 2020-24 (92 dry races), each predicted from earlier seasons only:

- **Lap 1 is different.** A safety car starts on 18% of first laps and about 0.8% of later
  ones. No plan or simulation starts one on lap 1, so lap 1 is left out of the rate. Counting
  it predicted 0.71 safety cars per race after lap 1, against 0.54 that happened; without it,
  0.51. The other scores barely move.
- **A circuit's own history says little.** Using the same rate everywhere scores as well as
  using each circuit's. Trusting the circuit more scores clearly worse, so the blend stays.
- Also tried, no clear gain: learning from wet races too, and counting recent seasons more.
A lap costs compound pace plus wear times tyre age; a stop costs the pit loss. The search works
backwards from the last lap over every tyre, age and track state, with safety cars arriving at
random. It allows up to 2 more stops and requires two dry compounds. It is exact, so it replaces
the random race simulations the project plan suggested.

The window is every lap within 1 s of the best plan. Because wear forecasts are weak, the search
is repeated over 200 wear values, spread as widely as past forecasts missed. "8 in 10" is where
the best lap fell for 80% of them.

## Likely stop
Logistic regression on: tyre age, age against the usual stint, race distance run, compound,
stops made, safety car or VSC, gaps, whether the cars just ahead and behind stopped, wear and pit
loss. Gradient boosted trees scored the same on 2020-24, so the simpler model is used. Team habits
made no useful difference and were left out.

That comparison asks a narrower question than the table below: does the car stop at the end of
**this** lap? Both score an AUC of 0.846 (LightGBM with 300 trees, learning rate 0.02, 15 leaves,
at least 200 laps a leaf; each season predicted from earlier ones). The table asks whether it
stops **within 3 laps**, which is harder to rank: AUC 0.815.

## How well it does
`pit-backtest` predicts each season from earlier seasons only, on dry races. The baseline is the
same model told only how far the tyre is past its usual stint length.

| | 2020-24 (choices made here) | 2025-26 |
|---|---|---|
| Pits within 3 laps, Brier score: model / baseline (lower is better) | 0.0730 / 0.0800 | 0.0706 / 0.0783 |
| Same, AUC: model / baseline (higher is better) | 0.815 / 0.709 | 0.800 / 0.687 |
| First stop, average miss in laps: likely-stop model | 8.05 | 7.71 |
| First stop, average miss in laps: usual stint length | 7.68 | 8.29 |
| First stop, average miss in laps: best plan | 8.82 | 8.67 |
| Team stopped inside the 1 s window | 33% | 33% |
| Team stopped inside the 8-in-10 range | 67% | 68% |

- "Within 3 laps" is clearly better than the baseline in both periods.
- Naming the first stop lap early in the race is **no better** than the usual stint length
  (the 95% interval for the difference includes 0 in both periods).
- The 8-in-10 range is wide, about 18 laps, and measures doubt about the best lap. It is not a
  promise about where teams stop.
- 2025 and 2026 were not used to choose anything here, but the tyre model underneath has been
  checked against them several times, so they are not a completely unseen test.

## Limits
- Track position and traffic are ignored, so undercuts and Monaco-style track position are missed.
- Wear is a straight line: there is no sudden drop-off, only the longest-stint limit.
- Dry races only. Red flags are ignored.
- A softer tyre is never allowed to wear less than a harder one, even if a forecast says so.
- The doubt about compound pace (0.15 s) is an assumption, not a measurement.
- The track state of a lap includes a safety car called late in that lap, which flatters the
  likely-stop scores a little.
