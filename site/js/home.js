// The start page's headline scores, read from the same data as the scorecard.

import { element } from "./dom.js";
import { verdict } from "./format.js";

const sum = (values) => values.reduce((total, value) => total + value, 0);

function tile(title, figure, words, [judgement, kind] = []) {
  return element(
    "li",
    { class: "tile" },
    element("h3", {}, title),
    element("p", { class: "headline" }, figure),
    element("p", {}, words),
    ...(judgement ? [element("p", { class: `verdict ${kind}` }, judgement)] : []),
  );
}

function show({ record, scorecard }) {
  const races = sum(record.race.map((season) => season.races));
  const right = (id) => sum(record.race.map((season) => season.models[id].winnerRight));
  const score = (id) => scorecard.race.find((q) => q.id === id).periods.all;
  const podium = score("podium");
  const points = score("points");
  const lead = (s) => `${Math.abs(s.lead)}%`;
  const direction = (s) => (s.lead >= 0 ? "less error" : "more error");

  const section = document.querySelector("#record");
  section
    .querySelector("ul")
    .replaceChildren(
      tile("Race winners called", `${right("grid-ratings")}`, `of ${races} races`),
      tile("Who finishes top 3", lead(podium), direction(podium), verdict(podium)),
      tile("Who finishes top 10", lead(points), direction(points), verdict(points)),
    );
  section.querySelector("#record-note").textContent =
    "“Error” compares our chances with a simple guess made from the starting order. " +
    `For winners alone, that guess was right ${right("grid-only")} times. ` +
    "These are tests on past races, not forecasts published at the time.";
  section.hidden = false;
}

// The page reads fine without the scores, so a failure just leaves them out.
fetch(new URL("../data/predictions.json", import.meta.url))
  .then((reply) => (reply.ok ? reply.json() : Promise.reject()))
  .then(show)
  .catch(() => {});
