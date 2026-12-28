// When the team will probably stop. This repeats the prediction half of
// boxbox/stops.py (the model is fitted in Python); tests/test_web.py checks that the
// two agree.

import { COMPOUNDS } from "./strategy.js";

export const GAP_CAP = 30.0; // seconds; beyond this another car makes no difference

// Points where an input's effect may change slope, as BENDS in stops.py.
const BENDS = [
  ["pastUsual", [-15, -10, -5, 0, 5, 10]],
  ["raceShare", [0.15, 0.3, 0.5, 0.7, 0.85]],
  ["age", [3, 8, 15, 25]],
  ["lapsLeft", [5, 10, 20]],
];

// The model's inputs for one car on one lap, in the order the weights expect.
export function inputs(circuit, row) {
  const c = COMPOUNDS.indexOf(row.compound);
  const x = {
    age: row.life,
    pastUsual: row.life - circuit.usual[c] * circuit.laps,
    ageShare: row.life / circuit.laps,
    raceShare: row.lap / circuit.laps,
    lapsLeft: circuit.laps - row.lap,
  };
  const values = [
    x.age,
    x.pastUsual,
    x.ageShare,
    x.raceShare,
    x.lapsLeft,
    c === 0 ? 1 : 0,
    c === 2 ? 1 : 0,
    row.stint - 1,
    row.twoUsed,
    row.sc,
    row.vsc,
    row.gapAhead,
    row.gapBehind,
    row.aheadPitted,
    row.behindPitted,
    circuit.stopWear[c],
    circuit.stopLoss,
  ];
  for (const [name, points] of BENDS) {
    for (const point of points) values.push(Math.max(x[name] - point, 0));
  }
  values.push(
    row.sc * x.ageShare,
    row.vsc * x.ageShare,
    row.sc * row.twoUsed,
    (1 - row.twoUsed) * (x.lapsLeft < 15 ? 1 : 0),
    Math.min(row.gapAhead, 3),
    Math.min(row.gapBehind, 3),
  );
  return values;
}

// Chance of pitting at the end of the lap.
export function chance(model, values) {
  if (values.length !== model.mean.length) {
    throw new Error("The model file does not match this page.");
  }
  let score = model.weights[0];
  values.forEach((value, i) => {
    score += ((value - model.mean[i]) / model.scale[i]) * model.weights[i + 1];
  });
  return 1 / (1 + Math.exp(-score));
}

// The row for a car described by the page, as stops.describe builds it.
export function liveRow(state, gapAhead, gapBehind) {
  const clip = (gap) => Math.min(Math.max(gap, 0), GAP_CAP);
  return {
    lap: Math.max(state.lap, 2),
    life: state.age + (state.lap === 1 ? 1 : 0),
    compound: state.compound,
    stint: state.stops + 1,
    twoUsed: state.used.some((c) => c !== state.compound) ? 1 : 0,
    sc: state.track === "sc" ? 1 : 0,
    vsc: state.track === "vsc" ? 1 : 0,
    gapAhead: clip(gapAhead),
    gapBehind: clip(gapBehind),
    aheadPitted: 0,
    behindPitted: 0,
  };
}

// Chance of stopping within 3 laps, by the flag, and the lap by which the stop is
// more likely than not (or null). Later laps assume it stays out and stays green.
export function outlook(model, circuit, row) {
  let stillOut = 1;
  let gone = 0;
  let soon = 0;
  let likelyLap = null;
  for (let ahead = 0; ahead < circuit.laps - row.lap; ahead += 1) {
    const later = { ...row, lap: row.lap + ahead, life: row.life + ahead };
    if (ahead > 0) {
      Object.assign(later, { sc: 0, vsc: 0, aheadPitted: 0, behindPitted: 0 });
    }
    const hazard = chance(model, inputs(circuit, later));
    gone += hazard * stillOut;
    stillOut *= 1 - hazard;
    if (ahead < 3) soon = 1 - stillOut;
    if (likelyLap === null && gone >= 0.5) likelyLap = row.lap + ahead;
  }
  return { soon, byFlag: gone, likelyLap };
}
