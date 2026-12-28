// The best lap to pit. This repeats boxbox/strategy.py, which explains the method;
// tests/test_web.py checks that the two agree. Math.fround keeps the same 32-bit
// precision as the Python arrays, so that ties between laps break the same way.

export const COMPOUNDS = ["SOFT", "MEDIUM", "HARD"];
export const TRACKS = ["green", "sc", "vsc"]; // the order of circuit.loss and circuit.moves
const MAX_STOPS = 2; // stops the plan may still make
export const WINDOW = 1.0; // seconds: stopping within this of the best plan is in the window
const IMPOSSIBLE = 1e6;
const f = Math.fround;

// No tyre loses time backwards, and a softer tyre never wears less than a harder one.
function orderWear(wear) {
  const [soft, medium, hard] = wear.map((w) => Math.max(w, 0));
  const middle = Math.max(medium, hard);
  return [Math.max(soft, middle), middle, hard];
}

// Plausible wear and pace values. The first one is the estimate itself.
export function samples(circuit, noise, offsetSpread) {
  const own = Math.sqrt(1 - circuit.alike);
  const shared = Math.sqrt(circuit.alike);
  return noise.own.map((values, draw) => {
    if (draw === 0) {
      return { wear: orderWear(circuit.wear), offset: [...circuit.offset] };
    }
    const wear = circuit.wear.map(
      (w, c) => w + circuit.wearSpread[c] * (shared * noise.shared[draw] + own * values[c]),
    );
    const offset = circuit.offset.map(
      (o, c) => o + offsetSpread * noise.offset[draw][c] * (c === 1 ? 0 : 1),
    );
    offset[0] = Math.min(offset[0], 0);
    offset[2] = Math.max(offset[2], 0);
    return { wear: orderWear(wear), offset };
  });
}

// Refuse inputs that would give a meaningless answer.
export function check(circuit, state) {
  const names = [state.compound, ...state.used];
  if (!names.every((name) => COMPOUNDS.includes(name))) {
    throw new Error(`Tyre must be one of ${COMPOUNDS.join(", ")}.`);
  }
  if (!TRACKS.includes(state.track)) {
    throw new Error(`Track must be one of ${TRACKS.join(", ")}.`);
  }
  if (!Number.isInteger(state.lap) || state.lap < 1 || state.lap >= circuit.laps) {
    throw new Error(`Lap must be a whole number from 1 to ${circuit.laps - 1}.`);
  }
  if (!Number.isInteger(state.age) || state.age < 1 || state.age > 100) {
    throw new Error("Tyre age must be a whole number from 1 to 100.");
  }
  if (!Number.isInteger(state.stops) || state.stops < 0) {
    throw new Error("Stops made cannot be negative.");
  }
}

// Work backwards from the flag for one set of wear values, and price each lap the car
// could stop on. Returns seconds relative to an arbitrary zero; only differences matter.
export function solve(circuit, state, { wear, offset }) {
  check(circuit, state);
  const { laps, limit, loss } = circuit;
  const now = state.lap;
  const held = COMPOUNDS.indexOf(state.compound);
  const two = state.used.some((c) => c !== state.compound) ? 1 : 0;
  const stops = Math.max(MAX_STOPS - state.stops, 1);
  const ages = Math.max(...limit, state.age + laps - now) + 1;
  const moves = circuit.moves.map((row) => row.map(f));
  const price = loss.map(f);
  const lapCost = [0, 1, 2].map((c) =>
    Float64Array.from({ length: ages }, (_, i) => offset[c] + wear[c] * (i + 1)),
  );

  // value[track][compound][age-1][used two][stops left]: cost of the laps to come
  const levels = stops + 1;
  const perAge = 2 * levels;
  const perCompound = ages * perAge;
  const perTrack = 3 * perCompound;
  const index = (track, c, age, used, left) =>
    track * perTrack + c * perCompound + age * perAge + used * levels + left;
  let value = new Float32Array(3 * perTrack);
  for (let i = 0; i < value.length; i += perAge) {
    value.fill(IMPOSSIBLE, i, i + levels); // the rules require two dry compounds
  }
  let ahead = new Float32Array(value.length); // value, averaged over the next lap's track
  let best = new Float32Array(value.length);

  const count = laps - now;
  const stopOn = new Float64Array(count).fill(IMPOSSIBLE);
  let pit = IMPOSSIBLE;
  let stay = IMPOSSIBLE;

  for (let lap = laps - 1; lap >= now; lap -= 1) {
    const here = lap === now ? TRACKS.indexOf(state.track) : 0;
    for (let s = 0; s < 3; s += 1) {
      const [green, sc, vsc] = moves[s];
      for (let i = 0; i < perTrack; i += 1) {
        ahead[s * perTrack + i] = f(
          f(f(green * value[i]) + f(sc * value[perTrack + i])) +
            f(vsc * value[2 * perTrack + i]),
        );
      }
    }

    // stay out: the tyre is one lap older
    best.fill(IMPOSSIBLE);
    for (let s = 0; s < 3; s += 1) {
      for (let c = 0; c < 3; c += 1) {
        const end = Math.min(ages - 1, limit[c] - 1);
        for (let age = 0; age < end; age += 1) {
          const older = lapCost[c][age + 1];
          const to = index(s, c, age, 0, 0);
          for (let k = 0; k < perAge; k += 1) {
            best[to + k] = older + ahead[to + perAge + k];
          }
        }
      }
    }
    // or stop for a new set of any compound
    for (let s = 0; s < 3; s += 1) {
      for (let fresh = 0; fresh < 3; fresh += 1) {
        const entry = f(price[s] + lapCost[fresh][0]);
        for (let c = 0; c < 3; c += 1) {
          for (let used = 0; used < 2; used += 1) {
            const after = fresh === c ? used : 1;
            for (let left = 1; left < levels; left += 1) {
              const option = f(entry + ahead[index(s, fresh, 0, after, left - 1)]);
              for (let age = 0; age < ages; age += 1) {
                const to = index(s, c, age, used, left);
                if (option < best[to]) best[to] = option;
              }
            }
          }
        }
      }
    }

    // price stopping (or not) at the end of this lap for the car being followed
    const tyreAge = state.age + lap - now;
    if (tyreAge <= limit[held] || lap === now) {
      let cheapest = Infinity;
      for (let fresh = 0; fresh < 3; fresh += 1) {
        const usedTwo = two || fresh !== held ? 1 : 0;
        const cost = loss[here] + lapCost[fresh][0];
        cheapest = Math.min(cheapest, cost + ahead[index(here, fresh, 0, usedTwo, stops - 1)]);
      }
      stopOn[lap - now] = cheapest;
    }
    if (lap === now) {
      pit = stopOn[0];
      if (tyreAge < limit[held]) {
        stay = lapCost[held][tyreAge] + ahead[index(here, held, tyreAge, two, stops)];
      }
    }
    [value, best] = [best, value];
  }

  // add the cost of the laps driven on the current tyre before each possible stop
  let before = 0;
  for (let i = 0; i < count; i += 1) {
    if (i > 0) before += lapCost[held][state.age + i - 1];
    stopOn[i] = state.age - 1 + i >= limit[held] ? IMPOSSIBLE : stopOn[i] + before;
  }
  stopOn[0] = pit;

  const finish = state.age + laps - now;
  let noStop = IMPOSSIBLE;
  if (two && finish <= limit[held]) {
    noStop = 0;
    for (let age = state.age; age < finish; age += 1) noStop += lapCost[held][age];
  }
  return { stopOn, noStop, pit, stay };
}

// Linear interpolation between the two nearest values, as numpy.quantile does.
function quantile(sorted, q) {
  const place = (sorted.length - 1) * q;
  const low = Math.floor(place);
  const high = Math.min(low + 1, sorted.length - 1);
  return sorted[low] + (sorted[high] - sorted[low]) * (place - low);
}

// The answer for one car. Laps are the lap at whose end it stops.
export function pitWindow(circuit, state, draws) {
  const smallest = (result) => Math.min(...result.stopOn, result.noStop);
  let once = null;
  if (state.stops === 0) {
    // compare with a plan that may stop only once more
    once = smallest(solve(circuit, { ...state, stops: 1 }, draws[0]));
  }

  const bestLaps = []; // best lap for each set of wear values that says to stop
  let window = [];
  let best = null;
  let total = 0;
  let boxNow = 0;
  let firstCheapest = 0;
  draws.forEach((draw, number) => {
    const { stopOn, noStop, pit, stay } = solve(circuit, state, draw);
    let at = 0;
    for (let i = 1; i < stopOn.length; i += 1) {
      if (stopOn[i] < stopOn[at]) at = i;
    }
    const cheapest = Math.min(stopOn[at], noStop);
    const stopping = stopOn[at] <= noStop;
    if (stopping) bestLaps.push(state.lap + at);
    if (number === 0) {
      firstCheapest = cheapest;
      best = stopping ? state.lap + at : null;
      window = [...stopOn.keys()]
        .filter((i) => stopOn[i] <= cheapest + WINDOW)
        .map((i) => state.lap + i);
    }
    total += cheapest;
    if (pit < stay) boxNow += 1;
  });

  const sorted = [...bestLaps].sort((a, b) => a - b);
  return {
    window,
    best,
    low: sorted.length ? Math.trunc(quantile(sorted, 0.1)) : null,
    high: sorted.length ? Math.trunc(quantile(sorted, 0.9)) : null,
    noStopShare: (draws.length - bestLaps.length) / draws.length,
    cost: total / draws.length,
    boxNow: boxNow / draws.length,
    secondStopSaves: once === null ? 0 : Math.max(once - firstCheapest, 0),
    bestLaps,
  };
}
