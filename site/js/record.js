// How often the predictions were right, as tables. Used by two pages.

import { element } from "./dom.js";
import { MODELS } from "./models.js";

function table(caption, headings, rows, marked) {
  const head = headings.map((text) => element("th", { scope: "col" }, text));
  const body = rows.map(([label, ...cells]) =>
    element(
      "tr",
      label === marked ? { class: "picked" } : {},
      element("th", { scope: "row" }, label),
      ...cells.map((cell) => element("td", {}, cell)),
    ),
  );
  return element(
    "div",
    { class: "scroll" },
    element(
      "table",
      { class: "record" },
      element("caption", {}, caption),
      element("thead", {}, element("tr", {}, ...head)),
      element("tbody", {}, ...body),
    ),
  );
}

// One row per model and one column per season, for one of the counted measures.
// `model` is the id of a row to pick out.
function bySeason(caption, seasons, text, model) {
  const ids = Object.keys(seasons[0].models);
  return table(
    caption,
    ["", ...seasons.map((s) => String(s.season))],
    ids.map((id) => [MODELS[id].name, ...seasons.map((s) => text(s.models[id], s))]),
    MODELS[model]?.name,
  );
}

export function qualiTables(seasons, model) {
  const row = (caption, text) => bySeason(caption, seasons, text, model);
  return [
    row("Picked the fastest driver (pole)", (m, s) => `${m.poleRight} of ${s.sessions}`),
    row("Drivers named correctly in the top 10", (m) => `${m.top10Right}`),
    row("Average places each driver was off by", (m) => m.placesOff.toFixed(2)),
  ];
}

export function raceTables(seasons, model) {
  const row = (caption, text) => bySeason(caption, seasons, text, model);
  return [
    row("Favourite won the race", (m, s) => `${m.winnerRight} of ${s.races}`),
    row("Of 3 picks for the podium, how many got there", (m) => `${m.podiumRight}`),
    row("Of 10 picks for points, how many scored", (m) => `${m.pointsRight}`),
  ];
}

const TARGETS = { win: "Win", podium: "Podium", points: "Points" };

export function raceScoreTable(scores) {
  return table(
    "Log loss over every race shown (lower is better)",
    ["", "Model", "Start only", "Difference, 95% range", "Verdict"],
    scores.map((s) => [
      TARGETS[s.target],
      s.model.toFixed(4),
      s.baseline.toFixed(4),
      `${s.low.toFixed(4)} to ${s.high.toFixed(4)}`,
      s.high < 0 ? "Better" : "Not clearly better",
    ]),
  );
}
