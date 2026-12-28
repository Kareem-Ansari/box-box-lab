// The predictions page: pick a past weekend, see what was predicted and what happened.

import { element, card, shape } from "./dom.js";
import { modelTag } from "./models.js";
import { qualiTables, raceTables } from "./record.js";

const form = document.querySelector("#inputs");
const answer = document.querySelector("#answer");
const problem = document.querySelector("#problem");
let data;

const VIEWS = {
  quali: {
    model: "practice-form",
    title: "Favourite to be fastest (pole position)",
    when: "Predicted after practice, before qualifying.",
    columns: ["Pole", "Top 3", "Top 10"],
    result: "Qualified",
    actual: (entry) => entry.actual,
    detail: (entry) => (entry.practice ? "" : "no practice lap, judged on past races"),
    happened: (entry) => `Actually qualified ${ordinal(entry.actual)}.`,
    record: (record) => [
      element(
        "p",
        {},
        "Compare the first row with the two simple guesses under it. The model is usually " +
          "ahead, but picking the very fastest driver is hard: often several are level.",
      ),
      ...qualiTables(record.quali),
      element(
        "p",
        { class: "note" },
        `Seasons before ${firstUnseen(record)} helped decide what the model looks at, ` +
          "so their numbers flatter it.",
      ),
    ],
  },
  race: {
    model: "grid-ratings",
    title: "Favourite to win",
    when: "Predicted after qualifying, once the starting order was known.",
    columns: ["Win", "Podium", "Points"],
    result: "Finished",
    actual: (entry) => entry.finish,
    detail: (entry) => (entry.start === null ? "started in the pit lane" : `started ${ordinal(entry.start)}`),
    happened: (entry) =>
      entry.finish === null
        ? "Did not finish the race."
        : `Actually finished ${ordinal(entry.finish)}.`,
    record: (record) => [
      element(
        "p",
        {},
        "Starting at the front matters so much that guessing from the start order alone is " +
          "hard to beat. The model does not clearly beat it at naming the winner. Its podium " +
          "and points percentages are measurably better.",
      ),
      ...raceTables(record.race),
    ],
  },
};

const firstUnseen = (record) => record.quali.find((s) => s.unseen)?.season ?? "the latest";

function ordinal(n) {
  const tens = n % 100;
  const ending = tens > 10 && tens < 14 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" }[n % 10] ?? "th");
  return `${n}${ending}`;
}

// Short enough for a narrow column, and never "0%" or "100%" for something that could go either way.
function short(share) {
  if (share < 0.01) return "<1%";
  return share > 0.99 ? ">99%" : `${Math.round(share * 100)}%`;
}

function chanceCell(share) {
  const bar = shape("svg", { viewBox: "0 0 100 4", preserveAspectRatio: "none", "aria-hidden": "true" });
  bar.append(
    shape("rect", { class: "track-line", width: 100, height: 4 }),
    shape("rect", { class: "bar likely", width: 100 * share, height: 4 }),
  );
  return element("td", { class: "chance" }, short(share), bar);
}

function standings(view, part) {
  const headings = ["#", "Driver", ...view.columns, view.result].map((text) =>
    element("th", { scope: "col" }, text),
  );
  const rows = part.predictions[view.model].map(({ driver, chances }, i) => {
    const entry = part.entries[driver];
    const actual = view.actual(entry);
    const under = [data.teams[entry.team], view.detail(entry)].filter(Boolean).join(" · ");
    return element(
      "tr",
      actual === 1 ? { class: "first" } : {},
      element("td", {}, String(i + 1)),
      element(
        "th",
        { scope: "row" },
        data.drivers[driver],
        element("span", { class: "under" }, under),
      ),
      ...chances.map(chanceCell),
      element("td", {}, actual === null ? "Out" : ordinal(actual)),
    );
  });
  return element(
    "table",
    { class: "standings" },
    element("thead", {}, element("tr", {}, ...headings)),
    element("tbody", {}, ...rows),
  );
}

function verdict(view, entry) {
  return view.actual(entry) === 1 ? "The model called it: they came 1st." : view.happened(entry);
}

function headline(view, part) {
  const [favourite] = part.predictions[view.model];
  const [share] = favourite.chances;
  return card(
    view.title,
    element("p", { class: "headline" }, data.drivers[favourite.driver]),
    element(
      "p",
      {},
      `${short(share)} chance, about 1 in ${Math.max(1, Math.round(1 / share))}. `,
      verdict(view, part.entries[favourite.driver]),
    ),
    element("p", { class: "note" }, view.when),
    modelTag(view.model),
  );
}

function show() {
  const chosen = new FormData(form);
  const view = VIEWS[chosen.get("view")];
  const weekend = data.weekends.find(
    (w) => w.season === Number(chosen.get("season")) && w.round === Number(chosen.get("round")),
  );
  const part = weekend[chosen.get("view")];
  const record = element(
    "details",
    { class: "card" },
    element("summary", {}, "How good is this model?"),
    ...view.record(data.record),
  );
  if (!part) {
    answer.replaceChildren(element("p", { class: "notice" }, "No prediction for this one."), record);
    return;
  }
  answer.replaceChildren(
    headline(view, part),
    card(
      "Every driver",
      element(
        "p",
        { class: "note" },
        "Listed in the order the model expected. The highlighted row is who really came first. " +
          (chosen.get("view") === "race" ? "Out means they did not finish." : ""),
      ),
      element("div", { class: "scroll" }, standings(view, part)),
    ),
    record,
  );
}

// The races of the chosen season, newest first.
function fillRounds() {
  const season = Number(form.elements.season.value);
  const weekends = data.weekends.filter((w) => w.season === season).reverse();
  form.elements.round.replaceChildren(
    ...weekends.map((w) => new Option(`${w.round}. ${w.name}`, w.round)),
  );
}

async function start() {
  const reply = await fetch(new URL("../data/predictions.json", import.meta.url));
  if (!reply.ok) throw new Error(`predictions file: status ${reply.status}`);
  data = await reply.json();

  const seasons = [...new Set(data.weekends.map((w) => w.season))].reverse();
  form.elements.season.replaceChildren(...seasons.map((s) => new Option(String(s))));
  fillRounds();
  form.addEventListener("change", (event) => {
    if (event.target.name === "season") fillRounds();
    show();
  });
  form.addEventListener("submit", (event) => event.preventDefault());
  show();
  answer.setAttribute("aria-busy", "false");
}

start().catch(() => {
  form.hidden = true;
  answer.replaceChildren();
  answer.setAttribute("aria-busy", "false");
  problem.textContent =
    "The predictions could not be loaded. On your own computer, run: python -m boxbox web-export";
  problem.hidden = false;
});
