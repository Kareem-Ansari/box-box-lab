// Records the captioned walkthrough of the site as a 1080p video.
//
// The published copies are site/walkthrough.mp4 and demo/poster.png: copy them there from demo/out/.
//
//     node demo/record.mjs                 # records the live site
//     node demo/record.mjs --local         # records site/ as if it were live (needs web-export)
//
// Needs Playwright with Chromium, and ffmpeg on the PATH (or its location in FFMPEG). The video
// is saved as demo/out/walkthrough.mp4. It is built from screenshots, one per frame, so it is
// sharp and never shows a page half loaded.

import { execFileSync } from "node:child_process";
import { copyFile, mkdir, readFile, rm } from "node:fs/promises";
import { createRequire } from "node:module";
import { extname } from "node:path";
import { fileURLToPath } from "node:url";

const { chromium } = createRequire(import.meta.url)("playwright");

const LIVE = "https://kareem-ansari.github.io/box-box-lab/";
const SITE = new URL("../site/", import.meta.url);
const OUT = fileURLToPath(new URL("out/", import.meta.url));
const FRAMES = `${OUT}frames/`;
const FPS = 30;
const SIZE = { width: 1280, height: 720 };
const SCALE = 1.5; // screenshots come out at 1920x1080
const ZOOM = 1.6; // enlarges the page so that it fills the frame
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
await rm(FRAMES, { recursive: true, force: true });
await mkdir(FRAMES, { recursive: true });
const browser = await chromium.launch({ proxy });
const context = await browser.newContext({
  viewport: SIZE,
  deviceScaleFactor: SCALE,
  colorScheme: "dark",
  bypassCSP: true, // only so that the caption and the end card can be drawn
});
if (local) {
  await context.route(`${LIVE}**`, async (route) => {
    const path = new URL(route.request().url()).pathname.replace("/box-box-lab/", "") || "index.html";
    const body = await readFile(new URL(path, SITE));
    await route.fulfill({ body, contentType: TYPES[extname(path)] });
  });
}
const page = await context.newPage();
let frames = 0;
let words = "";

const frameName = (n) => `${FRAMES}${String(n).padStart(5, "0")}.png`;

// Adds what is on screen now to the video, for `seconds`.
async function hold(seconds) {
  const first = frameName(frames);
  await page.screenshot({ path: first });
  frames += 1;
  for (let i = 1; i < Math.round(seconds * FPS); i += 1, frames += 1) {
    await copyFile(first, frameName(frames));
  }
}

async function caption(text) {
  words = text;
  await page.evaluate(
    ({ text, zoom }) => {
      let bar = document.querySelector("#demo-caption");
      if (!bar) {
        bar = document.createElement("div");
        bar.id = "demo-caption";
        document.documentElement.append(bar);
        bar.style.cssText =
          "position:fixed;left:0;right:0;bottom:0;z-index:9;background:#ffb13d;color:#0e1116;" +
          "font-family:system-ui,sans-serif;font-weight:700;text-align:center;line-height:1.35;";
        bar.style.padding = `${14 / zoom}px ${24 / zoom}px`;
        bar.style.fontSize = `${23 / zoom}px`;
      }
      bar.textContent = text;
    },
    { text, zoom: ZOOM },
  );
}

async function open(name, text) {
  await page.goto(LIVE + name);
  await page.addStyleTag({
    // The footer is left out here; its disclaimer is on the closing card.
    content: `html { zoom: ${ZOOM}; } body { padding-bottom: 30rem; } footer { display: none; }`,
  });
  await page.waitForFunction(() => !document.querySelector('[aria-busy="true"]'));
  await page.waitForLoadState("networkidle");
  await caption(text);
}

// Glides until the top of `selector` is near the top of the frame.
async function show(selector, seconds) {
  const { from, to } = await page
    .locator(selector)
    .first()
    .evaluate((node) => ({
      from: scrollY,
      to: Math.max(0, scrollY + node.getBoundingClientRect().top - 14),
    }));
  const steps = Math.abs(to - from) < 2 ? 0 : Math.round(0.8 * FPS);
  for (let i = 1; i <= steps; i += 1) {
    const t = i / steps;
    const eased = t < 0.5 ? 2 * t * t : 1 - 2 * (1 - t) * (1 - t);
    await page.evaluate((y) => scrollTo(0, y), from + (to - from) * eased);
    await hold(1 / FPS);
  }
  await hold(seconds);
}

// Shows a control, then clicks it and lets the page finish reacting.
async function press(selector, seconds) {
  await show(selector, 0.5);
  await page.locator(selector).first().click();
  await page.waitForTimeout(500);
  await page.waitForFunction(() => !document.querySelector('[aria-busy="true"]'));
  await hold(seconds);
}

// The picture in the README that opens the video: the start page with a play button.
async function poster() {
  await page.evaluate(() => {
    document.querySelector("#demo-caption").hidden = true;
    const button = document.createElement("div");
    button.id = "demo-play";
    button.textContent = "▶ Watch the 80-second tour";
    button.style.cssText =
      "position:fixed;left:50%;bottom:40px;transform:translateX(-50%);white-space:nowrap;" +
      "padding:14px 28px;border-radius:999px;background:#ffb13d;color:#0e1116;" +
      "font:700 20px system-ui,sans-serif;box-shadow:0 6px 30px #000c;";
    document.body.append(button);
  });
  await page.screenshot({ path: `${OUT}poster.png` });
  await page.evaluate(() => {
    document.querySelector("#demo-play").remove();
    document.querySelector("#demo-caption").hidden = false;
  });
}

async function endCard() {
  await page.evaluate(
    ({ zoom }) => {
      const disclaimer = document.querySelector("footer p").textContent;
      const card = document.createElement("div");
      card.style.cssText =
        "position:fixed;inset:0;z-index:10;background:#0e1116;color:#eef1f5;display:flex;" +
        "flex-direction:column;justify-content:center;text-align:center;font-family:system-ui,sans-serif;";
      card.style.padding = `${60 / zoom}px`;
      card.style.gap = `${28 / zoom}px`;
      for (const [text, size, colour] of [
        ["BOX BOX LAB", 56, "#ffb13d"],
        ["kareem-ansari.github.io/box-box-lab", 34, "#eef1f5"],
        ["Code: github.com/Kareem-Ansari/box-box-lab", 34, "#eef1f5"],
        [disclaimer, 18, "#a2abba"],
      ]) {
        const line = document.createElement("p");
        line.textContent = text;
        line.style.cssText = `margin:0;color:${colour};font-weight:700;`;
        line.style.fontSize = `${size / zoom}px`;
        card.append(line);
      }
      document.documentElement.append(card);
    },
    { zoom: ZOOM },
  );
  await hold(5);
}

await open("", "Machine learning predictions for motor racing, checked against what happened");
await page.waitForSelector("#record:not([hidden])");
await poster();
await hold(3.5);
await show("#record", 4);

await open("predictions.html", "Pick a past race. Each prediction uses only what was known beforehand");
await page.locator('label:has(input[value="race"])').click();
// The newest race that the favourite won, so the example is easy to follow.
const example = await page.evaluate(async () => {
  const data = await (await fetch("data/predictions.json")).json();
  const hit = data.weekends.findLast((w) => w.race?.results["grid-ratings"]?.favourite === 1);
  return { season: String(hit.season), round: String(hit.round) };
});
await page.selectOption('select[name="season"]', example.season);
await page.selectOption('select[name="round"]', example.round);
await show("#inputs", 2);
await show("#answer > .card:nth-child(1)", 3);
await caption("Four models to compare, each with its own favourite");
await show("#answer > .card:nth-child(2)", 3.5);
await caption("Ask a question. An AI answers, and code checks every name and number it gives");
await show("#ask", 1.5);
await page.locator(".ask-chips button").first().click();
await hold(0.6);
await page.waitForSelector(".ask-answer p:not(.status)", { timeout: 30_000 });
await show("#ask", 6);

await open("championship.html", "Championships: the rest of each season is played out 10,000 times");
await page.selectOption('select[name="season"]', "2021");
const trend = "#answer > .card:nth-child(2)";
const last = Number(await page.getAttribute("#round", "max"));
await page.locator("#round").fill("1");
await show(trend, 1);
for (let round = 2; round <= last; round += 1) {
  await page.locator("#round").fill(String(round));
  await hold(0.3);
}
await hold(2.5);

await open("pit.html", "Pit stops: the best lap to change tyres, worked out inside your browser");
await page.waitForSelector("#answer .chart");
await show("#answer .headline", 1.5);
await show("#answer .chart", 3.5);
await press('label:has(input[value="during"])', 0.5);
await caption("It also answers during a race: stop now, or wait?");
await page.waitForSelector("#answer .chart");
await show("#answer .chart", 4);

await open("scorecard.html", "Every past prediction is marked against a simple guess, even where it loses");
await show("#answer > .card:nth-child(1)", 4);
await caption("Do the chances mean what they say? Dots on the line are spot on");
await show(".plots", 4);
await caption("One mark per race: did the favourite win?");
await show(".strip", 4);

await open("models.html", "Each model’s maths, scores and weaknesses, and what else was tried");
await show(".glance", 3);
await show('#grid-ratings [data-scores]', 4);

await endCard();
await context.close();
await browser.close();

execFileSync(process.env.FFMPEG ?? "ffmpeg", [
  "-y", "-loglevel", "error", "-framerate", String(FPS), "-i", `${FRAMES}%05d.png`,
  "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "22", "-movflags", "+faststart",
  `${OUT}walkthrough.mp4`,
]);
await rm(FRAMES, { recursive: true });
console.log(`Saved ${OUT}walkthrough.mp4 (${Math.round(frames / FPS)} seconds)`);
