// Runs the models off the main thread, so the page stays responsive while they work.

import { liveRow, outlook } from "./stops.js";
import { pitWindow, samples } from "./strategy.js";

self.onmessage = ({ data, origin }) => {
  // Only the page that started this worker can reach it, and such messages carry no
  // origin. Refuse anything else, in case this code is ever reused somewhere it can.
  if (origin !== "") return;
  try {
    const { model, name, states, gaps } = data;
    const circuit = model.circuits[name];
    const draws = samples(circuit, model.noise, model.offsetSpread);
    const windows = states.map((state) => pitWindow(circuit, state, draws));
    // The likely-stop model only speaks once a race is under way (gaps are given).
    const likely = gaps
      ? outlook(model.stopModel, circuit, liveRow(states[0], gaps.ahead, gaps.behind))
      : null;
    self.postMessage({ windows, likely });
  } catch (error) {
    self.postMessage({ error: error.message });
  }
};
