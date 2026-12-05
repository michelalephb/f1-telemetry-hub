// node render.js <cfg.json> <out dir> [only frames, comma list]
// Renders every frame of scene.html?cfg=... as a transparent PNG.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
(async () => {
  const [cfgPath, outDir, only] = process.argv.slice(2);
  const cfg = JSON.parse(fs.readFileSync(cfgPath, "utf8"));
  fs.mkdirSync(outDir, { recursive: true });
  const browser = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] });
  const page = await browser.newPage({ viewport: { width: 1080, height: 1920 }, deviceScaleFactor: 1 });
  page.on("console", (m) => { if (m.type() === "error") console.error("page:", m.text()); });
  page.on("pageerror", (e) => console.error("pageerror:", e.message));
  await page.goto(`http://127.0.0.1:8765/scene.html?cfg=${path.basename(cfgPath)}`);
  await page.waitForFunction(() => window.ready === true, null, { timeout: 60000 });
  await page.evaluate(() => document.fonts.ready);
  const total = (await page.evaluate(() => window.FRAMES || 0)) || cfg.frames;   // a mode may time its own film
  console.log(`frames: ${total}`);
  const frames = only ? only.split(",").map(Number) : [...Array(total).keys()];
  const t0 = Date.now();
  for (const f of frames) {
    await page.evaluate((f) => window.renderFrame(f), f);
    await page.screenshot({ path: path.join(outDir, `f${String(f).padStart(4, "0")}.png`), omitBackground: true });
  }
  console.log(`${frames.length} frames in ${((Date.now() - t0) / 1000).toFixed(1)} s`);
  await browser.close();
})();
