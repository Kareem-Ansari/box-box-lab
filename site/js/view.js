// Draws the answers. Text is only ever set with textContent, never parsed as HTML.

import { spans, percent } from "./format.js";
import { COMPOUNDS, WINDOW } from "./strategy.js";

const SVG = "http://www.w3.org/2000/svg";
const NAMES = { SOFT: "Soft", MEDIUM: "Medium", HARD: "Hard" };

function element(tag, attributes = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  node.append(...children);
  return node;
}

function shape(tag, attributes) {
  const node = document.createElementNS(SVG, tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  return node;
}

function facts(rows) {
  return element(
    "dl",
    {},
    ...rows.flatMap(([term, value]) => [element("dt", {}, term), element("dd", {}, value)]),
  );
}

const card = (title, ...children) =>
  element("div", { class: "card" }, element("h2", {}, title), ...children);

function keyItem(kind, text) {
  const swatch = shape("svg", { viewBox: "0 0 1 1", "aria-hidden": "true" });
  swatch.append(shape("rect", { class: kind, width: 1, height: 1 }));
  return element("li", {}, swatch, text);
}

// One column per lap: how often it came out as the best lap, and the window below.
function chart(circuit, found, now) {
  const laps = circuit.laps - 1;
  const counts = new Array(laps + 1).fill(0);
  for (const lap of found.bestLaps) counts[lap] += 1;
  const tallest = Math.max(1, ...counts);

  const label =
    found.low === null
      ? "No lap came out as a best lap to stop."
      : `Best lap across plausible tyre wear: mostly laps ${found.low} to ${found.high}.`;
  const bars = shape("svg", {
    viewBox: `0 0 ${laps} 100`,
    preserveAspectRatio: "none",
    role: "img",
    "aria-label": label,
  });
  const strip = shape("svg", {
    viewBox: `0 0 ${laps} 1`,
    preserveAspectRatio: "none",
    class: "window-strip",
    "aria-hidden": "true",
  });
  strip.append(shape("rect", { class: "track-line", width: laps, height: 1 }));
  for (let lap = 1; lap <= laps; lap += 1) {
    const height = Math.max((100 * counts[lap]) / tallest, counts[lap] ? 2 : 0);
    const likely = found.low !== null && lap >= found.low && lap <= found.high;
    bars.append(
      shape("rect", {
        class: likely ? "bar likely" : "bar",
        x: lap - 0.9,
        y: 100 - height,
        width: 0.8,
        height,
      }),
    );
    if (found.window.includes(lap)) {
      strip.append(shape("rect", { class: "in-window", x: lap - 1, width: 1, height: 1 }));
    }
  }
  if (now > 1) {
    bars.append(shape("rect", { class: "now", x: now - 1, width: 0.15, height: 100 }));
  }

  const key = element(
    "ul",
    { class: "key" },
    keyItem("bar likely", "Best lap, 8 in 10 cases"),
    keyItem("bar", "Best lap, other cases"),
    keyItem("in-window", `Within ${WINDOW} s of the best plan`),
  );
  if (now > 1) key.append(keyItem("now", "Now"));
  return element(
    "div",
    { class: "chart" },
    element(
      "p",
      { class: "note" },
      "Tyre wear is uncertain, so the model tries many wear rates. A taller bar means " +
        "that lap came out best more often.",
    ),
    bars,
    strip,
    element(
      "div",
      { class: "axis" },
      element("span", {}, "Lap 1"),
      element("span", {}, `Lap ${Math.round(circuit.laps / 2)}`),
      element("span", {}, `Lap ${circuit.laps}`),
    ),
    key,
  );
}

const range = (found) => {
  if (found.low === null) return "none";
  return found.low === found.high ? `lap ${found.low}` : `laps ${found.low}–${found.high}`;
};

function headline(found) {
  if (found.best === null) return element("p", { class: "headline" }, "No more stops");
  return element(
    "p",
    { class: "headline" },
    element("small", {}, "Stop at the end of lap "),
    String(found.best),
  );
}

function bestStop(circuit, found, state, extra) {
  const rows = [];
  if (found.best !== null) {
    rows.push([`Laps within ${WINDOW} s of the best plan`, spans(found.window)]);
  }
  rows.push(["Best lap, allowing for tyre wear doubt (8 in 10)", range(found)]);
  if (found.noStopShare > 0) {
    rows.push(["Cases where not stopping is best", percent(found.noStopShare)]);
  }
  if (found.secondStopSaves > 0) {
    rows.push(["Time a second stop saves", `${found.secondStopSaves.toFixed(1)} s`]);
  }
  return [headline(found), facts([...rows, ...extra]), chart(circuit, found, state.lap)];
}

// Before the race: every starting tyre, quickest first, with one of them in detail.
function before(circuit, states, windows) {
  const order = windows
    .map((found, i) => ({ found, state: states[i] }))
    .sort((a, b) => a.found.cost - b.found.cost);
  const fastest = order[0].found.cost;
  const list = element("div", { class: "starts", role: "group", "aria-label": "Starting tyre" });
  const detail = element("div");

  function show(chosen) {
    const { found, state } = order[chosen];
    const usual = Math.round(circuit.usual[COMPOUNDS.indexOf(state.compound)] * circuit.laps);
    detail.replaceChildren(
      ...bestStop(circuit, found, state, [["Teams usually stop around", `lap ${usual}`]]),
    );
    [...list.children].forEach((button, i) => {
      button.setAttribute("aria-pressed", String(i === chosen));
    });
  }

  order.forEach(({ found, state }, i) => {
    const slower = found.cost - fastest;
    const button = element(
      "button",
      { type: "button" },
      element("span", { class: state.compound.toLowerCase() }),
      `Start on ${NAMES[state.compound].toLowerCase()}`,
      element("span", { class: "note" }, i === 0 ? "quickest" : `${slower.toFixed(1)} s slower`),
    );
    button.addEventListener("click", () => show(i));
    list.append(button);
  });
  show(0);
  return [card("Best plan", list, detail)];
}

function during(circuit, state, found, likely) {
  const now = [["Pitting now beats staying out in", `${percent(found.boxNow)} of cases`]];
  const team = [
    ["Chance they stop within 3 laps", percent(likely.soon)],
    ["Chance they stop before the flag", percent(likely.byFlag)],
    [
      "More likely than not by",
      likely.likelyLap === null ? "not before the flag" : `lap ${likely.likelyLap}`,
    ],
  ];
  return [
    card("Best for the car", ...bestStop(circuit, found, state, now)),
    card("What the team will probably do", facts(team)),
    card(
      "Undercut",
      element(
        "p",
        { class: "note" },
        "Not estimated yet. The model does not know about traffic or track position, " +
          "so any undercut number would be a guess.",
      ),
    ),
  ];
}

// What happened here before. The model uses these, blended with all other circuits.
function safetyCarHistory(races) {
  if (!races.length) return card("Safety cars here", element("p", {}, "No earlier dry race."));
  const withOne = (kind) => `${races.filter((r) => r[kind] > 0).length} of ${races.length}`;
  const rows = races.map((r) =>
    element(
      "tr",
      {},
      element("th", { scope: "row" }, String(r.season)),
      element("td", {}, String(r.sc)),
      element("td", {}, String(r.vsc)),
    ),
  );
  const headings = ["Season", "Safety cars", "Virtual"].map((text) =>
    element("th", { scope: "col" }, text),
  );
  return card(
    "Safety cars here",
    facts([
      ["Dry races with a safety car", withOne("sc")],
      ["Dry races with a virtual safety car", withOne("vsc")],
    ]),
    element(
      "table",
      { class: "history" },
      element("thead", {}, element("tr", {}, ...headings)),
      element("tbody", {}, ...rows),
    ),
    element(
      "p",
      { class: "note" },
      "A few races say little about the next one, so the model leans on the average of all circuits.",
    ),
  );
}

export function render(target, circuit, states, { windows, likely }) {
  const stop = (value) => value.toFixed(1);
  const [green, sc, vsc] = circuit.loss;
  const cost = element(
    "p",
    { class: "note" },
    `${circuit.laps} laps. A stop costs about ${stop(green)} s, ${stop(sc)} s behind a ` +
      `safety car and ${stop(vsc)} s under a virtual safety car.`,
  );
  const cards = likely
    ? during(circuit, states[0], windows[0], likely)
    : before(circuit, states, windows);
  target.replaceChildren(...cards, safetyCarHistory(circuit.safetyCars), cost);
}
