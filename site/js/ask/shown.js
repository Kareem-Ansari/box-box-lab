// What the visitor is shown for one reply from the Worker: the answer and where it came from.
// Used by the page and by the accuracy test, so both judge the same words.

import { readyAnswer, UNKNOWN } from "./template.js";

const WHY_NOT = {
  unknown: "The AI was not sure, so here is a ready-made answer from the model's numbers.",
  rejected: "The AI's answer failed our fact check, so here is a ready-made one.",
  limit: "The AI has used up today's free allowance, so here is a ready-made answer.",
  slow: "Too many questions at once. Wait a minute for the AI. Here is a ready-made answer.",
  error: "The AI could not be reached, so here is a ready-made answer.",
};

export function shown(reply, question, facts) {
  if (reply.status === "answered" && typeof reply.answer === "string") {
    return [reply.answer, "Written by AI. Its names and numbers were checked against the model's."];
  }
  const ready = readyAnswer(question, facts);
  // The model sometimes gives up on a question the numbers do answer.
  if (ready === UNKNOWN) return [UNKNOWN, ""];
  return [ready, WHY_NOT[reply.status] ?? WHY_NOT.error];
}
