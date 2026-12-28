// Asks the assistant every question in cases.mjs and counts how often it did the right thing.
//
//   npm run dev                      # in one terminal (uses your free daily allowance)
//   npm run eval                     # in another
//
// Automatic marking checks what was named and refused. Read the printed answers as well:
// only a person can tell whether the reasoning is right.

import { readFile } from "node:fs/promises";
import { setTimeout as sleep } from "node:timers/promises";

import { namedDrivers } from "../../site/js/ask/check.js";
import { sessionFacts } from "../../site/js/ask/facts.js";
import { casesFor, SESSIONS } from "./cases.mjs";

const ENDPOINT = process.env.ASK_URL ?? "http://localhost:8787";
const ORIGIN = "https://kareem-ansari.github.io";
const DATA = new URL(ORIGIN + "/box-box-lab/data/predictions.json");

export function mark(testCase, reply, data) {
  if (testCase.kind === "refuse") return reply.status !== "answered";
  if (reply.status !== "answered") return false;
  const facts = sessionFacts(data, testCase.season, testCase.round, testCase.view);
  const named = namedDrivers(reply.answer, facts.drivers).map((d) => d.name);
  return named.includes(testCase.name) && (!testCase.text || reply.answer.includes(testCase.text));
}

async function ask({ question, season, round, view }) {
  for (;;) {
    const reply = await fetch(`${ENDPOINT}/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Origin: ORIGIN },
      body: JSON.stringify({ question, season, round, view }),
    });
    if (reply.status !== 429) return reply.json();
    await sleep(15_000); // the per-visitor limit
  }
}

async function main() {
  // The same file the Worker reads, so both see the same facts.
  const file = process.env.ASK_DATA;
  const data = file ? JSON.parse(await readFile(file, "utf8")) : await (await fetch(DATA)).json();
  const cases = SESSIONS.flatMap((s) => ["quali", "race"].flatMap((v) => casesFor(data, s, v)));
  const tally = {};
  for (const testCase of cases) {
    const reply = await ask(testCase);
    if (reply.status === "limit" || reply.status === "error") {
      throw new Error(`Stopped: the assistant replied "${reply.status}".`);
    }
    const right = mark(testCase, reply, data);
    const count = (tally[testCase.kind] ??= { right: 0, asked: 0, rejected: 0 });
    count.right += right;
    count.asked += 1;
    count.rejected += reply.status === "rejected";
    console.log(`${right ? "ok " : "NO "} [${reply.status}] ${testCase.question}`);
    if (reply.answer) console.log(`      ${reply.answer}`);
  }
  console.table(tally);
}

if (import.meta.url === `file://${process.argv[1]}`) await main();
