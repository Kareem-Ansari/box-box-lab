// The question box on the predictions page.

import { element } from "../dom.js";
import { ENDPOINT } from "./config.js";
import { sessionFacts } from "./facts.js";
import { readyAnswer, UNKNOWN } from "./template.js";

const WHY_NOT = {
  rejected: "The AI's answer failed our fact check, so here is a ready-made one.",
  limit: "The AI has used up today's free allowance, so here is a ready-made answer.",
  slow: "Too many questions at once. Wait a minute for the AI. Here is a ready-made answer.",
  error: "The AI could not be reached, so here is a ready-made answer.",
};

async function askWorker(body) {
  try {
    const reply = await fetch(`${ENDPOINT}/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(25_000),
    });
    return await reply.json();
  } catch {
    return { status: "error" };
  }
}

// What to show for one reply from the Worker: the answer and where it came from.
function shown(reply, question, facts) {
  if (reply.status === "answered" && typeof reply.answer === "string") {
    return [reply.answer, "Written by AI. Its names and numbers were checked against the model's."];
  }
  if (reply.status === "unknown") return [UNKNOWN, ""];
  return [readyAnswer(question, facts), WHY_NOT[reply.status] ?? WHY_NOT.error];
}

function suggestions(facts) {
  const [first, second] = facts.drivers;
  return [
    `Why is ${first.name} the favourite?`,
    ...(second ? [`What are ${second.name}'s chances?`] : []),
    "How often is this model right?",
  ];
}

// Adds the box to `parent` and returns a function to call when the session shown changes.
export function askBox(parent, data) {
  if (!ENDPOINT) return () => {};
  const input = element("input", {
    type: "text",
    name: "question",
    required: "",
    minlength: "3",
    maxlength: "200",
    autocomplete: "off",
    "aria-label": "Your question about this prediction",
    placeholder: "Ask about this prediction",
  });
  const button = element("button", { type: "submit" }, "Ask");
  const form = element("form", { class: "ask-form" }, input, button);
  const chips = element("div", { class: "ask-chips" });
  const answer = element("div", { class: "ask-answer", "aria-live": "polite" });
  parent.append(
    element("h2", {}, "Ask Box Box Lab"),
    chips,
    form,
    answer,
    element(
      "p",
      { class: "note" },
      "Questions are sent to Cloudflare to be answered and are not saved by us. " +
        "Please leave out personal details. ",
      element("a", { href: "terms.html" }, "Privacy"),
    ),
  );

  let session;
  let asked = 0; // a reply to an older question or session is dropped

  async function ask(question) {
    const facts = sessionFacts(data, session.season, session.round, session.view);
    const mine = ++asked;
    button.disabled = true;
    answer.replaceChildren(element("p", { class: "status" }, "Thinking…"));
    const reply = await askWorker({ question, ...session });
    if (mine !== asked) return;
    const [text, source] = shown(reply, question, facts);
    answer.replaceChildren(element("p", {}, text), element("p", { class: "note" }, source));
    button.disabled = false;
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    ask(input.value.trim());
  });

  return (season, round, view) => {
    session = { season, round, view };
    asked += 1;
    button.disabled = false;
    input.value = "";
    answer.replaceChildren();
    const facts = sessionFacts(data, season, round, view);
    parent.hidden = !facts;
    if (!facts) return;
    chips.replaceChildren(
      ...suggestions(facts).map((text) => {
        const chip = element("button", { type: "button" }, text);
        chip.addEventListener("click", () => {
          input.value = text;
          ask(text);
        });
        return chip;
      }),
    );
  };
}
