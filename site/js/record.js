// How often the predictions were right, as tables. Used by two pages.

import { element } from "./dom.js";
import { MODELS } from "./models.js";

function table(caption, headings, rows) {
  const head = headings.map((text) => element("th", { scope: "col" }, text));
  const body = rows.map(([label, ...cells]) =>
    element(
      "tr",
      {},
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
function bySeason(caption, seasons, text) {
  const ids = Object.keys(seasons[0].models);
  return table(
    caption,
    ["", ...seasons.map((s) => String(s.season))],
    ids.map((id) => [MODELS[id].name, ...seasons.map((s) => text(s.models[id], s))]),
  );
}

export function qualiTables(seasons) {
  return [
    bySeason("Picked the fastest driver (pole)", seasons, (m, s) => `${m.poleRight} of ${s.sessions}`),
    bySeason("Drivers named correctly in the top 10", seasons, (m) => `${m.top10Right}`),
    bySeason("Average places each driver was off by", seasons, (m) => m.placesOff.toFixed(2)),
  ];
}

export function raceTables(seasons) {
  return [
    bySeason("Favourite won the race", seasons, (m, s) => `${m.winnerRight} of ${s.races}`),
    bySeason("Of 3 picks for the podium, how many got there", seasons, (m) => `${m.podiumRight}`),
    bySeason("Of 10 picks for points, how many scored", seasons, (m) => `${m.pointsRight}`),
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
