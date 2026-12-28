# Tyre wear model

Code: `boxbox/tyre.py` and `boxbox/tyre_backtest.py`. Cleaning: `boxbox/clean.py`.

## Tyre model
Per dry race: lap time = driver pace + compound offset + wear x tyre age + fuel x lap.
For a future race, the net change per lap (wear + fuel) comes from the same circuit over the last
3 seasons, pulled towards the all-circuit average (weight of 200 laps).

Mean error in seconds per lap, within stints of 5 or more clean laps (lower is better):

| Model | 2020-24 (tuning) | 2025-26 (held back) | All |
|---|---|---|---|
| Flat stint (no change) | 0.386 | 0.378 | 0.383 |
| Same race last year (plan's baseline) | 0.380 | 0.383 | 0.381 |
| Circuit history (this model) | 0.370 | 0.376 | 0.372 |
| Circuit history + practice long runs (not used) | 0.364 | 0.385 | 0.370 |

On the held-back seasons the new model is NOT clearly better than either (95% intervals include 0).

Tried on 2020-24 and dropped, no real gain: curved wear (log, square), warm-up laps, track
temperature, team, driver and in-season adjustments.

## Practice long runs: tested, not used
A long run is a practice stint with 5 or more steady laps. The estimate moves part of the way
towards that weekend's long-run slope. It helped on 2020-24 (0.370 to 0.364) but was clearly
worse on 2025-26 (0.376 to 0.385), so forecasts do not use it. Its settings were chosen on
2020-24 only. Rerun with `download-practice`, then `tyre-backtest --practice`.

## Choices
Traffic rule 1.5 s (1.0 to 3.0 s score the same within 0.001 s). Lap 1 and laps over 107% of the
race median removed. 30 clean laps needed for a race and compound slope. Styrian and 70th
Anniversary GPs count as Austria and Britain; the 2026 Barcelona GP counts as the old Spanish
circuit and the 2026 Spanish GP as Madrid.

## Limits
Compound names are relative to each weekend. Worn tyres get changed early, so long-stint wear is
likely understated.

## 2018
2018 tyres had other names. `boxbox/compounds.py` renames each weekend's three to SOFT, MEDIUM
and HARD, so 2018 counts as history. It changes the scores very little.

## Other model types tried (December 2026)
Each season was predicted from earlier seasons only, on 2020-24, with the same score as above.

| Model | Error (s/lap) | Against the current 0.3704 |
|---|---|---|
| Boosted trees (LightGBM) on wear per race | 0.3745 to 0.3787 | No better, or worse |
| Random forest on wear per race | 0.3739 | No clear difference |
| Bayesian model sharing strength across tracks and tyres | 0.3697 | No clear difference |
| Neural net on single laps | 0.3678 | No clear difference |
| Boosted trees, tyre age only, on single laps | 0.3708 | No clear difference |
| Smooth curve over the race lap and tyre age | 0.3670 | Slightly better, see below |

- The only small gain comes from the lap of the race (fuel and track getting faster). It is the
  same for every plan, so it would not change any strategy advice.
- Trees on single laps looked much better (down to 0.360) while they could see the gap to the
  car ahead or how long the stint turned out to be. Neither is known beforehand, so that gain
  was not real.
- Fitting a race's own laps would score 0.334. That is the room left, but it needs knowledge of
  the day itself. Updating wear from the first 10 to 30 laps of the race gained at most 0.01.
