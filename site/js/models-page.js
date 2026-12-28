// Fills the scores and weights on the "How it works" page from the exported data.

import { element } from "./dom.js";
import { qualiTables, raceScoreTable, raceTables } from "./record.js";

const INPUTS = {
  practice: "The driver's practice lap this weekend",
  team_practice: "Both team cars in practice",
  form: "Where the driver qualified in earlier races",
  team_form: "Where the team qualified in earlier races",
};

const fill = (id, ...children) => document.getElementById(id).replaceChildren(...children);

async function start() {
  const reply = await fetch(new URL("../data/predictions.json", import.meta.url));
  if (!reply.ok) throw new Error(`predictions file: status ${reply.status}`);
  const data = await reply.json();

  const weights = Object.entries(data.qualiWeights).flatMap(([name, weight]) => [
    element("dt", {}, INPUTS[name]),
    element("dd", {}, weight.toFixed(2)),
  ]);
  fill("quali-weights", element("dl", {}, ...weights));
  fill("quali-record", ...qualiTables(data.record.quali));
  fill("race-record", ...raceTables(data.record.race));
  fill("race-scores", raceScoreTable(data.record.raceScores));
}

start().catch(() => {
  const note = "Scores appear once you have run: python -m boxbox web-export";
  fill("quali-record", element("p", { class: "note" }, note));
});
