// The assistant's guard, ready-made answers and server, with a stand-in for the language model.

import assert from "node:assert/strict";
import { test } from "node:test";

import { problem } from "../../site/js/ask/check.js";
import { factsText, sessionFacts } from "../../site/js/ask/facts.js";
import { readyAnswer, UNKNOWN } from "../../site/js/ask/template.js";
import { casesFor } from "../../worker/eval/cases.mjs";
import { mark } from "../../worker/eval/run.mjs";
import worker from "../../worker/src/index.js";

const driver = (id, chances, why) => ({ driver: id, chances, why });
const DATA = {
  drivers: { ann: "Ann Alpha", bob: "Bob Bravo", cat: "Cat Charlie" },
  teams: { red: "Redline", blue: "Bluewater" },
  record: { race: [{ season: 2025, races: 24, models: { "grid-ratings": { winnerRight: 13 } } }] },
  weekends: [
    {
      season: 2025,
      round: 2,
      name: "Test Grand Prix",
      quali: null,
      race: {
        entries: { ann: { team: "red" }, bob: { team: "blue" } },
        results: { "grid-ratings": { winner: "bob", favourite: 3 } },
        predictions: {
          "grid-ratings": [
            driver("ann", [0.43, 0.8, 0.95], [2, 1, 0, -1]),
            driver("bob", [0.21, 0.6, 0.9], [1, 0, 0, 0]),
          ],
        },
      },
    },
  ],
};
const EVERYONE = { drivers: Object.values(DATA.drivers), teams: Object.values(DATA.teams) };
const facts = sessionFacts(DATA, 2025, 2, "race");
const check = (answer) => problem(answer, facts, factsText(facts), EVERYONE);

test("a faithful answer passes", () => {
  assert.equal(check("Ann Alpha is favourite with a 43% chance. Her car is Redline."), null);
  assert.equal(check("Alpha has a 43% chance of winning, and Bravo 21%."), null);
});

test("invented or misplaced facts are caught", () => {
  for (const answer of [
    "Ann Alpha has a 44% chance.",
    "Bob Bravo has a 43% chance.",
    "Bravo is next. They have a 43% chance.",
    "Cat Charlie is favourite.",
    "Alpha has a fifty percent chance.",
    "Alpha wins half the time.",
    "You should bet on Alpha.",
    "See https://example.com for more.",
    "<img src=x>",
    "Alpha lapped in 1:31.204.",
    "",
    "a".repeat(700),
  ]) {
    assert.notEqual(check(answer), null, answer);
  }
});

test("ready-made answers use only the facts", () => {
  assert.match(readyAnswer("Why is Alpha favourite?", facts), /43% for winning.*Why: starting position helps a lot/);
  assert.match(readyAnswer("How often is it right?", facts), /13 of 24/);
  assert.match(readyAnswer("Who won?", facts), /Bob Bravo won the race/);
  assert.equal(readyAnswer("What is the capital of France?", facts), UNKNOWN);
});

test("the facts hold no unknown session", () => {
  assert.equal(sessionFacts(DATA, 2025, 2, "quali"), null);
  assert.equal(sessionFacts(DATA, 2025, 2, "constructor"), null);
});

const SITE = "https://site.example";
const env = (run, more = {}) => ({
  SITE_ORIGIN: SITE,
  DATA_URL: "https://data.example/p.json",
  MODEL: "test-model",
  AI: { run },
  ...more,
});
const says = (value) => async () => ({ choices: [{ message: { content: JSON.stringify(value) } }] });
const QUESTION = { question: "Who is favourite?", season: 2025, round: 2, view: "race" };

async function post(environment, body = QUESTION, headers = {}) {
  globalThis.fetch = async () => Response.json(DATA);
  const request = new Request("https://ask.example/ask", {
    method: "POST",
    headers: { Origin: SITE, "Content-Type": "application/json", ...headers },
    body: typeof body === "string" ? body : JSON.stringify(body),
  });
  const reply = await worker.fetch(request, environment);
  return [reply.status, await reply.json()];
}

test("the server returns a checked answer and nothing else", async () => {
  const good = says({ known: true, answer: "Ann Alpha, at 43%." });
  assert.deepEqual(await post(env(good)), [200, { status: "answered", answer: "Ann Alpha, at 43%." }]);
  const invented = says({ known: true, answer: "Ann Alpha, at 99%." });
  assert.deepEqual(await post(env(invented)), [200, { status: "rejected" }]);
  const dunno = says({ known: false, answer: "Paris" });
  assert.deepEqual(await post(env(dunno)), [200, { status: "unknown" }]);
  const garbage = async () => ({ response: "not json" });
  assert.deepEqual(await post(env(garbage)), [200, { status: "rejected" }]);
});

test("a used-up allowance is reported", async () => {
  const spent = async () => {
    throw new Error("4006: you have used up your daily free allocation of 10,000 neurons");
  };
  assert.deepEqual(await post(env(spent)), [200, { status: "limit" }]);
});

test("bad requests never reach the model", async () => {
  const never = env(() => assert.fail("model called"));
  assert.equal((await post(never, QUESTION, { Origin: "https://elsewhere.example" }))[0], 403);
  assert.equal((await post(never, "not json"))[0], 400);
  assert.equal((await post(never, { ...QUESTION, question: "x".repeat(201) }))[0], 400);
  assert.equal((await post(never, { ...QUESTION, view: "__proto__" }))[0], 400);
  assert.equal((await post(never, { ...QUESTION, pad: "x".repeat(3000) }))[0], 400);
  const busy = env(never.AI.run, { LIMITER: { limit: async () => ({ success: false }) } });
  assert.equal((await post(busy))[0], 429);
});

test("the accuracy test marks refusals and answers", () => {
  const cases = casesFor(DATA, { season: 2025, round: 2 }, "race");
  const [favourite] = cases;
  assert.ok(mark(favourite, { status: "answered", answer: "Alpha." }, DATA));
  assert.ok(!mark(favourite, { status: "answered", answer: "Bravo." }, DATA));
  assert.ok(mark(cases.at(-1), { status: "unknown" }, DATA));
  assert.ok(!mark(cases.at(-1), { status: "answered", answer: "Alpha." }, DATA));
});
