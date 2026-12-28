// Fills the Models page: score tables copied from docs/, and the live record and weights
// from the exported predictions.

import { element } from "./dom.js";
import { qualiTables, raceScoreTable, raceTables } from "./record.js";
import { scoreTable } from "./scores.js";

const INPUTS = {
  practice: "w1: the driver's practice lap this weekend",
  team_practice: "w2: both team cars in practice",
  form: "w3: where the driver qualified in earlier races",
  team_form: "w4: where the team qualified in earlier races",
};

const fill = (id, ...children) => document.getElementById(id).replaceChildren(...children);

async function read(path) {
  const reply = await fetch(new URL(path, import.meta.url));
  if (!reply.ok) throw new Error(`${path}: status ${reply.status}`);
  return reply.json();
}

async function showScores() {
  const tables = await read("../model-scores.json");
  for (const slot of document.querySelectorAll("[data-scores]")) {
    slot.replaceChildren(scoreTable(tables[slot.dataset.scores]));
  }
}

async function showRecord() {
  const data = await read("../data/predictions.json");
  const weights = Object.entries(data.qualiWeights).flatMap(([name, weight]) => [
    element("dt", {}, INPUTS[name]),
    element("dd", {}, weight.toFixed(2)),
  ]);
  fill("quali-weights", element("dl", {}, ...weights));
  // The third table (places off) is left out: the chart above it already shows it.
  fill("quali-record", ...qualiTables(data.record.quali).slice(0, 2));
  fill("race-record", ...raceTables(data.record.race));
  fill("race-scores", raceScoreTable(data.record.raceScores));
}

// A link such as models.html#likely-stop arrives before the tables have pushed it down.
function jumpToTarget() {
  document.getElementById(location.hash.slice(1))?.scrollIntoView();
}

showScores()
  .catch(() => {
    for (const slot of document.querySelectorAll("[data-scores]")) {
      slot.replaceChildren(element("p", { class: "note" }, "The scores could not be loaded."));
    }
  })
  .then(() =>
    showRecord().catch(() => {
      const note = "Scores appear once you have run: python -m boxbox web-export";
      fill("quali-record", element("p", { class: "note" }, note));
    }),
  )
  .then(jumpToTarget);
