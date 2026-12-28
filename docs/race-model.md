# Race odds: first model

Code: `boxbox/race.py`. Data: the F1DB release pinned in `boxbox/results.py`.

Win, podium and points (top 10) chance per driver, predicted once the starting grid is known.

## Result (walk-forward, 2024 to 2026, 71 races)
Log loss, lower is better. "Difference" is rating model minus grid baseline, with a 95% interval
from resampling whole races.

| Target | Grid baseline | Grid + ratings | Difference | Verdict |
|---|---|---|---|---|
| Win | 0.1031 | 0.0985 | -0.0047 (-0.0141 to +0.0042) | Not clearly better |
| Podium | 0.2287 | 0.2094 | -0.0192 (-0.0319 to -0.0065) | Better |
| Points | 0.4771 | 0.4477 | -0.0294 (-0.0489 to -0.0092) | Better |

2026 alone (23 races):

| Target | Grid baseline | Grid + ratings | Difference |
|---|---|---|---|
| Win | 0.0946 | 0.0894 | -0.0051 (-0.0213 to +0.0077) |
| Podium | 0.2294 | 0.2096 | -0.0198 (-0.0429 to +0.0008) |
| Points | 0.4929 | 0.4542 | -0.0388 (-0.0743 to -0.0064) |

- Win Brier score is not better: 0.0294 against 0.0292 overall, 0.0259 against 0.0251 in 2026.
- The model's favourite won 41 of 71 races; the pole-based baseline's favourite won 42.
- Reliability (`results/race/reliability.csv`): predicted and actual rates are mostly close. The weak spot
  is the 10-20% band, where drivers did less well than predicted (win 14% vs 10%, podium 15% vs 7%,
  about 90-100 cases each).

## How it works
- Both models are logistic regressions, one per target. The baseline sees grid position only.
  The rating model adds driver form, car form and the car's retirement rate, all from earlier races.
- Probabilities are shifted so each race sums to 1 win, 3 podiums and 10 points places.
- Refit before every race on 2018 onwards, recent races weighted more (half-life 44 races).
- Settings were fixed before the first backtest and not tuned afterwards.
- Checked: changing a race's own finishing order does not change its predicted odds.

## Not in this model
Qualifying pace beyond grid position, practice, tyres, pit stops, safety cars, weather, circuit
effects, sprint results. A later race simulator can replace `fit_predict`.

## Other model types tried (December 2026)
Walk-forward log loss (lower is better). Extra inputs: qualifying gap, race pace from earlier
laps, practice long runs.

| 2020-24, 107 races | Win | Podium | Points |
|---|---|---|---|
| Current model | 0.101 | 0.222 | 0.461 |
| Same model type with the extra inputs | 0.101 | 0.221 | 0.460 |
| Boosted trees, extra inputs | 0.103 | 0.228 | 0.464 |
| Random forest, extra inputs | 0.103 | 0.224 | 0.463 |
| Neural net, extra inputs | 0.111 | 0.224 | 0.453 |
| Ranking model (Plackett-Luce), current inputs | 0.127 | 0.250 | 0.488 |
| Average of current type and random forest, extra inputs | 0.100 | 0.219 | 0.458 |

| 2025-26, 47 races, checked once | Win | Podium | Points |
|---|---|---|---|
| Current model | 0.088 | 0.204 | 0.475 |
| Random forest, extra inputs | 0.089 | 0.195 | 0.459 |
| Neural net, extra inputs | 0.100 | 0.210 | 0.465 |
| Average of current type and random forest, extra inputs | 0.088 | 0.196 | 0.461 |

The model is unchanged. The average is the best candidate: no worse anywhere, clearly better on
podium and points in 2025-26, but not clearly better on 2020-24. Changing half-lives, winter
carry-over, priors and regularisation made no useful difference.

The random forest and the average can be picked on the site beside the model in use
(`boxbox/rivals.py`). The forest's 2025-26 row was scored when that was built; run again
there, the other rows agree with the tables to within 0.001. The extra inputs include one
small look-ahead: the fuel effect used to measure past race pace is fitted per season from
all of that season's laps in the data.
