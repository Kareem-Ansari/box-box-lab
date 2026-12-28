// The predictions page: pick a weekend and a model, see what it predicted and what happened.

import { askBox } from "./ask/box.js";
import { element, card, shape } from "./dom.js";
import { MODELS, modelTag } from "./models.js";
import { qualiTables, raceTables } from "./record.js";

const form = document.querySelector("#inputs");
const answer = document.querySelector("#answer");
const problem = document.querySelector("#problem");
let data;
let askAbout;

const VIEWS = {
  quali: {
    // The first choice is the model in use; the others are there to compare it with.
    choices: [
      {
        id: "practice-form",
        label: "Ours",
        about:
          "Adds up four things: how fast the driver and team were in this weekend's practice, " +
          "and how they have qualified lately.",
      },
      {
        id: "recent-form",
        label: "Past form only",
        about: "Ignores this weekend. Looks only at how driver and team qualified lately.",
      },
      {
        id: "last-practice",
        label: "Last practice",
        about: "The simplest guess: whoever was quickest in the last practice will be again.",
      },
    ],
    title: "Favourite to be fastest (pole position)",
    when: "Predicted after practice, before qualifying.",
    columns: ["Pole", "Top 3", "Top 10"],
    detail: (entry) => (entry.practice ? "" : "no practice lap, judged on past races"),
    happened: (place) => `Actually qualified ${ordinal(place)}.`,
    winner: (name) => `Pole went to ${name}.`,
    record: (record, model) => [
      element(
        "p",
        {},
        "Compare the first row with the two simple guesses under it. The model is usually " +
          "ahead, but picking the very fastest driver is hard: often several are level.",
      ),
      ...qualiTables(record.quali, model),
      element(
        "p",
        { class: "note" },
        `Seasons before ${firstUnseen(record)} helped decide what the model looks at, ` +
          "so their numbers flatter it.",
      ),
    ],
  },
  race: {
    choices: [
      {
        id: "grid-ratings",
        label: "Ours",
        about:
          "Starts from the starting order, then adjusts for how well driver and car have done " +
          "lately and how often the car breaks down.",
      },
      {
        id: "forest-blend",
        label: "Blend",
        about:
          "The average of two models that also see qualifying times, race speed and practice. " +
          "It came closest to replacing ours.",
      },
      {
        id: "random-forest",
        label: "Random forest",
        about:
          "Hundreds of yes-or-no decision trees, each voting. It sees what ours sees, plus " +
          "qualifying times, race speed and practice.",
      },
      {
        id: "grid-only",
        label: "Start position",
        about: "The simplest guess: it looks only at where each driver starts.",
      },
    ],
    title: "Favourite to win",
    when: "Predicted after qualifying, once the starting order was known.",
    columns: ["Win", "Podium", "Points"],
    detail: () => "",
    happened: (place) =>
      place === null ? "Did not finish the race." : `Actually finished ${ordinal(place)}.`,
    winner: (name) => `${name} won.`,
    record: (record, model) => [
      element(
        "p",
        {},
        "Starting at the front matters so much that guessing from the start order alone is " +
          "hard to beat. Our model does not clearly beat it at naming the winner. Its podium " +
          "and points percentages are measurably better. The blend did better on 2025–26 " +
          "podium and points but not clearly on 2020–24, so it is not the one in use.",
      ),
      ...raceTables(record.race, model),
    ],
  },
};

// The model picked for each view. Kept when the weekend changes.
const picked = { quali: VIEWS.quali.choices[0].id, race: VIEWS.race.choices[0].id };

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

// "about 1 in 5" for long shots, "about 7 in 10" otherwise: "1 in 1" would read as certain.
function inWords(share) {
  if (share < 0.35) return `about 1 in ${Math.round(1 / Math.max(share, 0.01))}`;
  return `about ${Math.min(9, Math.round(share * 10))} in 10`;
}

// `ours` is the chance from the model in use, shown when another model is picked.
function chanceCell(share, ours) {
  const bar = shape("svg", { viewBox: "0 0 100 4", preserveAspectRatio: "none", "aria-hidden": "true" });
  bar.append(
    shape("rect", { class: "track-line", width: 100, height: 4 }),
    shape("rect", { class: "bar likely", width: 100 * share, height: 4 }),
  );
  const cell = element("td", { class: "chance" }, short(share), bar);
  if (ours !== undefined) {
    const far = Math.abs(share - ours) >= 0.1;
    cell.append(element("span", { class: far ? "under far" : "under" }, `ours ${short(ours)}`));
  }
  return cell;
}

// Places above (▲) or below (▼) where the model in use has the driver.
function moved(places) {
  if (!places) return "";
  const [arrow, word] = places > 0 ? ["▲", "higher"] : ["▼", "lower"];
  const count = Math.abs(places);
  const label = `${count} ${count === 1 ? "place" : "places"} ${word} than our model`;
  return element("span", { class: "under", title: label, "aria-label": label }, `${arrow}${count}`);
}

function standings(view, part, model) {
  const headings = ["#", "Driver", ...view.columns].map((text) =>
    element("th", { scope: "col" }, text),
  );
  const inUse = view.choices[0].id;
  const ours = new Map(
    part.predictions[inUse].map(({ driver, chances }, i) => [driver, { chances, place: i }]),
  );
  const rows = part.predictions[model].map(({ driver, chances }, i) => {
    const entry = part.entries[driver];
    const under = [data.teams[entry.team], view.detail(entry)].filter(Boolean).join(" · ");
    const other = model === inUse ? null : ours.get(driver);
    return element(
      "tr",
      driver === part.results[model]?.winner ? { class: "first" } : {},
      element("td", {}, String(i + 1), other ? moved(other.place - i) : ""),
      element(
        "th",
        { scope: "row" },
        data.drivers[driver],
        element("span", { class: "under" }, under),
      ),
      ...chances.map((share, k) => chanceCell(share, other?.chances[k])),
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

function headline(view, part, model) {
  const [favourite] = part.predictions[model];
  const [share] = favourite.chances;
  const odds =
    share === undefined
      ? "This guess gives no chances, only an order. "
      : `${short(share)} chance, ${inWords(share)}. `;
  return card(
    view.title,
    element("p", { class: "headline" }, data.drivers[favourite.driver]),
    element("p", {}, odds, verdict(view, part.results[model])),
    element("p", { class: "note" }, view.when),
    modelTag(model),
  );
}

// Where a model's favourite really ended up, in a few words.
function came(result) {
  if (result === null) return "Not decided yet";
  if (result.favourite === null) return "Did not finish";
  return result.favourite === 1 ? "1st ✓" : ordinal(result.favourite);
}

// Every model's favourite for this one session, side by side.
function comparison(view, part, model) {
  const headings = ["Model", "Its favourite", "Chance", "Really came"].map((text) =>
    element("th", { scope: "col" }, text),
  );
  const rows = view.choices.map(({ id, label }) => {
    const [favourite] = part.predictions[id];
    const [share] = favourite.chances;
    return element(
      "tr",
      id === model ? { class: "picked" } : {},
      element("th", { scope: "row" }, label),
      element("td", {}, data.drivers[favourite.driver]),
      element("td", {}, share === undefined ? "–" : short(share)),
      element("td", {}, came(part.results[id])),
    );
  });
  return card(
    "Every model’s favourite",
    element(
      "div",
      { class: "scroll" },
      element(
        "table",
        { class: "record compare" },
        element("thead", {}, element("tr", {}, ...headings)),
        element("tbody", {}, ...rows),
      ),
    ),
    element(
      "p",
      { class: "note" },
      "One session proves little: a good model is often wrong. Season totals are below.",
    ),
  );
}

// The full order as the picked model sees it, or why only its first name is shown.
function everyDriver(view, part, model) {
  if (part.predictions[model].length === 1) {
    return card(
      "Every driver",
      element(
        "p",
        {},
        "Only the top pick is shown for this guess. It just copies an order that really " +
          "happened, and we do not republish those.",
      ),
    );
  }
  const notes = [
    part.results[model] === null
      ? "Listed in the order the model expects."
      : "Listed in the order the model expected. The highlighted row is who really came first.",
  ];
  if (model !== view.choices[0].id) {
    notes.push("Under each chance is what our model says. ▲ and ▼ show places moved against ours.");
  }
  return card(
    "Every driver",
    element("p", { class: "note" }, notes.join(" ")),
    element("div", { class: "scroll" }, standings(view, part, model)),
  );
}

// The model buttons for the view on show.
function fillModels(view, kind) {
  const buttons = view.choices.map(({ id, label }) => {
    const input = element("input", { type: "radio", name: "model", value: id });
    input.checked = id === picked[kind];
    return element("label", {}, input, element("span", {}, label));
  });
  const models = document.querySelector("#models");
  models.replaceChildren(models.querySelector("legend"), ...buttons);
}

function aboutModel(view, model) {
  const { about } = view.choices.find((choice) => choice.id === model);
  const inUse = model === view.choices[0].id ? " This is the model we use." : "";
  document.querySelector("#about-model").replaceChildren(
    `${MODELS[model].name}. ${about}${inUse} `,
    element("a", { href: `models.html#${model}` }, "How it works"),
  );
}

function show() {
  const chosen = new FormData(form);
  const kind = chosen.get("view");
  const view = VIEWS[kind];
  const model = picked[kind];
  aboutModel(view, model);
  const weekend = data.weekends.find(
    (w) => w.season === Number(chosen.get("season")) && w.round === Number(chosen.get("round")),
  );
  const part = weekend[kind];
  // The question box explains the model in use, so it is hidden beside any other.
  askAbout(weekend.season, weekend.round, model === view.choices[0].id ? kind : null);
  const record = element(
    "details",
    { class: "card" },
    element("summary", {}, "How good are these models?"),
    ...view.record(data.record, model),
  );
  if (!part) {
    const why =
      kind === "race" && weekend.quali && waiting(weekend)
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
    headline(view, part, model),
    comparison(view, part, model),
    everyDriver(view, part, model),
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
  fillModels(VIEWS.quali, "quali");
  askAbout = askBox(document.querySelector("#ask"), data);
  form.addEventListener("change", (event) => {
    const kind = new FormData(form).get("view");
    if (event.target.name === "season") fillRounds();
    if (event.target.name === "view") fillModels(VIEWS[kind], kind);
    if (event.target.name === "model") picked[kind] = event.target.value;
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
