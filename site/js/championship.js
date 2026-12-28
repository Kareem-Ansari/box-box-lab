// The championship page: pick a season and a round, and see the title odds as they stood then.

import { element, card, shape } from "./dom.js";
import { modelTag } from "./models.js";

const MODEL = "season-sim";
const LINES = 4; // how many contenders the chart follows
const WIDTH = 100;
const HEIGHT = 100;

const form = document.querySelector("#inputs");
const answer = document.querySelector("#answer");
const problem = document.querySelector("#problem");
const announce = document.querySelector("#round-name");
let data;

// Short enough for a narrow column, and never "0%" or "100%" for something that was simulated.
function short(share) {
  if (share < 0.01) return "<1%";
  return share > 0.99 ? ">99%" : `${Math.round(share * 100)}%`;
}

const kind = () => form.elements.kind.value;
const season = () => data.seasons.find((s) => s.season === Number(form.elements.season.value));
const name = (id) => data[kind()][id];
const titleChance = (round, id) => round[kind()].find((x) => x.id === id)?.chances[0] ?? 0;

// The contenders who were ever most likely to win it, best first.
function contenders(chosen) {
  const best = new Map();
  for (const round of chosen.rounds) {
    for (const { id, chances } of round[kind()]) {
      best.set(id, Math.max(best.get(id) ?? 0, chances[0]));
    }
  }
  return [...best]
    .sort(([, a], [, b]) => b - a)
    .slice(0, LINES)
    .filter(([, peak]) => peak >= 0.01)
    .map(([id]) => id);
}

function line(className, points) {
  return shape("polyline", { class: className, points: points.join(" ") });
}

// Title chance round by round, with a marker at the round being shown. Click to jump there.
function trend(chosen, index) {
  // With one round so far, it is drawn twice to make a flat line that can be seen.
  const drawn = chosen.rounds.length === 1 ? [chosen.rounds[0], chosen.rounds[0]] : chosen.rounds;
  const x = (i) => (WIDTH * i) / (drawn.length - 1);
  const y = (share) => HEIGHT * (1 - share);
  const ids = contenders(chosen);
  const picture = shape("svg", {
    viewBox: `0 0 ${WIDTH} ${HEIGHT}`,
    preserveAspectRatio: "none",
    role: "img",
    "aria-label": `Title chances of ${ids.map(name).join(", ")} after each round`,
  });
  picture.append(
    ...[0, 0.5, 1].map((share) => line("gridline", [`0,${y(share)}`, `${WIDTH},${y(share)}`])),
    line("marker", [`${x(index)},0`, `${x(index)},${HEIGHT}`]),
    ...ids.map((id, n) =>
      line(
        `series series-${n}`,
        drawn.map((round, i) => `${x(i)},${y(titleChance(round, id))}`),
      ),
    ),
  );
  picture.addEventListener("click", (event) => {
    const box = picture.getBoundingClientRect();
    const share = (event.clientX - box.left) / box.width;
    form.elements.round.value = Math.round(share * (chosen.rounds.length - 1));
    show();
  });

  const key = ids.map((id, n) => {
    const sample = shape("svg", { class: "line", viewBox: "0 0 28 8", "aria-hidden": "true" });
    sample.append(line(`series series-${n}`, ["0,4", "28,4"]));
    return element("li", {}, sample, `${name(id)} ${short(titleChance(chosen.rounds[index], id))}`);
  });
  return card(
    "How the title chances moved",
    element(
      "div",
      { class: "trend" },
      element(
        "div",
        { class: "scale", "aria-hidden": "true" },
        element("span", {}, "100%"),
        element("span", {}, "50%"),
        element("span", {}, "0%"),
      ),
      picture,
      element(
        "div",
        { class: "axis" },
        element("span", {}, `Round ${chosen.rounds[0].round}`),
        element("span", {}, `Round ${chosen.rounds.at(-1).round}`),
      ),
    ),
    element("ul", { class: "key" }, ...key),
  );
}

function verdict(chosen, favourite) {
  if (!chosen.champions) return "The season is not over yet.";
  const champion = chosen.champions[kind()];
  return champion === favourite
    ? "The model was right: they won the title."
    : `In the end ${name(champion)} won the title.`;
}

function left(round) {
  const races = round.racesLeft === 1 ? "1 race weekend" : `${round.racesLeft} race weekends`;
  const sprints = round.sprintsLeft === 1 ? "1 sprint" : `${round.sprintsLeft} sprints`;
  return round.sprintsLeft ? `${races} and ${sprints} still to run` : `${races} still to run`;
}

function headline(chosen, round) {
  const [favourite] = round[kind()];
  const [share] = favourite.chances;
  const leader = round[`${kind()}Leader`];
  return card(
    "Favourite for the title",
    element("p", { class: "headline" }, name(favourite.id)),
    element("p", {}, `${short(share)} chance. ${verdict(chosen, favourite.id)}`),
    element(
      "p",
      { class: "note" },
      `${left(round)}. Leading on points then: ${name(leader)}.`,
    ),
    modelTag(MODEL),
  );
}

function table(chosen, round) {
  const headings = [kind() === "drivers" ? "Driver" : "Team", "1st", "2nd", "3rd"];
  const rows = round[kind()].map(({ id, chances }) => {
    const team = kind() === "drivers" ? data.teams[chosen.teamOf[id]] : undefined;
    const cells = chances.map((share) => {
      const bar = shape("svg", { viewBox: "0 0 100 4", preserveAspectRatio: "none", "aria-hidden": "true" });
      bar.append(
        shape("rect", { class: "track-line", width: 100, height: 4 }),
        shape("rect", { class: "bar likely", width: 100 * share, height: 4 }),
      );
      return element("td", { class: "chance" }, short(share), bar);
    });
    return element(
      "tr",
      id === chosen.champions?.[kind()] ? { class: "first" } : {},
      element(
        "th",
        { scope: "row" },
        name(id),
        team ? element("span", { class: "under" }, team) : "",
      ),
      ...cells,
    );
  });
  const champion = chosen.champions ? " The highlighted row is who really became champion." : "";
  return card(
    "Chances of finishing the season",
    element("p", { class: "note" }, `Anyone not listed has almost no chance of a top three.${champion}`),
    element(
      "table",
      { class: "contenders" },
      element(
        "thead",
        {},
        element("tr", {}, ...headings.map((text) => element("th", { scope: "col" }, text))),
      ),
      element("tbody", {}, ...rows),
    ),
  );
}

function record() {
  const finished = data.seasons.filter((s) => s.record);
  const rows = finished.map((s) => {
    const found = s.record[kind()];
    return element(
      "tr",
      {},
      element("th", { scope: "row" }, s.unseen ? `${s.season} *` : String(s.season)),
      element("td", {}, `${found.model} of ${found.rounds}`),
      element("td", {}, `${found.leader} of ${found.rounds}`),
    );
  });
  const headings = ["Season", "Model’s favourite", "Points leader"];
  return element(
    "details",
    { class: "card" },
    element("summary", {}, "How good is this model?"),
    element(
      "p",
      {},
      "After how many rounds was each guess already naming the eventual champion? Most titles " +
        "are not close for long, so simply backing the points leader is hard to beat. The " +
        "model is more useful for saying how sure to be.",
    ),
    element(
      "table",
      { class: "record" },
      element("caption", {}, "Rounds that named the champion"),
      element(
        "thead",
        {},
        element("tr", {}, ...headings.map((text) => element("th", { scope: "col" }, text))),
      ),
      element("tbody", {}, ...rows),
    ),
    element(
      "p",
      { class: "note" },
      "* Seasons marked were not used to choose any setting, so they are the fairer test. ",
      element("a", { href: "models.html#season-sim" }, "How it works and full scores"),
    ),
  );
}

function show() {
  const chosen = season();
  const index = Number(form.elements.round.value);
  const round = chosen.rounds[index];
  const label = `round ${round.round}, the ${round.name}`;
  announce.textContent = label;
  form.elements.round.setAttribute("aria-valuetext", label);
  const open = answer.querySelector("details")?.open ?? false;
  const scores = record();
  scores.open = open;
  answer.replaceChildren(headline(chosen, round), trend(chosen, index), table(chosen, round), scores);
}

// A finished season opens half way, where it was still open. A running one opens at its latest.
function fillRounds() {
  const { rounds, complete } = season();
  form.elements.round.max = rounds.length - 1;
  form.elements.round.value = complete ? Math.floor((rounds.length - 1) / 2) : rounds.length - 1;
}

async function start() {
  const reply = await fetch(new URL("../data/championship.json", import.meta.url));
  if (!reply.ok) throw new Error(`championship file: status ${reply.status}`);
  data = await reply.json();

  form.elements.season.replaceChildren(
    ...data.seasons.map((s) => new Option(String(s.season))).reverse(),
  );
  fillRounds();
  form.addEventListener("input", (event) => {
    if (event.target.name === "season") fillRounds();
    show();
  });
  for (const button of form.querySelectorAll("[data-step]")) {
    button.addEventListener("click", () => {
      form.elements.round.stepUp(Number(button.dataset.step));
      show();
    });
  }
  form.addEventListener("submit", (event) => event.preventDefault());
  form.hidden = false;
  show();
  answer.setAttribute("aria-busy", "false");
}

start().catch(() => {
  form.hidden = true;
  answer.replaceChildren();
  answer.setAttribute("aria-busy", "false");
  problem.textContent =
    "The championship odds could not be loaded. On your own computer, run: python -m boxbox web-export";
  problem.hidden = false;
});
