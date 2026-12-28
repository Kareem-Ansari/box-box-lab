// The two kinds of chart on the scorecard, as inline SVG.

import { shape } from "./dom.js";
import { percent } from "./format.js";

const WIDTH = 320;
const HEIGHT = 130;
const LEFT = 36;
const RIGHT = 6;
const TOP = 8;
const BOTTOM = 18;

function text(x, y, content, attributes = {}) {
  const node = shape("text", { x, y, class: "tick", ...attributes });
  node.append(content);
  return node;
}

function line(x1, y1, x2, y2, name) {
  return shape("line", { x1, y1, x2, y2, class: name });
}

// A round step that splits `span` into a few gridlines.
function step(span) {
  return [1, 2, 5, 10, 20, 50].find((size) => span / size <= 4) ?? 100;
}

// The lead after each race, from race `first` to race `races`. `range` is shared between the
// charts beside it, so they can be compared.
export function runningChart({ values, first, races, range, seasons, label }) {
  const size = step(range[1] - range[0] || 1);
  const low = Math.floor(range[0] / size) * size;
  const high = Math.max(Math.ceil(range[1] / size) * size, low + size);
  const x = (index) => LEFT + ((WIDTH - LEFT - RIGHT) * index) / Math.max(1, races - 1);
  const y = (value) => TOP + ((HEIGHT - TOP - BOTTOM) * (high - value)) / (high - low);
  const last = values.at(-1);
  const chart = shape("svg", {
    viewBox: `0 0 ${WIDTH} ${HEIGHT}`,
    class: "plot",
    role: "img",
    "aria-label": `${label}: lead over the simple guess after ${races} races, ${last ?? 0} percent`,
  });
  for (let value = low; value <= high; value += size) {
    chart.append(
      line(LEFT, y(value), WIDTH - RIGHT, y(value), value === 0 ? "zero" : "grid"),
      text(LEFT - 4, y(value) + 3, `${value > 0 ? "+" : ""}${value}%`, { "text-anchor": "end" }),
    );
  }
  for (const season of seasons) {
    chart.append(
      line(x(season.index), TOP, x(season.index), HEIGHT - BOTTOM, "divider"),
      text(x(season.index) + 3, HEIGHT - 5, season.label),
    );
  }
  if (!seasons.length) {
    chart.append(
      text(LEFT, HEIGHT - 5, "race 1"),
      text(WIDTH - RIGHT, HEIGHT - 5, `race ${races}`, { "text-anchor": "end" }),
    );
  }
  const points = values.map((value, i) => `${x(first - 1 + i)},${y(value)}`).join(" ");
  chart.append(shape("polyline", { points, class: "lead" }));
  if (values.length) {
    chart.append(shape("circle", { cx: x(races - 1), cy: y(last), r: 3, class: "end" }));
  }
  return chart;
}

// Chance given (across) against how often it happened (up).
export function reliabilityChart(bands, label) {
  const size = 140;
  const edge = 40;
  const span = size - edge - 12; // room on the right for "100%"
  const x = (share) => edge + span * share;
  const y = (share) => 6 + span * (1 - share);
  const centre = y(0.5);
  const chart = shape("svg", {
    viewBox: `0 0 ${size} ${size}`,
    class: "plot",
    role: "img",
    "aria-label": `${label}: chance given against how often it happened`,
  });
  for (const share of [0, 0.5, 1]) {
    chart.append(
      line(x(0), y(share), x(1), y(share), "grid"),
      line(x(share), y(0), x(share), y(1), "grid"),
      text(edge - 4, y(share) + 3, `${share * 100}%`, { "text-anchor": "end" }),
      text(x(share), y(0) + 11, `${share * 100}%`, { "text-anchor": "middle" }),
    );
  }
  chart.append(line(x(0), y(0), x(1), y(1), "perfect"));
  chart.append(text(x(0.5), size - 3, "chance given", { "text-anchor": "middle" }));
  chart.append(
    text(8, centre, "happened", { "text-anchor": "middle", transform: `rotate(-90 8 ${centre})` }),
  );
  for (const [said, happened, cases] of bands) {
    const dot = shape("circle", {
      cx: x(said),
      cy: y(happened),
      r: Math.min(5, 1.8 + Math.sqrt(cases) / 8),
      class: cases < 20 ? "dot few" : "dot",
    });
    const title = shape("title", {});
    title.append(`Said ${percent(said)}, happened ${percent(happened)}, ${cases} cases`);
    dot.append(title);
    chart.append(dot);
  }
  return chart;
}
