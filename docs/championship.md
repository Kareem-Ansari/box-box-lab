# Championship odds

Code: `boxbox/championship.py`. Data: F1DB results, standings and calendar.

The chance of each driver and team finishing the season 1st, 2nd or 3rd, as it stood after
any round.

    python -m boxbox download-results
    python -m boxbox championship --year 2021 --round 21    # one moment in a season
    python -m boxbox championship-backtest                  # score every round (about 2 minutes)

## How it works

1. Every driver and car has a form rating from the races so far (the same ratings as the race
   odds, see [race-model.md](race-model.md)).
2. One strength per driver is a weighted sum of driver form and car form. The two weights are
   learned from the finishing orders of earlier races with a Plackett-Luce likelihood: the
   winner is drawn from the whole field, then 2nd from those left, and so on.
3. The rest of the calendar is played out 10,000 times. In each event a finishing order is
   drawn from the strengths, and each car may retire. Each team's speed takes a random step
   before every race weekend (size 0.2), shared by both its cars, so the far future is less
   certain than next week.
4. Points are added to the official standings, which include past penalties. Ties go to most
   wins, then 2nds, 3rds and 4ths.

Points: race 25 to 1 for the top ten; sprint 8 to 1 for the top eight (3, 2, 1 in 2021); one
point for fastest lap from 2019 to 2024, given here to a random top ten finisher.

## Test

The simulator was run after every round except the last, in every season from 2019, and
compared with "everyone finishes where they stand now". **Settings were chosen on 2019-2024**,
so only 2025 and 2026 are unseen. Two seasons are very few.

- **Title score:** Brier score of the champion chances. 0 is perfect, 2 is certain and wrong.
- **Top 3 score:** the same for finishing in the top three, summed over entrants.
- **Places off:** average miss in final position, for those who finished in the top ten.

| Drivers, 2019-24 | Title score | Top 3 score | Places off |
|---|---|---|---|
| Simulator | 0.181 | 0.477 | 1.26 |
| Current points order | 0.279 | 0.803 | 1.36 |

| Teams, 2019-24 | Title score | Top 3 score | Places off |
|---|---|---|---|
| Simulator | 0.263 | 0.246 | 0.60 |
| Current points order | 0.443 | 0.607 | 0.63 |

| Drivers, 2025-26 | Title score | Top 3 score | Places off |
|---|---|---|---|
| Simulator | 0.529 | 0.771 | 1.25 |
| Current points order | 0.756 | 0.978 | 1.34 |

| Teams, 2025-26 | Title score | Top 3 score | Places off |
|---|---|---|---|
| Simulator | 0.075 | 1.055 | 0.63 |
| Current points order | 0.000 | 1.289 | 0.50 |

What this does and does not show:

- Over 2022-2026, the 95% ranges (resampling whole seasons) include zero for every measure
  except the teams' top three, where the simulator is clearly better. Five seasons, with a
  handful of title fights, cannot settle the rest.
- On 2025-26 the simulator was **worse** at the teams' title (the leader always won it) and at
  team places.
- **It is no better at naming the champion.** Over 2019-24 the favourite and the points leader
  each named the driver champion in 105 of 122 rounds. On 2025-26 it was 26 of 45 against 28.
- Its chances are close to honest, over 2022-2026: entrants given 20-50% for the title won it
  34% of the time, and those given 50-80% won it 60% of the time.

## What else was tried

On 2019-24, with everything else the same:

| Strength from, 2019-24 | Drivers' title score | Teams' title score |
|---|---|---|
| Form ratings with two weights | 0.180 | 0.262 |
| A separate fitted strength per driver and car | 0.213 | 0.314 |

A fitted strength per driver and car (Plackett-Luce with recent races weighted more) was worse.
A fixed random offset per driver or car at the start of each simulation added nothing over the
step per weekend. Step sizes from 0.1 to 0.3 score almost the same.

## Limits

- The line-up is the one from the latest round, so a stand-in is assumed to stay and a driver
  who missed that race scores no more points.
- No circuit, weather or qualifying effects; upgrades are only the random step.
- Sprints use race strengths, with half the retirement chance.
- No half points for shortened races, and no future penalties.
- Past seasons use the calendar as it was finally run, so a race cancelled mid-season is
  never simulated.
- Seasons after 2026 are assumed to keep the 2026 points rules.
