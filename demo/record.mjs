// Records the captioned walkthrough of the site as a video.
//
//     node demo/record.mjs                 # records the live site
//     node demo/record.mjs --local         # records site/ as if it were live (needs web-export)
//
// Needs Playwright with Chromium. The video is saved as demo/out/walkthrough.webm.

import { mkdir, readFile, rename } from "node:fs/promises";
import { createRequire } from "node:module";
import { extname } from "node:path";
import { fileURLToPath } from "node:url";

const { chromium } = createRequire(import.meta.url)("playwright");

const LIVE = "https://kareem-ansari.github.io/box-box-lab/";
const SITE = new URL("../site/", import.meta.url);
const OUT = fileURLToPath(new URL("out/", import.meta.url));
const SIZE = { width: 1280, height: 720 };
const ZOOM = 1.35; // the site is a narrow column, so enlarge it for a wide video
const TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript",
  ".css": "text/css",
  ".json": "application/json",
  ".svg": "image/svg+xml",
  ".png": "image/png",
};

const local = process.argv.includes("--local");
const proxy = process.env.HTTPS_PROXY ? { server: process.env.HTTPS_PROXY } : undefined;
await mkdir(OUT, { recursive: true });
const browser = await chromium.launch({ proxy });
const context = await browser.newContext({
  viewport: SIZE,
  colorScheme: "dark",
  bypassCSP: true, // only so that the caption can be drawn over the page
  recordVideo: { dir: OUT, size: SIZE },
});
if (local) {
  await context.route(`${LIVE}**`, async (route) => {
    const path = new URL(route.request().url()).pathname.replace("/box-box-lab/", "") || "index.html";
    const body = await readFile(new URL(path, SITE));
    await route.fulfill({ body, contentType: TYPES[extname(path)] });
  });
}
const page = await context.newPage();

const pause = (seconds) => page.waitForTimeout(seconds * 1000);

async function caption(text) {
  await page.evaluate(
    ({ text, zoom }) => {
      let bar = document.querySelector("#demo-caption");
      if (!bar) {
        bar = document.createElement("div");
        bar.id = "demo-caption";
        document.body.append(bar);
        bar.style.cssText =
          "position:fixed;left:0;right:0;bottom:0;z-index:9;padding:14px 24px;background:#ffb13d;" +
          "color:#0e1116;font:700 19px/1.35 system-ui,sans-serif;text-align:center;";
        bar.style.zoom = String(1 / zoom);
        bar.style.fontSize = `${19 * zoom}px`;
      }
      bar.textContent = text;
    },
    { text, zoom: ZOOM },
  );
}

async function open(name, text) {
  await page.goto(LIVE + name);
  await page.evaluate((zoom) => {
    document.documentElement.style.zoom = String(zoom);
    document.body.style.paddingBottom = "6rem";
  }, ZOOM);
  await page.waitForFunction(() => !document.querySelector('[aria-busy="true"]'));
  await caption(text);
}

// Scrolls smoothly until `selector` is near the top.
async function show(selector, seconds = 2.5) {
  await page
    .locator(selector)
    .first()
    .evaluate((node) => node.scrollIntoView({ behavior: "smooth", block: "start" }));
  await pause(seconds);
}

async function press(selector, seconds = 2) {
  const target = page.locator(selector).first();
  await target.evaluate((node) => node.scrollIntoView({ behavior: "smooth", block: "center" }));
  await pause(0.8);
  await target.click();
  await pause(seconds);
}

await open("", "Box Box Lab: machine learning predictions for motor racing, and how often they were right");
await page.waitForSelector("#record:not([hidden])");
await pause(4);
await show("#record", 4);

await open("predictions.html", "Pick a past race. Each prediction uses only what was known beforehand");
await pause(2);
await press('label:has(input[value="race"])');
// The newest race that the favourite won, so the example is easy to follow.
const example = await page.evaluate(async () => {
  const data = await (await fetch("data/predictions.json")).json();
  const hit = data.weekends.findLast((w) => w.race?.results["grid-ratings"]?.favourite === 1);
  return { season: String(hit.season), round: String(hit.round) };
});
await page.selectOption('select[name="season"]', example.season);
await page.selectOption('select[name="round"]', example.round);
await show("#answer", 4);
await caption("Switch the model to see how a random forest would have called it");
await press('label:has(input[value="random-forest"])', 1);
await show("#answer", 4);
await press('label:has(input[value="grid-ratings"])', 0.5);
await caption("Ask a question. An AI answers, and code checks every name and number it gives");
await show("#ask", 1.5);
await press(".ask-chips button", 0);
await page.waitForSelector(".ask-answer p:not(.status)", { timeout: 30_000 });
await show("#ask", 6);

await open("championship.html", "Championships: the rest of each season is played out 10,000 times");
await page.selectOption('select[name="season"]', "2021");
await show("#inputs", 1);
const last = Number(await page.getAttribute("#round", "max"));
for (let round = 2; round <= last; round += 2) {
  await page.locator("#round").fill(String(round));
  await pause(0.35);
}
await show("#answer", 4);

await open("pit.html", "Pit stops: this model runs inside your browser and searches every plan");
await pause(1.5);
await show("#answer", 3.5);
await press('label:has(input[value="during"])', 1);
await show("#answer", 3.5);

await open("scorecard.html", "Every past prediction is marked against a simple guess, including where it loses");
await show("#answer", 4);
await show(".plots", 4);

await open("models.html", "Each model’s maths, scores and weaknesses, and what else was tried");
await pause(3);
await show("#grid-ratings", 4);

await open("", "Code: github.com/Kareem-Ansari/box-box-lab");
await page.waitForSelector("#record:not([hidden])");
await show("#built-title", 4);
await caption("An unofficial fan project, not associated with the Formula 1 companies");
await pause(3);

const video = page.video();
await context.close();
await rename(await video.path(), `${OUT}walkthrough.webm`);
await browser.close();
console.log(`Saved ${OUT}walkthrough.webm`);
