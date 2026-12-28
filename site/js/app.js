// Reads the form, asks the worker for an answer and shows it.

import { COMPOUNDS } from "./strategy.js";
import { render } from "./view.js";

const PAUSE = 150; // milliseconds to wait while someone is still typing

const form = document.querySelector("#inputs");
const answer = document.querySelector("#answer");
const problem = document.querySelector("#problem");
let model;
let worker = null;
let timer;

function report(message) {
  problem.textContent = message;
  problem.hidden = !message;
}

// Keep the form consistent with the mode, the circuit and the stops made.
function tidy() {
  const data = new FormData(form);
  form.querySelector("#live").hidden = data.get("mode") !== "during";
  form.querySelector("#used").hidden = data.get("stops") === "0";
  form.elements.lap.max = model.circuits[data.get("circuit")].laps - 1;
}

function wholeNumber(data, name, low, high, label) {
  const text = data.get(name).trim();
  const value = Number(text);
  if (!text || !Number.isInteger(value) || value < low || value > high) {
    throw new Error(`${label} must be a whole number from ${low} to ${high}.`);
  }
  return value;
}

function gap(data, name) {
  const text = data.get(name).trim();
  const value = Number(text);
  if (!text || !Number.isFinite(value) || value < 0) {
    throw new Error("Gaps must be 0 or more seconds.");
  }
  return value;
}

// What to ask the model: one state per question.
function question() {
  const data = new FormData(form);
  const name = data.get("circuit");
  const start = { lap: 1, age: 1, used: [], stops: 0, track: "green" };
  if (data.get("mode") === "before") {
    return { name, gaps: null, states: COMPOUNDS.map((compound) => ({ ...start, compound })) };
  }
  const stops = Number(data.get("stops"));
  const used = stops ? data.getAll("used") : [];
  if (stops && !used.length) {
    throw new Error("Tick the tyres this car raced earlier today.");
  }
  const state = {
    compound: data.get("compound"),
    lap: wholeNumber(data, "lap", 1, model.circuits[name].laps - 1, "Lap now"),
    age: wholeNumber(data, "age", 1, 100, "Laps on these tyres"),
    used,
    stops,
    track: data.get("track"),
  };
  const gaps = { ahead: gap(data, "gapAhead"), behind: gap(data, "gapBehind") };
  return { name, gaps, states: [state] };
}

function stopWorker() {
  worker?.terminate();
  worker = null;
}

function fail(message) {
  stopWorker();
  report(message);
  answer.replaceChildren();
  answer.setAttribute("aria-busy", "false");
}

function calculate() {
  let asked;
  try {
    asked = question();
  } catch (error) {
    fail(error.message);
    return;
  }
  report("");
  stopWorker(); // any answer still being worked out is out of date
  worker = new Worker(new URL("worker.js", import.meta.url), { type: "module" });
  worker.onerror = () => fail("The model could not run in this browser.");
  worker.onmessage = ({ data }) => {
    if (data.error) {
      fail(data.error);
      return;
    }
    render(answer, model.circuits[asked.name], asked.states, data);
    answer.setAttribute("aria-busy", "false");
    stopWorker();
  };
  worker.postMessage({ model, ...asked });
}

function changed() {
  tidy();
  stopWorker();
  answer.setAttribute("aria-busy", "true");
  clearTimeout(timer);
  timer = setTimeout(calculate, PAUSE);
}

async function start() {
  const reply = await fetch(new URL("../data/model.json", import.meta.url));
  if (!reply.ok) throw new Error(`model file: status ${reply.status}`);
  model = await reply.json();

  const select = form.elements.circuit;
  for (const name of Object.keys(model.circuits)) select.add(new Option(name));
  if (!select.options.length) throw new Error("model file has no circuits");
  if (model.circuits["Bahrain Grand Prix"]) select.value = "Bahrain Grand Prix";

  form.addEventListener("input", changed);
  form.addEventListener("submit", (event) => event.preventDefault());
  for (const button of form.querySelectorAll("button[data-step]")) {
    button.addEventListener("click", () => {
      const input = form.elements[button.dataset.for];
      const next = (Math.trunc(Number(input.value)) || 0) + Number(button.dataset.step);
      input.value = Math.min(Math.max(next, Number(input.min)), Number(input.max));
      changed();
    });
  }
  tidy();
  calculate();
}

start().catch(() => {
  form.hidden = true;
  fail("The model could not be loaded. On your own computer, run: python -m boxbox web-export");
});
