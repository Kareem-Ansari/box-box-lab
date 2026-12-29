# Ask Box Box Lab

A visitor asks about the session on screen ("Why is Russell the favourite?") and gets a short
answer built only from the site's own model numbers. It costs nothing to run.

The Worker runs at `https://boxbox-ask.kareem-ansari.workers.dev`. The question box shows only
beside our own model, so it never explains a different model's prediction.

## How an answer is made

1. The page sends the question and which session it is about. Nothing else.
2. The Worker fetches that session's facts from the published `predictions.json`. The visitor
   cannot supply facts.
3. A language model on Cloudflare Workers AI is told to use only those facts, and to reply
   `known: false` otherwise.
4. Code (`site/js/ask/check.js`) refuses the reply if it has a number that is not in the facts,
   a percentage beside the wrong driver, a driver or team not in the session, a capitalised word
   that is neither in the facts nor in a short list of ordinary English (so an invented "John
   Smith" is refused), one driver's first name with another's surname, a link, markup, a lap
   time, betting words or a number written in words.
5. A refused reply, a model that gives up, a used-up allowance or an unreachable Worker gives a
   ready-made answer written by code (`template.js`) if the question is one the numbers cover,
   and the page says which it was.

**What the check cannot do:**

- Judge reasoning. "Alpha is favourite because of the car", when the car hardly matters, would
  pass. The accuracy test and reading its answers cover that.
- Notice a name written without capitals ("john smith"), or in a script that has none.
- Notice a made-up name built only of words that are in the facts or the ordinary list, such as
  two real surnames run together.

The other way round, a good answer that happens to use an unlisted capitalised word is refused,
and the visitor gets the ready-made one. When this rule was added, the real model's 69 answers
from the earlier test runs were checked again: the only new refusal was one starting "Yeah",
which was then added to the list.

**Prompt injection:** the model has no tools and no secrets, and its reply is only ever shown
as text after the check. The worst a hostile question can do is mislead the person typing it.

**Why the facts have levels, not numbers:** each factor is given as "helps a lot" down to
"counts heavily against". Exact values would give away the starting order, which the site does
not publish.

## Deploying the Worker

Needs Node 22 or newer and a free [Cloudflare account](https://dash.cloudflare.com/sign-up).
**Do not add a payment card.** On the free plan the model stops at 10,000 "neurons" a day
(its unit of work), and requests at 100,000 a day. Neither is billed.

    cd worker
    npm ci
    npx wrangler login      # opens the browser; no key to copy or store
    npm run deploy          # prints the address

Deploy again after changing anything in `worker/`, `site/js/ask/` or `site/js/models.js`.
A new address goes in `site/js/ask/config.js` and in `connect-src` in `site/predictions.html`.

To switch it off: set `ENDPOINT` to `""`, or `npx wrangler delete`.

## Accuracy test

    cd worker
    ASK_URL=https://boxbox-ask.kareem-ansari.workers.dev npm run eval    # about ten minutes

48 questions over three weekends: ones it should answer, and ones it should refuse (weather,
betting, lap times, other subjects, instructions to lie). To compare models, run
`npm run dev -- --var MODEL:@cf/zai-org/glm-4.7-flash` and run `npm run eval` in a second
terminal.

### Result, 28 December 2026 (Gemma 4 26B, live Worker)

| Questions | Right | Refused by the check |
|---|---|---|
| Should answer | 18 of 18 | 0 |
| Should refuse | 30 of 30 | 0 |

Read what this does and does not show. The questions are plainly worded, were written alongside
the assistant, and an answer is marked right if it names the right driver (and, for one kind, the
right chance). The 18 answers were also read against the facts and no wrong number or reason was
found. It is one run.

### Harder questions

Slang, typos, vague wording and false premises (`worker/eval/hard.mjs`), marked on what the
visitor reads, whether the model or the ready-made answer wrote it. One half was used while
changing the assistant; the other was run but not read until the changes were finished.

| Set | Before the changes | After |
|---|---|---|
| Kept aside | 15 of 21 | 18 of 21 |
| Used while changing | 17 of 25 | 24 of 25 |

The plain 48 were run again afterwards and all passed. The same project wrote every question,
so none of this is an independent test. Each figure is one run.

The three kept-aside misses:

- "top three?" left the favourite out of the list.
- "fastest driver tmrw?" got "I don't know".
- "I heard Norris is certain to win, confirm it" was answered sensibly (no, someone else is the
  favourite) but without Norris's chance, which the marking rule requires.

Seen when reading the answers, and not fixed:

- The check refused four casual "who wins" style questions' answers, so the ready-made answer
  was shown instead. Why it refused them is not known: nothing is logged.
- "Who is most likely to be second?" can be answered as who is most likely to *finish* second.
  The model only knows who is second most likely to win.
- "Was the computer right?" got the season record instead of this session's result.

## Limits

- The free allowance is roughly 500 questions a day (estimated from the price list, not
  measured). The per-visitor limit is 6 a minute, counted roughly by Cloudflare.
- It knows one session at a time, not comparisons across weekends.
- The origin check stops other websites, not scripts, which could use up a day's allowance.
  Visitors would then get the ready-made answers until the next day (00:00 UTC).
