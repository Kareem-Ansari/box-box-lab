// Used by test_web.py: answer the questions on stdin with the browser's code.
import { readFileSync } from "node:fs";

import { liveRow, outlook } from "../site/js/stops.js";
import { pitWindow, samples } from "../site/js/strategy.js";

const { model, questions } = JSON.parse(readFileSync(0, "utf8"));
const answers = questions.map(({ circuit: name, state, gaps }) => {
  const circuit = model.circuits[name];
  const draws = samples(circuit, model.noise, model.offsetSpread);
  const window = pitWindow(circuit, state, draws);
  delete window.bestLaps;
  const likely = outlook(model.stopModel, circuit, liveRow(state, ...gaps));
  return { window, likely };
});
process.stdout.write(JSON.stringify(answers));
