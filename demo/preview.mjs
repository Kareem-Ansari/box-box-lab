// Saves demo/preview.html as site/preview.png. Needs Playwright with Chromium.

import { createRequire } from "node:module";

const { chromium } = createRequire(import.meta.url)("playwright");
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1200, height: 630 } });
await page.goto(new URL("preview.html", import.meta.url).href);
await page.screenshot({ path: new URL("../site/preview.png", import.meta.url).pathname });
await browser.close();
