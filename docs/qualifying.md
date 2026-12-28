# Qualifying prediction

Before qualifying: the expected order, each driver's gap to the fastest predicted, and the
chance of pole, top three and Q3 (top ten).

    python -m boxbox download-results
    python -m boxbox download-practice
    python -m boxbox quali --race "Monaco Grand Prix" --year 2026
    python -m boxbox quali-backtest

## How it works

A **practice lap** here is the driver's best three sectors added up, from dry-tyre laps that
were not deleted and did not touch the pits. Each session is compared with its own middle
driver, then later sessions count more (FP1 1, FP2 2, FP3 4).

The prediction is a weighted sum of four numbers:

| Input | Weight | Meaning |
|---|---|---|
| practice | 0.47 | the driver's practice lap this weekend |
| team_practice | 0.25 | the average of both of the team's cars |
| form | 0.31 | how the driver qualified at earlier races, recent ones counting more |
| team_form | 0.08 | the same for the team |

Weights are fitted on earlier seasons only, with absolute error, so a few crashes or rain
sessions do not dominate. For the odds, the model's past misses are added at random to each
driver's expected gap 20,000 times, and the places are counted.

**Sprint weekends** have one practice session before qualifying. In 2021 to 2023 the second
session was run after qualifying, so it is ignored. From 2024 sprint qualifying comes before
qualifying, so the practice number is the average of the two. That choice rests on only six
sprint weekends (2024).

A driver with no usable practice lap (crash, rain) is judged on form, and marked in the output.

## How good it is

Inputs and settings were chosen on 2019 to 2024. 2025 and 2026 were scored afterwards.
"Places off" is the average distance between predicted and actual position. Brier score is
the average squared error of a chance: lower is better.

| Season | Method | Places off | Pole right | Q3 drivers right (of 10) | Pole Brier |
|---|---|---|---|---|---|
| 2019-24 | last practice order | 3.13 | 34% | 7.7 | - |
| 2019-24 | recent qualifying form | 3.07 | 39% | 7.7 | 0.039 |
| 2019-24 | model | 2.70 | 46% | 8.1 | 0.036 |
| 2025 | last practice order | 3.58 | 25% | 7.7 | - |
| 2025 | recent qualifying form | 3.32 | 25% | 7.7 | 0.042 |
| 2025 | model | 3.13 | 25% | 7.8 | 0.041 |
| 2026 | last practice order | 2.22 | 30% | 8.6 | - |
| 2026 | recent qualifying form | 2.58 | 17% | 8.6 | 0.041 |
| 2026 | model | 1.99 | 35% | 8.8 | 0.036 |

The chances are close to honest: for example, drivers given 35-50% for a top-three place got
one 42% of the time. `quali-backtest` prints the whole table.

## Tried and not used

- **LightGBM** (the plan's choice), with up to twelve inputs: no better than the weighted sum
  on 2019-2024 (2.72 to 2.76 places off), so no new package.
- Soft-tyre laps only, or whole best laps instead of best sectors: slightly worse.
- Only the last practice session: clearly worse than all sessions together.

## Limits

- No weather forecast. Rain in qualifying is the main thing it cannot see.
- No circuit type, upgrades, engine penalties (those change the grid, not qualifying).
- It predicts weekends that already have results in the data. Predicting an upcoming weekend
  needs the automatic data update, which is not built yet.
- Practice hides fuel loads and engine settings, so the order can be misleading.
