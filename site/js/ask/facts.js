// What the assistant is allowed to know about one session: taken only from predictions.json.
// Used by the page and by the Worker, so neither touches the document.

import { MODELS } from "../models.js";

export const VIEWS = {
  quali: {
    model: "practice-form",
    session: "qualifying",
    outcomes: ["pole position (fastest in qualifying)", "a top 3 start", "a top 10 start"],
    factors: ["pace in this weekend's practice", "qualifying form at earlier races"],
  },
  race: {
    model: "grid-ratings",
    session: "race",
    outcomes: ["winning", "finishing on the podium (top 3)", "scoring points (top 10)"],
    factors: [
      "starting position",
      "the driver's recent results",
      "the car's recent results",
      "how reliable the car has been",
    ],
  },
};

export const LEVELS = {
  "-2": "counts heavily against",
  "-1": "counts against",
  0: "makes little difference",
  1: "helps",
  2: "helps a lot",
};

// Never "0%" or "100%" for something that could go either way. The same wording as the page.
export function percent(share) {
  if (share < 0.01) return "<1%";
  return share > 0.99 ? ">99%" : `${Math.round(share * 100)}%`;
}

// Everything about one session, or null if the data has no prediction for it.
export function sessionFacts(data, season, round, view) {
  const about = Object.hasOwn(VIEWS, view) ? VIEWS[view] : null;
  const weekend = data.weekends.find((w) => w.season === season && w.round === round);
  const part = weekend?.[view];
  if (!about || !part) return null;
  const drivers = part.predictions[about.model].map((entry, i) => ({
    rank: i + 1,
    name: data.drivers[entry.driver],
    team: data.teams[part.entries[entry.driver].team],
    chances: entry.chances.map(percent),
    why: entry.why ?? [],
    id: entry.driver,
  }));
  const result = part.results[about.model];
  return {
    view,
    title: `${weekend.name} ${season}`,
    about,
    model: MODELS[about.model],
    drivers,
    result: result && {
      winner: result.winner === null ? null : data.drivers[result.winner],
      favouritePlace: result.favourite,
    },
    record: data.record[view],
  };
}

function recordLines(facts) {
  return facts.record.map((season) => {
    const m = season.models[facts.about.model];
    return facts.view === "race"
      ? `${season.season}: the model's favourite won ${m.winnerRight} of ${season.races} races.`
      : `${season.season}: the model named the fastest driver ${m.poleRight} of ${season.sessions} times.`;
  });
}

function outcomeLine(facts) {
  const { result, drivers, view } = facts;
  if (!result) return "The result is not known yet.";
  const favourite = drivers[0].name;
  const won = view === "race" ? "won the race" : "was fastest in qualifying";
  const winner = result.winner ? `${result.winner} ${won}. ` : "";
  const place =
    result.favouritePlace === null
      ? `The favourite, ${favourite}, did not finish.`
      : `The favourite, ${favourite}, came in position ${result.favouritePlace}.`;
  return winner + place;
}

// The same facts as plain text, for the language model.
export function factsText(facts) {
  const { about } = facts;
  const lines = [
    `Session: the ${about.session} of the ${facts.title}.`,
    `Model: "${facts.model.name}", a ${facts.model.method}. It is our own estimate.`,
    "It ignores weather and anything that happens during the session.",
    `Chances given for each driver: ${about.outcomes.join("; ")}.`,
    `Factors the model uses: ${about.factors.join("; ")}.`,
    `The favourite is ${facts.drivers[0].name}. Second most likely: ${facts.drivers[1]?.name}. Third: ${facts.drivers[2]?.name}.`,
    "Drivers, favourite first:",
  ];
  for (const d of facts.drivers) {
    const chances = about.outcomes.map((o, i) => `${o} ${d.chances[i]}`).join(", ");
    const why = d.why.map((level, i) => `${about.factors[i]} ${LEVELS[level]}`).join(", ");
    lines.push(`${d.rank}. ${d.name} (${d.team}): ${chances}. Why: ${why}.`);
  }
  lines.push("What happened:", outcomeLine(facts), "How often the model was right:");
  lines.push(...recordLines(facts));
  return lines.join("\n");
}

export { outcomeLine, recordLines };
