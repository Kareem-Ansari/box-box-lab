// The guard between the language model and the visitor. An answer is shown only if every
// number and capitalised name in it can be traced to the facts. It cannot judge the
// reasoning; the accuracy test in worker/eval/ is for that.

export const MAX_ANSWER = 600;

const BANNED = [
  [/https?:|www\.|<[a-z/!]/i, "link or markup"],
  [/\b(bet|bets|betting|wager|bookmaker|gamble|gambling)\b/i, "betting"],
  [/\d:\d\d|\d\.\d{3}\b/, "lap time"],
  // Percentages written as words would slip past the number check.
  [/(?<![\d%] ?)\b(percent|per cent)\b|\b(half|third|quarter|twice|double|triple)\b/i, "worded number"],
];

// Ordinary English that may start a sentence. Any other capitalised word has to be in the
// facts, so a name nobody has heard of is refused. A word missing here only costs a
// ready-made answer in place of the model's, so keep names out of this list.
const ORDINARY = new Set(
  `a about above according across actually additionally after again against ahead all almost
  alone also although altogether among an and another any are area around as at based be
  because been before behind being below best better between both but by can chance chances
  clearly close compared consequently currently despite did do does doesn don driver drivers
  during each either even every factor factors favourite few finally finishing first following
  for form from further furthermore given good great had has have having he her here hers him
  his how however i if in indeed instead into is isn it its just key last lastly least less
  like likely looking looks main many mainly meanwhile model models more moreover most mostly
  much my neither nevertheless next no nobody none nor not now of on once one only or other
  others our out over overall pace past points pole podium position practice predicted
  predictions qualifying race rather recent regarding second she short similarly simply since
  so some starting still strong stronger strongest such sure team teams than thanks that the
  their them then there therefore these they this those though three through thus to today
  together top two ultimately under unfortunately unlike until up use very was we weather
  well were what when where whereas whether which while who why will winning with within
  without won yeah yep nope yes yet okay ok sorry ai formula you your`.split(/\s+/),
);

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

// Whether the answer has a capitalised name that the facts do not: a word found neither in
// them nor in ordinary English, or one driver's first name with someone else's surname.
function inventedName(answer, facts, factsAsText) {
  const flat = plain(answer);
  const known = new Set(plain(factsAsText).toLowerCase().match(/\p{L}+/gu));
  const capitalised = flat.match(/(?<!\p{L})\p{Lu}\p{L}*/gu) ?? [];
  if (capitalised.some((w) => !known.has(w.toLowerCase()) && !ORDINARY.has(w.toLowerCase()))) {
    return true;
  }
  return facts.drivers.some((d) => {
    const [first, surname] = [plain(d.name).split(" ")[0], shortName(d.name).split(" ")[0]];
    const pairs = flat.matchAll(new RegExp(`(?<!\\p{L})${escape(first)} +(\\p{Lu}\\p{L}*)`, "gu"));
    // Several drivers can share a first name, so any of their surnames will do.
    const theirs = facts.drivers
      .filter((o) => plain(o.name).split(" ")[0] === first)
      .map((o) => shortName(o.name).split(/[ -]/)[0]);
    return surname !== first && [...pairs].some(([, next]) => !theirs.includes(next));
  });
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

  if (inventedName(answer, facts, factsAsText)) return "unknown name";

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
