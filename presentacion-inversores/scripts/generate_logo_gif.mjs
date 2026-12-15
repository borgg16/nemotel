import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PRES_DIR = path.resolve(__dirname, "..");
const REPO_DIR = path.resolve(PRES_DIR, "..");
const ASSETS_OUT = path.join(PRES_DIR, "assets");
const TMP_FRAMES = path.join(ASSETS_OUT, "_tmp_orbit_frames");
const OUT_GIF = path.join(ASSETS_OUT, "nemotel-logo-orbit.gif");
const PALETTE_PNG = path.join(TMP_FRAMES, "palette.png");

const require = createRequire(import.meta.url);
const puppeteer = require(path.join(REPO_DIR, "video-pitch", "node_modules", "puppeteer-core"));
const ffmpegPath = require(path.join(REPO_DIR, "video-pitch", "node_modules", "ffmpeg-static"));

const WIDTH = 900;
const HEIGHT = 420;
const TOTAL_FRAMES = 72;
const FPS = 24;

fs.rmSync(TMP_FRAMES, { recursive: true, force: true });
fs.mkdirSync(TMP_FRAMES, { recursive: true });

function buildFrameHtml(angleDeg) {
  const rad = (angleDeg * Math.PI) / 180;
  const dotX = (295 + 35 * Math.cos(rad)).toFixed(2);
  const dotY = (40 + 35 * Math.sin(rad)).toFixed(2);

  return `<!DOCTYPE html>
<html>
<body style="margin:0;padding:0;width:${WIDTH}px;height:${HEIGHT}px;background:#0d0d0d;display:flex;align-items:center;justify-content:center;overflow:hidden;position:relative;">
  <div style="position:absolute;width:440px;height:440px;border-radius:50%;background:radial-gradient(circle, rgba(144,133,233,0.28) 0%, rgba(144,133,233,0.10) 38%, rgba(13,13,13,0) 70%);"></div>
  <svg viewBox="0 0 360 160" width="600" height="267" style="position:relative;z-index:1;">
    <svg x="0" y="0" width="360" height="100" viewBox="-10 -10 360 100">
      <g fill="none" stroke="#e9e9ed" stroke-width="10" stroke-linejoin="round" stroke-linecap="round">
        <path d="M10 75V5L50 75V5"/>
        <path d="M135 5H95V75H135M95 40H128"/>
        <path d="M180 75V5L200 48L220 5V75"/>
      </g>
      <circle cx="295" cy="40" r="35" fill="none" stroke="#e9e9ed" stroke-width="10"/>
      <circle cx="${dotX}" cy="${dotY}" r="11" fill="#9184d9" stroke="#0d0d0d" stroke-width="5"/>
    </svg>
    <text x="180" y="146" text-anchor="middle" fill="#e9e9ed" font-family="Calibri, Carlito, Liberation Sans, sans-serif" font-weight="600" font-size="18" letter-spacing="9.9">NEMOTEL</text>
  </svg>
</body>
</html>`;
}

const browser = await puppeteer.launch({
  executablePath: "/usr/bin/google-chrome",
  headless: "new",
  args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"],
});

try {
  const page = await browser.newPage();
  await page.setViewport({ width: WIDTH, height: HEIGHT, deviceScaleFactor: 1 });

  for (let i = 0; i < TOTAL_FRAMES; i++) {
    const angle = -45 + (i * 360) / TOTAL_FRAMES;
    await page.setContent(buildFrameHtml(angle));
    const framePath = path.join(TMP_FRAMES, `frame_${String(i).padStart(3, "0")}.png`);
    await page.screenshot({ path: framePath, type: "png" });
  }
} finally {
  await browser.close();
}

const inputPattern = path.join(TMP_FRAMES, "frame_%03d.png");
execFileSync(
  ffmpegPath,
  ["-y", "-framerate", String(FPS), "-i", inputPattern, "-vf", "palettegen=stats_mode=full", PALETTE_PNG],
  { stdio: "pipe" }
);
execFileSync(
  ffmpegPath,
  [
    "-y",
    "-framerate",
    String(FPS),
    "-i",
    inputPattern,
    "-i",
    PALETTE_PNG,
    "-lavfi",
    "paletteuse=dither=sierra2_4a",
    "-loop",
    "0",
    OUT_GIF,
  ],
  { stdio: "pipe" }
);

// Guardar frame de muestra en preview para inspección y limpiar temporales
fs.copyFileSync(path.join(TMP_FRAMES, "frame_018.png"), path.join(PRES_DIR, "preview", "logo-orbit-sample.png"));
fs.rmSync(TMP_FRAMES, { recursive: true, force: true });

const kb = Math.round(fs.statSync(OUT_GIF).size / 1024);
console.log(`✓ nemotel-logo-orbit.gif (${WIDTH}x${HEIGHT}, ${TOTAL_FRAMES} frames @ ${FPS}fps, ${kb} KB)`);
