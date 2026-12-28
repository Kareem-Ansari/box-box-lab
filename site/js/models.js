// Every model the pages name. The ids match those in data/predictions.json, so another
// model for the same prediction is one more entry here and one more list in the data.

import { element } from "./dom.js";

export const MODELS = {
  "practice-form": { name: "Practice and recent form", method: "weighted sum" },
  "season-sim": { name: "Season simulator", method: "10,000 played-out seasons" },
  "grid-ratings": { name: "Starting position and ratings", method: "logistic regression" },
  "forest-blend": { name: "Blend of logistic and forest", method: "average of two models" },
  "random-forest": { name: "Random forest", method: "hundreds of decision trees vote" },
  "strategy-search": { name: "Strategy search", method: "tries every plan" },
  "likely-stop": { name: "Likely stop", method: "logistic regression" },
  "usual-stint": { name: "Usual tyre life", method: "simple average" },
  "recent-form": { name: "Recent form only", method: "simple comparison" },
  "last-practice": { name: "Last practice order", method: "simple comparison" },
  "grid-only": { name: "Starting position only", method: "simple comparison" },
};

// "Made by: …" with a link to the explanation.
export function modelTag(...ids) {
  const parts = ids.flatMap((id, i) => {
    const { name, method } = MODELS[id];
    const link = element("a", { href: `models.html#${id}` }, name);
    return [i ? " and " : "", link, ` (${method})`];
  });
  return element("p", { class: "model-tag" }, "Model: ", ...parts);
}
