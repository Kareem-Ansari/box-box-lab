// Opens every page of the built site in real browser engines, at phone and desktop sizes, in
// light and dark. Fails on script errors, sideways scrolling, a page that never finishes
// loading, or an accessibility problem that axe can detect.
//
// Needs the data from `python -m boxbox web-export`. Then, in this folder:
//     npm ci --ignore-scripts && npx playwright install && npm run check
// BROWSERS=webkit limits it to one engine.

import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { extname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";

import { AxeBuilder } from "@axe-core/playwright";
import * as playwright from "playwright";

const SITE = fileURLToPath(new URL("../../site/", import.meta.url));
const TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript",
  ".css": "text/css",
  ".json": "application/json",
  ".svg": "image/svg+xml",
  ".png": "image/png",
};
const PAGES = ["index", "predictions", "championship", "pit", "scorecard", "models", "terms"];
const SIZES = { phone: { width: 360, height: 740 }, desktop: { width: 1280, height: 800 } };
// Controls to use on a page, so that what they reveal is checked too.
const STEPS = {
  predictions: ['label:has(input[value="race"])', 'label:has(input[value="random-forest"])'],
  championship: ['label:has(input[value="teams"])'],
  pit: ['label:has(input[value="during"])'],
  scorecard: ['label:has(input[value="quali"])'],
};

const server = createServer(async (request, response) => {
  const path = normalize(new URL(request.url, "http://localhost").pathname);
  try {
    const body = await readFile(join(SITE, path === "/" ? "index.html" : path));
    const type = TYPES[extname(path === "/" ? "index.html" : path)];
    response.writeHead(200, { "Content-Type": type ?? "application/octet-stream" }).end(body);
  } catch {
    response.writeHead(404).end();
  }
});

const settled = (page) =>
  page.waitForFunction(() => !document.querySelector('[aria-busy="true"]'), null, {
    timeout: 20_000,
  });

async function problems(page, errors) {
  const found = [...errors.splice(0)];
  const wider = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  if (wider > 0) found.push(`scrolls sideways by ${wider}px`);
  if (await page.locator("#problem:not([hidden])").count()) found.push("shows its error message");
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .analyze();
  for (const { id, help, nodes } of violations) {
    found.push(`${id}: ${help} (${nodes.length}x, first ${nodes[0].target.join(" ")})`);
  }
  return found;
}

await new Promise((done) => server.listen(0, "127.0.0.1", done));
const base = `http://127.0.0.1:${server.address().port}/`;
const engines = (process.env.BROWSERS ?? "chromium,firefox,webkit").split(",");
let failures = 0;
let checked = 0;

for (const engine of engines) {
  const browser = await playwright[engine].launch();
  for (const [size, viewport] of Object.entries(SIZES)) {
    for (const colorScheme of ["light", "dark"]) {
      const context = await browser.newContext({ viewport, colorScheme });
      const page = await context.newPage();
      const errors = [];
      page.on("pageerror", (error) => errors.push(`script error: ${error.message}`));
      page.on("console", (note) => note.type() === "error" && errors.push(note.text()));
      for (const name of PAGES) {
        const where = `${engine} ${size} ${colorScheme} ${name}`;
        const report = async (when) => {
          checked += 1;
          for (const problem of await problems(page, errors)) {
            failures += 1;
            console.log(`${where}${when}: ${problem}`);
          }
        };
        await page.goto(`${base}${name}.html`);
        await settled(page);
        await page.waitForLoadState("networkidle");
        await report("");
        for (const step of STEPS[name] ?? []) {
          await page.click(step);
          await page.waitForTimeout(400); // the pit window waits for typing to stop
          await settled(page);
          await report(` after ${step}`);
        }
      }
      await context.close();
    }
  }
  await browser.close();
}
server.close();
console.log(`${checked} checks, ${failures} problems`);
process.exitCode = failures ? 1 : 0;
