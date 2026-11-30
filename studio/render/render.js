// Studio render: every template of a scene file as a 1080x1920, 30 fps mp4.
// node studio/render/render.js <scene.json> <out dir> [--only brakes,duel] [--stills 40,200]   (stills: PNG frames, no video)
// Serves the repo over a local port, steps the page frame by frame in headless Chromium and pipes the frames to ffmpeg.
const { chromium } = require("playwright");
const { spawn } = require("child_process");
const http = require("http");
const fs = require("fs");
const path = require("path");

const ROOT = path.resolve(__dirname, "..", "..");
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".json": "application/json", ".otf": "font/otf", ".css": "text/css" };
const arg = (name) => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : null; };

function serve() {
  const server = http.createServer((req, res) => {
    const file = path.normalize(path.join(ROOT, decodeURIComponent(req.url.split("?")[0])));
    if (!file.startsWith(ROOT) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) { res.writeHead(404); return res.end(); }
    res.writeHead(200, { "Content-Type": TYPES[path.extname(file)] || "application/octet-stream" });
    fs.createReadStream(file).pipe(res);
  });
  return new Promise((ok) => server.listen(0, "127.0.0.1", () => ok(server)));
}

function encoder(out) {
  // the settings Instagram keeps sharp: x264 high, closed 2 s GOPs, 12 Mbit cap, no audio track
  const ff = spawn("ffmpeg", ["-v", "error", "-y", "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", "30", "-i", "-",
    "-c:v", "libx264", "-profile:v", "high", "-preset", "veryfast", "-crf", "21", "-maxrate", "12M", "-bufsize", "24M",
    "-pix_fmt", "yuv420p", "-g", "60", "-keyint_min", "60", "-sc_threshold", "0", "-x264-params", "open-gop=0",
    "-movflags", "+faststart", "-an", "-r", "30", out], { stdio: ["pipe", "inherit", "inherit"] });
  const done = new Promise((ok, bad) => ff.on("close", (c) => (c === 0 ? ok() : bad(new Error("ffmpeg exit " + c)))));
  return { ff, done };
}

(async () => {
  const [scenePath, outDir] = process.argv.slice(2);
  if (!scenePath || !outDir) { console.error("usage: render.js <scene.json> <out dir> [--only a,b] [--stills f1,f2]"); process.exit(2); }
  const scene = JSON.parse(fs.readFileSync(scenePath, "utf8"));
  const modes = (arg("--only") || scene.templates.join(",")).split(",");
  const stills = arg("--stills") ? arg("--stills").split(",").map(Number) : null;
  const name = arg("--name") || path.basename(path.dirname(path.resolve(scenePath)));
  fs.mkdirSync(outDir, { recursive: true });
  const server = await serve();
  const base = `http://127.0.0.1:${server.address().port}`;
  const sceneUrl = "/" + path.relative(ROOT, path.resolve(scenePath)).split(path.sep).join("/");
  const browser = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] });
  let failed = false;
  for (const mode of modes) {
    const page = await browser.newPage({ viewport: { width: 1080, height: 1920 }, deviceScaleFactor: 1 });
    page.on("console", (m) => { if (m.type() === "error") { console.error("page:", m.text()); failed = true; } });
    page.on("pageerror", (e) => { console.error("pageerror:", e.message); failed = true; });
    await page.goto(`${base}/studio/render/studio.html?scene=${encodeURIComponent(sceneUrl)}&mode=${mode}`);
    await page.waitForFunction(() => window.ready === true, null, { timeout: 60000 });
    await page.evaluate(() => document.fonts.ready);
    const total = await page.evaluate(() => window.FRAMES);
    const t0 = Date.now();
    if (stills) {
      for (const f of stills) {
        await page.evaluate((f) => window.renderFrame(f), Math.min(f, total - 1));
        await page.screenshot({ path: path.join(outDir, `${name}_${mode}_f${String(f).padStart(4, "0")}.png`) });
      }
      console.log(`${mode}: ${stills.length} stills of ${total} frames`);
    } else {
      const out = path.join(outDir, `studio_${name}_${mode}.mp4`);
      const { ff, done } = encoder(out);
      for (let f = 0; f < total; f++) {
        await page.evaluate((f) => window.renderFrame(f), f);
        const buf = await page.screenshot({ type: "jpeg", quality: 95 });
        if (!ff.stdin.write(buf)) await new Promise((ok) => ff.stdin.once("drain", ok));
      }
      ff.stdin.end();
      await done;
      console.log(`${mode}: ${total} frames, ${(total / 30).toFixed(1)} s, rendered in ${((Date.now() - t0) / 1000).toFixed(0)} s -> ${out}`);
    }
    await page.close();
  }
  await browser.close();
  server.close();
  process.exit(failed ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
