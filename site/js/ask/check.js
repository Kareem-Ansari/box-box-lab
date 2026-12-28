// The guard between the language model and the visitor. An answer is shown only if every
// number and name in it can be traced to the facts. It cannot judge the reasoning; the
// accuracy test in worker/eval/ is for that.

export const MAX_ANSWER = 600;

const BANNED = [
  [/https?:|www\.|<[a-z/!]/i, "link or markup"],
  [/\b(bet|bets|betting|wager|bookmaker|gamble|gambling)\b/i, "betting"],
  [/\d:\d\d|\d\.\d{3}\b/, "lap time"],
  // Percentages written as words would slip past the number check.
  [/(?<![\d%] ?)\b(percent|per cent)\b|\b(half|third|quarter|twice|double|triple)\b/i, "worded number"],
];

const plain = (text) => text.normalize("NFD").replace(/\p{Diacritic}/gu, "");
const escape = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const mentions = (text, name) => new RegExp(`(?<![\\p{L}])${escape(name)}(?![\\p{L}])`, "iu").test(text);

// "George Russell" may be written as "Russell". "Carlos Sainz Jr." as "Sainz".
export function shortName(name) {
  const words = plain(name).split(" ").filter((w) => !/^jr\.?$/i.test(w));
  return words.length > 1 ? words.slice(1).join(" ") : words[0];
}

export function namedDrivers(text, drivers) {
  const flat = plain(text);
  return drivers.filter((d) => mentions(flat, plain(d.name)) || mentions(flat, shortName(d.name)));
}

const numbers = (text) => text.match(/\d+(\.\d+)?/g) ?? [];
const percentages = (text) =>
  (text.match(/[<>]?\d+(\.\d+)? ?(%|percent|per cent)/gi) ?? []).map((p) =>
    p.replace(/ ?(percent|per cent)/i, "%").replace(" ", ""),
  );

// Why the answer may not be shown, or null if it may. `everyone` lists every driver and team
// the data knows, so that someone who is not in this session is noticed.
export function problem(answer, facts, factsAsText, everyone) {
  if (typeof answer !== "string" || !answer.trim()) return "empty";
  if (answer.length > MAX_ANSWER) return "too long";
  for (const [pattern, reason] of BANNED) if (pattern.test(answer)) return reason;

  const here = new Set([...facts.drivers.map((d) => d.name), ...facts.drivers.map((d) => d.team)]);
  const flat = plain(answer);
  for (const name of everyone.drivers) {
    if (!here.has(name) && (mentions(flat, plain(name)) || mentions(flat, shortName(name)))) {
      return "driver not in this session";
    }
  }
  for (const name of everyone.teams) {
    if (!here.has(name) && mentions(flat, plain(name))) return "team not in this session";
  }

  const known = new Set(numbers(factsAsText));
  if (numbers(answer).some((n) => !known.has(n))) return "unknown number";

  // Agreeing that someone else is the favourite, as a leading question invites.
  const [, ...others] = facts.drivers;
  const crowned = (d) =>
    [plain(d.name), shortName(d.name)].some((name) =>
      new RegExp(`(?<![\\p{L}])${escape(name)} is (a |the )?favou?rite`, "iu").test(flat),
    );
  if (others.some(crowned)) return "wrong favourite";

  // A percentage must belong to a driver named in its sentence, or the last one named.
  let subjects = facts.drivers.slice(0, 1);
  for (const sentence of answer.split(/(?<=[.!?])\s+/)) {
    const named = namedDrivers(sentence, facts.drivers);
    if (named.length) subjects = named;
    const theirs = new Set(subjects.flatMap((d) => d.chances));
    if (percentages(sentence).some((p) => !theirs.has(p))) return "number given to the wrong driver";
  }
  return null;
}
