// The predictions page: pick a weekend, see what was predicted and what happened.

import { askBox } from "./ask/box.js";
import { element, card, shape } from "./dom.js";
import { modelTag } from "./models.js";
import { qualiTables, raceTables } from "./record.js";

const form = document.querySelector("#inputs");
const answer = document.querySelector("#answer");
const problem = document.querySelector("#problem");
let data;
let askAbout;

const VIEWS = {
  quali: {
    model: "practice-form",
    title: "Favourite to be fastest (pole position)",
    when: "Predicted after practice, before qualifying.",
    columns: ["Pole", "Top 3", "Top 10"],
    detail: (entry) => (entry.practice ? "" : "no practice lap, judged on past races"),
    happened: (place) => `Actually qualified ${ordinal(place)}.`,
    winner: (name) => `Pole went to ${name}.`,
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
    detail: () => "",
    happened: (place) =>
      place === null ? "Did not finish the race." : `Actually finished ${ordinal(place)}.`,
    winner: (name) => `${name} won.`,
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
  const headings = ["#", "Driver", ...view.columns].map((text) =>
    element("th", { scope: "col" }, text),
  );
  const rows = part.predictions[view.model].map(({ driver, chances }, i) => {
    const entry = part.entries[driver];
    const under = [data.teams[entry.team], view.detail(entry)].filter(Boolean).join(" · ");
    return element(
      "tr",
      driver === part.results[view.model]?.winner ? { class: "first" } : {},
      element("td", {}, String(i + 1)),
      element(
        "th",
        { scope: "row" },
        data.drivers[driver],
        element("span", { class: "under" }, under),
      ),
      ...chances.map(chanceCell),
    );
  });
  return element(
    "table",
    { class: "standings" },
    element("thead", {}, element("tr", {}, ...headings)),
    element("tbody", {}, ...rows),
  );
}

function verdict(view, result) {
  if (result === null) return "Not decided yet.";
  const { winner, favourite } = result;
  if (favourite === 1) return "The model called it: they came 1st.";
  const first = winner === null ? "" : ` ${view.winner(data.drivers[winner])}`;
  return `${view.happened(favourite)}${first}`;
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
      verdict(view, part.results[view.model]),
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
  askAbout(weekend.season, weekend.round, chosen.get("view"));
  const record = element(
    "details",
    { class: "card" },
    element("summary", {}, "How good is this model?"),
    ...view.record(data.record),
  );
  if (!part) {
    const why =
      chosen.get("view") === "race" && weekend.quali && waiting(weekend)
        ? "The race odds appear after qualifying, once the starting order is known."
        : "No prediction for this one.";
    answer.replaceChildren(element("p", { class: "notice" }, why), record);
    return;
  }
  const unofficial = element(
    "p",
    { class: "notice" },
    "The qualifying order here was worked out from lap times and is not yet official. " +
      "Later grid penalties are not included.",
  );
  answer.replaceChildren(
    ...(weekend.provisional ? [unofficial] : []),
    headline(view, part),
    card(
      "Every driver",
      element(
        "p",
        { class: "note" },
        part.results[view.model] === null
          ? "Listed in the order the model expects."
          : "Listed in the order the model expected. The highlighted row is who really came first.",
      ),
      element("div", { class: "scroll" }, standings(view, part)),
    ),
    record,
  );
}

const waiting = (weekend) =>
  [weekend.quali, weekend.race].some((part) => part && Object.values(part.results).includes(null));

// What the page says above the choices: the weekend in progress, or the next one.
function status() {
  const latest = data.weekends.at(-1);
  if (latest && waiting(latest)) {
    return `Now showing: ${latest.name} ${latest.season}, predicted before the result was known.`;
  }
  const { next } = data;
  if (!next) return "Every race so far is shown beside what really happened.";
  const when = next.qualifying
    ? `, with qualifying on ${new Date(next.qualifying).toLocaleDateString("en-GB", {
        day: "numeric",
        month: "long",
        year: "numeric",
      })}`
    : "";
  return (
    `Next race: ${next.name}${when}. Predictions appear after its first practice sessions. ` +
    "Until then, see how the computer did on past races."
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
  askAbout = askBox(document.querySelector("#ask"), data);
  form.addEventListener("change", (event) => {
    if (event.target.name === "season") fillRounds();
    show();
  });
  form.addEventListener("submit", (event) => event.preventDefault());
  document.querySelector("#status").textContent = status();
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
