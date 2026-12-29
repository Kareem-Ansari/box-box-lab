# Case study: Box Box Lab

[Live site](https://kareem-ansari.github.io/box-box-lab/) · [Code](https://github.com/Kareem-Ansari/box-box-lab)

## The aim

A public website that predicts what happens on a Formula 1 weekend, is easy to use for someone
who does not follow the sport, shows honestly how good each prediction is, and costs nothing to
run.

I set the goals, made the design and product decisions and tested the results. The code was
written with Claude Code, an AI coding assistant.

## What was built

| Question | How it is answered |
|---|---|
| Who will be fastest in qualifying? | A weighted sum of this weekend's practice and recent form |
| Who will win, or finish top 3 or 10? | Logistic regression on grid position and form ratings |
| When should a car stop for tyres? | An exact search over tyres, tyre age and safety cars |
| When will the team actually stop? | Logistic regression on the state of the race |
| Who will be champion? | The rest of the season played out 10,000 times |
| "Why is this driver the favourite?" | A language model limited to the site's own numbers |

The data is 216,418 laps from 196 races (2018 to 2026) and official results. A scheduled GitHub
Actions job rebuilds the site when new data is published.

## The rule that shaped it

Every model has to be compared with a simple guess, on races it did not learn from. A model that
is not clearly better is said to be not clearly better, on the site as well as here.

"Clearly" means that resampling whole races, the 95% range of the difference does not include
zero. Whole races are resampled because drivers in one race are not independent: if one wins,
the others did not.

## Decisions worth explaining

### A safety car rate that was wrong

I asked for each circuit's safety car history. Looking into it showed that a safety car starts
on 18% of first laps and about 0.8% of later ones. The rate used by the pit search counted lap 1
but was applied only after it, so it expected 0.71 safety cars a race when 0.54 happened
(2020-24). Leaving lap 1 out gave 0.51.

### Every driver got the same plan

Testing the strategy advice on one race, every driver was given the same single plan. The cause
is real: tyre wear for one driver could not be predicted before a race, so only pace, grid
position and traffic differ. Instead of forcing variety, the advice now shows the plans that are
about as good as the first. It stays off the website, partly because it stops less often than
teams do.

### A feature that helped in tuning and hurt afterwards

Adding practice long runs to the tyre model cut the error from 0.370 to 0.364 seconds a lap on
2020-24, where it was tuned. On 2025-26 it made it worse, 0.376 to 0.385. It was left out.

### Simpler models kept

| Tried | Against | Outcome |
|---|---|---|
| Boosted trees, random forest, neural net for race odds | Logistic regression | No clear win on 2020-24 |
| Boosted trees for likely pit stop | Logistic regression | Stop at the end of this lap: AUC 0.846 for both |
| LightGBM for qualifying | Weighted sum | No better |
| Plackett-Luce ranking for race odds | Logistic regression | Clearly behind on score |

One result argues the other way. An average of logistic regression and a random forest was
better on podium and top 10 in 2025-26, but not clearly better on 2020-24. The default was not
changed on the strength of the newer seasons, which had already been looked at. Visitors can
pick the average and compare.

### A test that was too easy

The question box first answered 48 of 48 test questions correctly. Those questions were plainly
worded and written alongside it. A harder, casually worded set, half of it kept aside while
fixing, scored 17 of 25 and 15 of 21. It was saying "I don't know" to questions its numbers did
answer. After the fix it scored 24 of 25 and, on the half kept aside, 18 of 21. All of these
questions were written alongside the assistant, so this is not an independent test. Details are
in [assistant.md](assistant.md).

Its safety does not rest on the prompt. The browser cannot supply facts, the model has no tools
or secrets, and code checks every answer before it is shown. The check cannot judge reasoning.

### Publishing data carefully

Timing data is protected, so the site publishes predictions and fitted numbers, no lap times,
and no full results or starting grids. This lowers the risk and does not remove it.

## What does not work well

- Picking the race winner is no better than picking whoever starts first (41 against 42 of 71).
- The tyre wear forecast is only slightly better than assuming no wear, and not clearly so.
- The pit model does not name the first stop lap better than the usual stint length does.
- The title simulator does not name the champion more often than the points leader, and on
  2025-26 it was worse for the teams' title.
- Weather, traffic in the pit search, and upgrades are not modelled.

## What comes next

The 2027 season is the first real test: predictions published before the race, on weekends that
played no part in any choice. The automatic update has not yet run on a live weekend.
