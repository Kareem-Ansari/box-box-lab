// The assistant's server: a Cloudflare Worker on the free plan.
//
// POST /ask {"question", "season", "round", "view"} -> {"status", "answer"?}
//
// The browser sends only the question and which session it is about. The facts are fetched
// here from the published site, so a visitor cannot feed the model their own. Nothing is
// stored or logged.

import { problem } from "../../site/js/ask/check.js";
import { factsText, sessionFacts } from "../../site/js/ask/facts.js";
import { messages, parseReply, SCHEMA } from "./prompt.js";

export const MAX_QUESTION = 200;
const MAX_BODY = 2000;
const DATA_FOR = 5 * 60 * 1000;
const MODEL_TIMEOUT = 20_000;

let cache = { url: "", at: 0, data: null };

async function siteData(env) {
  if (cache.url !== env.DATA_URL || Date.now() - cache.at > DATA_FOR) {
    const reply = await fetch(env.DATA_URL, { signal: AbortSignal.timeout(5000) });
    if (!reply.ok) throw new Error("site data unavailable");
    cache = { url: env.DATA_URL, at: Date.now(), data: await reply.json() };
  }
  return cache.data;
}

// The request body, or null if it is too large or not the expected shape.
async function readQuestion(request) {
  if (!request.headers.get("content-type")?.startsWith("application/json")) return null;
  const reader = request.body?.getReader();
  if (!reader) return null;
  const decoder = new TextDecoder();
  let text = "";
  let size = 0;
  for (let part = await reader.read(); !part.done; part = await reader.read()) {
    size += part.value.byteLength;
    if (size > MAX_BODY) {
      await reader.cancel();
      return null;
    }
    text += decoder.decode(part.value, { stream: true });
  }
  let body;
  try {
    body = JSON.parse(text);
  } catch {
    return null;
  }
  const { question, season, round, view } = body ?? {};
  const fine =
    typeof question === "string" &&
    question.trim().length >= 3 &&
    question.length <= MAX_QUESTION &&
    Number.isInteger(season) &&
    Number.isInteger(round) &&
    (view === "quali" || view === "race");
  return fine ? { question: question.trim(), season, round, view } : null;
}

// "answered", "unknown" (not in the data), "rejected" (failed the check),
// "limit" (free allowance used up) or "error".
export async function answer(asked, env) {
  const data = await siteData(env);
  const facts = sessionFacts(data, asked.season, asked.round, asked.view);
  if (!facts) return { status: "unknown" };
  const text = factsText(facts);

  let output;
  try {
    output = await env.AI.run(
      env.MODEL,
      {
        messages: messages(text, asked.question),
        response_format: { type: "json_schema", json_schema: SCHEMA },
        chat_template_kwargs: { enable_thinking: false },
        max_completion_tokens: 300,
        temperature: 0.2,
      },
      { signal: AbortSignal.timeout(MODEL_TIMEOUT) },
    );
  } catch (error) {
    // Cloudflare's message for a used-up free allowance names the neurons.
    return { status: /neuron|daily|allocation|4006/i.test(String(error)) ? "limit" : "error" };
  }

  const reply = parseReply(output);
  if (!reply) return { status: "rejected" };
  if (!reply.known) return { status: "unknown" };
  const everyone = { drivers: Object.values(data.drivers), teams: Object.values(data.teams) };
  if (problem(reply.answer, facts, text, everyone)) return { status: "rejected" };
  return { status: "answered", answer: reply.answer.trim() };
}

export default {
  async fetch(request, env) {
    const headers = {
      "Access-Control-Allow-Origin": env.SITE_ORIGIN,
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
      Vary: "Origin",
    };
    const reply = (status, body) => Response.json(body, { status, headers });

    if (new URL(request.url).pathname !== "/ask") return reply(404, { status: "error" });
    // Browsers on other sites are turned away. Scripts can forge this, hence the limits.
    if (request.headers.get("Origin") !== env.SITE_ORIGIN) return reply(403, { status: "error" });
    if (request.method === "OPTIONS") {
      return new Response(null, {
        status: 204,
        headers: {
          ...headers,
          "Access-Control-Allow-Methods": "POST",
          "Access-Control-Allow-Headers": "Content-Type",
          "Access-Control-Max-Age": "86400",
        },
      });
    }
    if (request.method !== "POST") return reply(405, { status: "error" });

    const visitor = request.headers.get("CF-Connecting-IP") ?? "unknown";
    if (env.LIMITER && !(await env.LIMITER.limit({ key: visitor })).success) {
      return reply(429, { status: "slow" });
    }
    const asked = await readQuestion(request);
    if (!asked) return reply(400, { status: "error" });
    try {
      return reply(200, await answer(asked, env));
    } catch {
      return reply(502, { status: "error" });
    }
  },
};
