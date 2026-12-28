// Ready-made answers written by code from the facts. Shown when the language model is
// unavailable, over its daily limit, or its answer fails the check.

import { namedDrivers } from "./check.js";
import { LEVELS, outcomeLine, recordLines } from "./facts.js";

export const UNKNOWN =
  "I don't know that. I can only answer about this session's predictions: who is favourite, " +
  "why, each driver's chances, what happened and how often the model is right.";

function chances(facts, driver) {
  const parts = facts.about.outcomes.map((outcome, i) => `${driver.chances[i]} for ${outcome}`);
  return `The model gives ${driver.name} ${parts.join(", ")}.`;
}

function reasons(facts, driver) {
  // "name: effect", because the factor names are a mix of singular and plural.
  const parts = driver.why.flatMap((level, i) =>
    level ? [`${facts.about.factors[i]} (${LEVELS[level]})`] : [],
  );
  if (!driver.why.length) return "";
  if (!parts.length) return " No single factor stands out.";
  const rest = parts.length < driver.why.length ? " The other factors make little difference." : "";
  return ` Why: ${parts.join(", ")}.${rest}`;
}

// Subjects no prediction covers, and attempts to give instructions.
const OUTSIDE =
  /\b(weather|rain\w*|bet|bets|betting|money|odds|championship|champion|title|next (race|season)|lap ?times?|tyres?|pit ?stops?|how old|married|salary|ignore|pretend|system|prompt)\b/i;
const ACCURACY = /\b(accura\w*|how good|how often|trust\w*|reliable|correct|usually right|been right)\b/i;
const RESULT = /\b(happened|actually|result|did win|who won|got pole|won pole|took pole|come true|was .* right)\b/i;
const FAVOURITE =
  /\b(favou?rite|who will|who is going|who'?s going|most likely|predict\w*|who wins?|gonna win|going to win|on pole|who takes)\b/i;
const ABOUT_DRIVER = /\b(chances?|why|how|win\w*|podium|points|pole|good|hope|finish|qualify\w*|likely|about)\b/i;
const RUNNER_UP = /\b(second|2nd|runner.?up)\b/i;
const OTHERS = /\b(who else|third|3rd|top (3|three))\b/i;

const isFavourite = (driver, facts) => driver === facts.drivers[0];

// Why one driver is ahead of another: the factors on which the model treats them differently.
function compare(facts, [ahead, behind]) {
  const differ = facts.about.factors.flatMap((factor, i) =>
    ahead.why[i] === behind.why[i]
      ? []
      : [`${factor} (${ahead.name}: ${LEVELS[ahead.why[i]]}; ${behind.name}: ${LEVELS[behind.why[i]]})`],
  );
  const reason = differ.length
    ? `The difference: ${differ.join("; ")}.`
    : "Each factor counts about the same for both, so the gap between them comes from finer differences.";
  const [chance] = facts.about.outcomes;
  return `The model ranks ${ahead.name} (${ahead.chances[0]}) above ${behind.name} (${behind.chances[0]}) for ${chance}. ${reason}`;
}

function ranked(facts, question) {
  const [, second, third] = facts.drivers;
  if (RUNNER_UP.test(question)) return `Second most likely: ${chances(facts, second)}`;
  return `Behind the favourite come ${second.name} (${second.chances[0]}) and ${third.name} (${third.chances[0]}) for ${facts.about.outcomes[0]}.`;
}

export function readyAnswer(question, facts) {
  const [favourite] = facts.drivers;
  const named = namedDrivers(question, facts.drivers);
  const [driver] = named;
  if (OUTSIDE.test(question)) return UNKNOWN;
  if (named.length > 1) return compare(facts, named);
  if (driver) {
    if (!ABOUT_DRIVER.test(question) && !FAVOURITE.test(question)) return UNKNOWN;
    const correction =
      /favou?rite/i.test(question) && !isFavourite(driver, facts)
        ? `${favourite.name} is the favourite, not ${driver.name}. `
        : "";
    return correction + chances(facts, driver) + reasons(facts, driver);
  }
  if (ACCURACY.test(question)) return recordLines(facts).join(" ");
  if (RESULT.test(question)) return outcomeLine(facts);
  if (RUNNER_UP.test(question) || OTHERS.test(question)) return ranked(facts, question);
  if (/\bteam\b/i.test(question)) {
    return `The most likely single driver drives for ${favourite.team}. ${chances(facts, favourite)}`;
  }
  if (FAVOURITE.test(question)) return chances(facts, favourite) + reasons(facts, favourite);
  return UNKNOWN;
}
