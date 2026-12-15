import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PRES_DIR = path.resolve(__dirname, "..");
const REPO_DIR = path.resolve(PRES_DIR, "..");
const ASSETS_OUT = path.join(PRES_DIR, "assets");
const LOGO_DIR = path.join(REPO_DIR, "design", "logo", "assets");

const require = createRequire(import.meta.url);
const puppeteer = require(path.join(REPO_DIR, "video-pitch", "node_modules", "puppeteer-core"));

fs.mkdirSync(ASSETS_OUT, { recursive: true });

async function renderSvgToPng(page, svgFile, outPng, width, height) {
  const svgText = fs.readFileSync(path.join(LOGO_DIR, svgFile), "utf8");
  await page.setViewport({ width, height, deviceScaleFactor: 2 });
  await page.setContent(`<!DOCTYPE html>
    <html><body style="margin:0;padding:0;background:transparent;display:flex;align-items:center;justify-content:center;width:${width}px;height:${height}px;overflow:hidden;">
      ${svgText.replace("<svg ", `<svg style="width:100%;height:100%;display:block;" `)}
    </body></html>`);
  await page.screenshot({ path: path.join(ASSETS_OUT, outPng), omitBackground: true });
  console.log(`✓ ${outPng} (${width * 2}x${height * 2})`);
}

const browser = await puppeteer.launch({
  executablePath: "/usr/bin/google-chrome",
  headless: "new",
  args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"],
});

try {
  const page = await browser.newPage();
  await renderSvgToPng(page, "nemotel-lockup-dark.svg", "nemotel-lockup-dark.png", 540, 240);
  await renderSvgToPng(page, "nemo-symbol-dark.svg", "nemo-symbol-dark.png", 200, 200);
} finally {
  await browser.close();
}
