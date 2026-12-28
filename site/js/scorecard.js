// The scorecard page: how the predictions did against a simple guess. The scores are worked
// out by boxbox/web_scorecard.py; this only draws them.

import { element, card } from "./dom.js";
import { percent } from "./format.js";
import { modelTag } from "./models.js";
import { reliabilityChart, runningChart } from "./scorecard-charts.js";

const ALL = "all";
const FIRST_POINT = 6; // must match web_scorecard.py

const VIEWS = {
  race: {
    model: "grid-ratings",
    simple: "grid-only",
    guess: "judging by starting position alone",
    questions: { win: "Who wins", podium: "Who finishes top 3", points: "Who finishes top 10" },
    tally: (count) => [
      "Its favourite won",
      (m) => m.winnerRight,
      `of ${count} races`,
      "Backing whoever started first",
    ],
    hit: "won",
    heading: "Favourite to win",
    missed: (place) => (place === null ? "did not finish" : `finished ${ordinal(place)}`),
    winner: "Winner",
    count: (season) => season.races,
  },
  quali: {
    model: "practice-form",
    simple: "recent-form",
    guess: "judging by recent qualifying alone",
    questions: { pole: "Who is fastest", top3: "Who is in the top 3", q3: "Who is in the top 10" },
    tally: (count) => [
      "Its favourite was fastest",
      (m) => m.poleRight,
      `of ${count} times`,
      "Backing recent form",
    ],
    hit: "fastest",
    heading: "Favourite to be fastest",
    missed: (place) => `qualified ${ordinal(place)}`,
    winner: "Fastest",
    count: (season) => season.sessions,
  },
};

const form = document.querySelector("#inputs");
const answer = document.querySelector("#answer");
const problem = document.querySelector("#problem");
let data;

function ordinal(n) {
  const tens = n % 100;
  const ending = tens > 10 && tens < 14 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" }[n % 10] ?? "th");
  return `${n}${ending}`;
}

const signed = (value) => `${value > 0 ? "+" : ""}${value}%`;

function verdict({ low, high }) {
  if (low > 0) return ["Clearly ahead", "ahead"];
  if (high < 0) return ["Clearly behind", "behind"];
  return ["Could be luck", "unsure"];
}

function summary(view, questions, records, season) {
  const tiles = questions.map(({ id, periods }) => {
    const score = periods[season];
    const [words, kind] = verdict(score);
    return element(
      "li",
      { class: "tile" },
      element("h3", {}, view.questions[id]),
      element("p", { class: "headline" }, `${Math.abs(score.lead)}%`),
      element("p", {}, score.lead >= 0 ? "less error" : "more error"),
      element("p", { class: `verdict ${kind}` }, words),
      element("p", { class: "note" }, `Likely range ${signed(score.low)} to ${signed(score.high)}`),
    );
  });
  return card(
    "The short answer",
    element(
      "p",
      {},
      `The model is compared with a simple guess: ${view.guess}. “Less error” means its ` +
        "chances were closer to what happened.",
    ),
    element("ul", { class: "tiles" }, ...tiles),
    element(
      "p",
      { class: "note" },
      "“Clearly ahead” means the whole likely range is above zero, so luck is an unlikely explanation.",
    ),
    tally(view, records, season),
    modelTag(view.model),
  );
}

// How often each method's favourite came through, added over the chosen seasons.
function tally(view, records, season) {
  const chosen = records.filter((r) => season === ALL || String(r.season) === season);
  const count = chosen.reduce((sum, r) => sum + view.count(r), 0);
  const [ours, read, of, theirs] = view.tally(count);
  const total = (id) => chosen.reduce((sum, r) => sum + read(r.models[id]), 0);
  return element(
    "p",
    {},
    `${ours} ${total(view.model)} ${of}. ${theirs} would have got ${total(view.simple)}.`,
  );
}

// The season each race of the period belongs to, in order: where the chart draws its dividers.
function seasonStarts(periods, season) {
  if (season !== ALL) return [];
  let index = 0;
  return Object.keys(periods)
    .filter((key) => key !== ALL)
    .sort()
    .map((key) => {
      const start = { label: key, index };
      index += periods[key].races;
      return start;
    });
}

function running(view, questions, season) {
  const all = questions.flatMap((q) => q.periods[season].running);
  const range = [Math.min(0, ...all), Math.max(0, ...all)];
  const charts = questions.map((q) =>
    element(
      "figure",
      {},
      element("figcaption", {}, view.questions[q.id]),
      runningChart({
        values: q.periods[season].running,
        first: FIRST_POINT,
        races: q.periods[season].races,
        range,
        seasons: seasonStarts(q.periods, season),
        label: view.questions[q.id],
      }),
    ),
  );
  return card(
    "Lead over the simple guess, race by race",
    element(
      "p",
      {},
      "Each point is the lead over all races up to then. Above the zero line, the model is ahead. " +
        `The line starts at race ${FIRST_POINT}, and swings most early on, when there is least to go on.`,
    ),
    ...charts,
  );
}

function bandTable(view, questions) {
  const rows = questions.flatMap((q) =>
    q.bands.map(([said, happened, cases]) =>
      element(
        "tr",
        {},
        element("th", { scope: "row" }, view.questions[q.id]),
        element("td", {}, percent(said)),
        element("td", {}, percent(happened)),
        element("td", {}, String(cases)),
      ),
    ),
  );
  const head = ["Question", "Chance given", "Happened", "Cases"].map((text) =>
    element("th", { scope: "col" }, text),
  );
  return element(
    "details",
    {},
    element("summary", {}, "The numbers behind the dots"),
    element(
      "div",
      { class: "scroll" },
      element(
        "table",
        { class: "record" },
        element("thead", {}, element("tr", {}, ...head)),
        element("tbody", {}, ...rows),
      ),
    ),
  );
}

function reliability(view, questions) {
  return card(
    "Do the chances mean what they say?",
    element(
      "p",
      {},
      "If it says 30% many times, it should happen about 30% of those times. A dot on the dashed " +
        "line is spot on; above it, things happened more often than said.",
    ),
    element(
      "div",
      { class: "plots" },
      ...questions.map((q) =>
        element(
          "figure",
          {},
          element("figcaption", {}, view.questions[q.id]),
          reliabilityChart(q.bands, view.questions[q.id]),
        ),
      ),
    ),
    element(
      "p",
      { class: "note" },
      "All seasons together. Bigger dots have more cases; hollow dots have under 20, so trust them little.",
    ),
    bandTable(view, questions),
  );
}

// The weekends with an official result, newest first, with what the favourite did.
function graded(view, kind, season) {
  return data.weekends
    .filter((w) => !w.provisional && w[kind]?.results[view.model])
    .filter((w) => season === ALL || String(w.season) === season)
    .map((w) => {
      const [favourite] = w[kind].predictions[view.model];
      const { favourite: place, winner } = w[kind].results[view.model];
      return { ...w, driver: favourite.driver, chance: favourite.chances[0], place, winner };
    })
    .reverse();
}

function strip(view, races) {
  const squares = [...races].reverse().map((race) => {
    const right = race.place === 1;
    const words = `${race.name} ${race.season}: ${right ? view.hit : "missed"}`;
    return element("li", { class: right ? "hit" : "miss", title: words }, right ? "✓" : "✗");
  });
  return element("ol", { class: "strip", "aria-label": "Oldest first" }, ...squares);
}

function raceTable(view, season, races) {
  const head = ["Race", view.heading, view.winner].map((text) =>
    element("th", { scope: "col" }, text),
  );
  const rows = races.map((race) => {
    const right = race.place === 1;
    return element(
      "tr",
      {},
      element("th", { scope: "row" }, race.name),
      element(
        "td",
        {},
        `${data.drivers[race.driver]} (${percent(race.chance)})`,
        element(
          "span",
          { class: right ? "under hit-words" : "under" },
          right ? `✓ ${view.hit}` : `✗ ${view.missed(race.place)}`,
        ),
      ),
      element("td", {}, data.drivers[race.winner] ?? "–"),
    );
  });
  return element(
    "table",
    { class: "record races" },
    element("caption", {}, season),
    element("thead", {}, element("tr", {}, ...head)),
    element("tbody", {}, ...rows),
  );
}

function everyRace(view, kind, season) {
  const races = graded(view, kind, season);
  const seasons = [...new Set(races.map((r) => r.season))];
  const blocks = seasons.map((year) => {
    const here = races.filter((r) => r.season === year);
    return element(
      "div",
      {},
      element("h3", {}, `${year}: ${here.filter((r) => r.place === 1).length} of ${here.length}`),
      strip(view, here),
      element(
        "details",
        {},
        element("summary", {}, `Show all ${here.length}`),
        element("div", { class: "scroll" }, raceTable(view, String(year), here)),
      ),
    );
  });
  return card(
    "Every race",
    element("p", {}, `One mark per weekend, oldest first: was the ${view.heading.toLowerCase()} right?`),
    ...blocks,
  );
}

function show() {
  const chosen = new FormData(form);
  const kind = chosen.get("view");
  const season = chosen.get("season");
  const view = VIEWS[kind];
  const questions = data.scorecard[kind];
  answer.replaceChildren(
    summary(view, questions, data.record[kind], season),
    running(view, questions, season),
    reliability(view, questions),
    everyRace(view, kind, season),
  );
}

async function start() {
  const reply = await fetch(new URL("../data/predictions.json", import.meta.url));
  if (!reply.ok) throw new Error(`predictions file: status ${reply.status}`);
  data = await reply.json();

  const seasons = Object.keys(data.scorecard.race[0].periods)
    .filter((key) => key !== ALL)
    .sort()
    .reverse();
  form.elements.season.replaceChildren(
    new Option(`All (${seasons.at(-1)} to ${seasons[0]})`, ALL),
    ...seasons.map((s) => new Option(s)),
  );
  form.addEventListener("change", show);
  form.addEventListener("submit", (event) => event.preventDefault());
  show();
  answer.setAttribute("aria-busy", "false");
}

start().catch(() => {
  form.hidden = true;
  answer.replaceChildren();
  answer.setAttribute("aria-busy", "false");
  problem.textContent =
    "The scores could not be loaded. On your own computer, run: python -m boxbox web-export";
  problem.hidden = false;
});
