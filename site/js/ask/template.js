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
  const parts = driver.why.map((level, i) => `${facts.about.factors[i]} ${LEVELS[level]}`);
  return parts.length ? ` Why: ${parts.join("; ")}.` : "";
}

export function readyAnswer(question, facts) {
  const [favourite] = facts.drivers;
  const [driver] = namedDrivers(question, facts.drivers);
  if (/\b(accurate|accuracy|how good|how often|trust|reliable is)\b/i.test(question)) {
    return recordLines(facts).join(" ");
  }
  if (/\b(happened|actually|result|did win|who won)\b/i.test(question)) return outcomeLine(facts);
  if (driver) return chances(facts, driver) + reasons(facts, driver);
  if (/\b(favou?rite|who will|who is going|most likely|predict\w*)\b/i.test(question)) {
    return chances(facts, favourite) + reasons(facts, favourite);
  }
  return UNKNOWN;
}
