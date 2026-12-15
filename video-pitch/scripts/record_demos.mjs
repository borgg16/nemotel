import { execFileSync, spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import ffmpegPath from "ffmpeg-static";
import ffprobeStatic from "ffprobe-static";
import puppeteer from "puppeteer-core";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PITCH_DIR = path.resolve(__dirname, "..");
const REPO_DIR = path.resolve(PITCH_DIR, "..");
const LANG = process.argv.find((a) => a.startsWith("--lang="))?.split("=")[1] === "en" ? "en" : "es";
const IS_EN = LANG === "en";
const CAPTURES_DIR = path.join(PITCH_DIR, "public", IS_EN ? "captures-en" : "captures");
const DEMOS_DIR = path.join(PITCH_DIR, "public", IS_EN ? "demos-en" : "demos");
const PREVIEW_DIR = path.join(PITCH_DIR, "out", IS_EN ? "preview-en" : "preview");
const PORT = 8096;
const BASE_URL = `http://127.0.0.1:${PORT}`;
const CHROME_PATH = "/usr/bin/google-chrome";

fs.mkdirSync(DEMOS_DIR, { recursive: true });
fs.mkdirSync(PREVIEW_DIR, { recursive: true });

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function runFfmpeg(args) {
  execFileSync(ffmpegPath, ["-y", ...args], { stdio: "pipe" });
}

function probeVideo(filePath) {
  const out = execFileSync(
    ffprobeStatic.path,
    ["-v", "error", "-show_entries", "stream=width,height,codec_name,pix_fmt,r_frame_rate:format=duration", "-of", "json", filePath],
    { encoding: "utf8" },
  );
  return JSON.parse(out);
}

/** Convierte capturas Retina 3840x2160 PNG a JPEG 2560x1440 para decodificación rápida en Remotion. */
function optimizeStaticCaptures() {
  const files = fs.readdirSync(CAPTURES_DIR).filter((f) => f.endsWith(".png"));
  for (const file of files) {
    const src = path.join(CAPTURES_DIR, file);
    const dst = path.join(CAPTURES_DIR, file.replace(/\.png$/, "-2560.jpg"));
    runFfmpeg(["-i", src, "-vf", "scale=2560:1440", "-q:v", "2", dst]);
    const kb = Math.round(fs.statSync(dst).size / 1024);
    console.log(`✓ ${path.basename(dst)} (${kb} KB)`);
  }
}

async function waitForServer(url, timeoutMs = 15000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(`${url}/api/health`);
      if (res.ok) return;
    } catch {
      // reintentar
    }
    await sleep(250);
  }
  throw new Error(`El servidor NEMOTEL no respondió en ${url} tras ${timeoutMs} ms`);
}

function startBackend() {
  const uvicorn = path.join(REPO_DIR, "backend", ".venv", "bin", "uvicorn");
  return spawn(uvicorn, ["app.main:app", "--host", "127.0.0.1", "--port", String(PORT)], {
    cwd: path.join(REPO_DIR, "backend"),
    env: { ...process.env, NEMOTEL_SOURCE: "mock", NEMOTEL_PORT: String(PORT) },
    stdio: ["ignore", "pipe", "pipe"],
  });
}

const HIDE_MOCK_PILLS_CSS = `
  .topbar [title*="fuente de ejemplo"],
  .topbar [title*="sample source"],
  .su-chips .chip--info,
  .lg .pagina__der .chip:first-child {
    display: none !important;
  }
`;

const CURSOR_OVERLAY_JS = `
(() => {
  if (window.__nemotelDemoCursorInstalled) return;
  window.__nemotelDemoCursorInstalled = true;
  const style = document.createElement("style");
  style.textContent = \`
    #nemotel-demo-cursor {
      position: fixed;
      left: 0;
      top: 0;
      width: 28px;
      height: 28px;
      pointer-events: none;
      z-index: 2147483647;
      transform: translate3d(-100px, -100px, 0);
      filter: drop-shadow(0 3px 6px rgba(0, 0, 0, 0.55));
      transition: opacity 150ms ease;
    }
    .nemotel-demo-ripple {
      position: fixed;
      width: 14px;
      height: 14px;
      margin-left: -7px;
      margin-top: -7px;
      border-radius: 999px;
      border: 2.5px solid #9085e9;
      background: rgba(144, 133, 233, 0.28);
      pointer-events: none;
      z-index: 2147483646;
      animation: nemotelRipple 480ms cubic-bezier(0.22, 1, 0.36, 1) forwards;
    }
    @keyframes nemotelRipple {
      0% { transform: scale(0.7); opacity: 0.95; }
      100% { transform: scale(3.4); opacity: 0; }
    }
  \`;
  document.head.appendChild(style);
  const cursor = document.createElement("div");
  cursor.id = "nemotel-demo-cursor";
  cursor.innerHTML = \`
    <svg viewBox="0 0 28 28" width="28" height="28" xmlns="http://www.w3.org/2000/svg">
      <path d="M4 3 L4 22 L9.5 16.8 L13.4 24.5 L16.3 23.1 L12.4 15.4 L19.5 15.2 Z"
        fill="#ffffff" stroke="#0d0d0d" stroke-width="1.8" stroke-linejoin="round"/>
    </svg>\`;
  document.body.appendChild(cursor);
  let lastX = 960;
  let lastY = 540;
  window.__setDemoCursor = (x, y) => {
    lastX = x;
    lastY = y;
    cursor.style.transform = \`translate3d(\${x - 4}px, \${y - 3}px, 0)\`;
  };
  window.__getDemoCursor = () => ({ x: lastX, y: lastY });
  window.__rippleAt = (x, y) => {
    const r = document.createElement("div");
    r.className = "nemotel-demo-ripple";
    r.style.left = \`\${x}px\`;
    r.style.top = \`\${y}px\`;
    document.body.appendChild(r);
    setTimeout(() => r.remove(), 520);
  };
  window.__setDemoCursor(960, 540);
})();
`;

async function injectDemoChrome(page) {
  await page.addStyleTag({ content: HIDE_MOCK_PILLS_CSS }).catch(() => {});
  await page.evaluate(CURSOR_OVERLAY_JS);
}

async function waitReady(page, extraMs = 450) {
  await page.evaluate(async () => {
    await document.fonts.ready;
  });
  await page
    .waitForFunction(() => document.querySelectorAll(".skeleton").length === 0, { timeout: 8000 })
    .catch(() => {});
  await injectDemoChrome(page);
  await sleep(extraMs);
}

async function resolveTargetPoint(page, selectorOrCoords) {
  if (typeof selectorOrCoords === "object" && selectorOrCoords !== null) {
    return selectorOrCoords;
  }
  const rect = await page.evaluate((sel) => {
    const el = document.querySelector(sel);
    if (!el) return null;
    el.scrollIntoView({ behavior: "instant", block: "center", inline: "nearest" });
    const r = el.getBoundingClientRect();
    return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
  }, selectorOrCoords);
  if (!rect) throw new Error(`No se encontró el selector: ${selectorOrCoords}`);
  return rect;
}

async function smoothMove(page, selectorOrCoords, durationMs = 420) {
  const target = await resolveTargetPoint(page, selectorOrCoords);
  const start = await page.evaluate(() => window.__getDemoCursor?.() ?? { x: 960, y: 540 });
  const steps = Math.max(12, Math.round(durationMs / 16));
  for (let i = 1; i <= steps; i++) {
    const t = i / steps;
    const ease = t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
    const x = start.x + (target.x - start.x) * ease;
    const y = start.y + (target.y - start.y) * ease;
    await page.mouse.move(x, y);
    await page.evaluate((px, py) => window.__setDemoCursor?.(px, py), x, y);
    await sleep(durationMs / steps);
  }
  return target;
}

async function moveAndClick(page, selectorOrCoords, durationMs = 420) {
  const pt = await smoothMove(page, selectorOrCoords, durationMs);
  await page.evaluate((x, y) => window.__rippleAt?.(x, y), pt.x, pt.y);
  await page.mouse.click(pt.x, pt.y);
  await sleep(160);
}

async function findByTextPoint(page, selector, textFragment) {
  const pt = await page.evaluate(
    (sel, text) => {
      const els = Array.from(document.querySelectorAll(sel));
      const el = els.find((node) => node.textContent?.includes(text));
      if (!el) return null;
      el.scrollIntoView({ behavior: "instant", block: "center" });
      const r = el.getBoundingClientRect();
      return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
    },
    selector,
    textFragment,
  );
  if (!pt) throw new Error(`No se encontró '${textFragment}' en '${selector}'`);
  return pt;
}

async function smoothScrollBy(page, deltaY, durationMs = 700) {
  const steps = Math.max(14, Math.round(durationMs / 20));
  const perStep = deltaY / steps;
  for (let i = 0; i < steps; i++) {
    await page.evaluate((dy) => window.scrollBy(0, dy), perStep);
    await sleep(durationMs / steps);
  }
}

async function recordClip(page, outName, fn, minDurationSec = 10) {
  const tmpWebm = path.join(DEMOS_DIR, `${outName}.tmp.webm`);
  const tmpMp4 = path.join(DEMOS_DIR, `${outName}.tmp.mp4`);
  const outMp4 = path.join(DEMOS_DIR, outName);
  const recorder = await page.screencast({ path: tmpWebm, ffmpegPath });
  const t0 = Date.now();
  try {
    await fn();
  } finally {
    await recorder.stop();
  }
  const recordedMs = Date.now() - t0;
  runFfmpeg([
    "-i",
    tmpWebm,
    "-r",
    "30",
    "-vf",
    "scale=1920:1080",
    "-c:v",
    "libx264",
    "-preset",
    "fast",
    "-crf",
    "17",
    "-pix_fmt",
    "yuv420p",
    "-movflags",
    "+faststart",
    "-an",
    tmpMp4,
  ]);
  fs.rmSync(tmpWebm, { force: true });
  let info = probeVideo(tmpMp4);
  const rawDur = Number(info.format?.duration ?? 0);
  if (rawDur < minDurationSec) {
    const padSec = (minDurationSec - rawDur).toFixed(2);
    runFfmpeg([
      "-i",
      tmpMp4,
      "-vf",
      `tpad=stop_mode=clone:stop_duration=${padSec}`,
      "-c:v",
      "libx264",
      "-preset",
      "fast",
      "-crf",
      "17",
      "-pix_fmt",
      "yuv420p",
      "-movflags",
      "+faststart",
      "-an",
      outMp4,
    ]);
    fs.rmSync(tmpMp4, { force: true });
    info = probeVideo(outMp4);
  } else {
    fs.renameSync(tmpMp4, outMp4);
  }
  const s = info.streams?.[0] ?? {};
  const dur = Number(info.format?.duration ?? 0).toFixed(2);
  const kb = Math.round(fs.statSync(outMp4).size / 1024);
  console.log(`✓ ${outName} · ${s.width}x${s.height} ${s.codec_name} · ${dur}s (grabación ${Math.round(recordedMs / 1000)}s) · ${kb} KB`);
}

function mockAssistantPayload(lang = "es") {
  const nowIso = new Date().toISOString();
  const isEn = lang === "en";
  const propuesta = {
    id: "prop-demo-4603",
    hilo_id: "demo-continuo",
    modulo: "asistente",
    herramienta: "actuar_sobre_ue",
    titulo: isEn
      ? "Block UE ue-4603 (signaling storm · risk 90/100)"
      : "Bloquear UE ue-4603 (tormenta de señalización · riesgo 90/100)",
    parametros: { accion: "bloquear", ue: "ue-4603", forzar: false },
    riesgo: "alto",
    revertible: true,
    estado: "propuesta",
    ts: nowIso,
  };
  return {
    propuesta,
    estado: {
      disponible: true,
      modelo: "qwen3.5:9b",
      ollama_url: "http://127.0.0.1:11434",
      token: false,
      ollama_ok: true,
      modelo_ok: true,
      dependencias_ok: true,
      motivo: null,
      nivel: "edge",
      perfil: "basico",
      superior: "cloud",
      inferior: "edge",
      niveles: [
        {
          nombre: "cloud",
          etiqueta: "Cloud",
          url: "https://cloud-gpu.nemotel.internal",
          modelo: "qwen3.5:32b",
          token: true,
          disponible: false,
          motivo: isEn ? "No external link (3 s timeout)" : "Sin enlace exterior (timeout 3 s)",
          perfil: "avanzado",
          razonar: false,
          precarga: null,
        },
        {
          nombre: "fog",
          etiqueta: "Fog",
          url: "http://10.53.0.10:11434",
          modelo: "qwen3.5:14b",
          token: false,
          disponible: true,
          motivo: null,
          perfil: "avanzado",
          razonar: false,
          precarga: null,
        },
        {
          nombre: "edge",
          etiqueta: "Edge",
          url: "http://127.0.0.1:11434",
          modelo: "qwen3.5:9b",
          token: false,
          disponible: true,
          motivo: null,
          perfil: "basico",
          razonar: false,
          precarga: "lista",
        },
      ],
    },
    hilo: {
      hilo_id: "demo-continuo",
      mensajes: [
        {
          rol: "usuario",
          texto: isEn
            ? "The Cloud link just dropped. Which UE is flooding the cell and what action do you recommend?"
            : "Se ha caído el enlace Cloud. ¿Qué UE está atacando la celda y qué acción recomiendas?",
        },
        { rol: "herramienta", nombre: "panorama_seguridad", texto: "" },
        { rol: "herramienta", nombre: "diagnosticar_logs", texto: "" },
        {
          rol: "asistente",
          nivel: "edge",
          texto: isEn
            ? "I automatically failed over to the local **Edge model (`qwen3.5:9b`)** after Cloud went offline.\n\n" +
              "- Device **UE 4603 (`imsi-001010123456782`)** shows **risk score 90/100** (Suspicious): 14 registration attempts and 9 `Registration Reject` events in the last minute.\n" +
              "- The rest of the cell (`gNB`, `Open5GS`, and remaining UEs) is operating within normal thresholds.\n\n" +
              "I propose containing this device with a temporary block:"
            : "He conmutado automáticamente al modelo local **Edge (`qwen3.5:9b`)** tras la caída de Cloud.\n\n" +
              "- El terminal **UE 4603 (`imsi-001010123456782`)** presenta **riesgo 90/100** (Sospechoso): 14 intentos de registro y 9 `Registration Reject` en el último minuto.\n" +
              "- El resto de la celda (`gNB`, `Open5GS` y los demás UEs) opera dentro de parámetros normales.\n\n" +
              "Propongo contener el terminal bloqueándolo de forma temporal:",
        },
      ],
      pendiente: propuesta,
    },
    propuestas: {
      disponible: true,
      propuestas: [],
    },
  };
}

async function main() {
  console.log("1. Optimizando capturas estáticas a 2560x1440 JPEG...");
  optimizeStaticCaptures();

  console.log("2. Arrancando backend mock NEMOTEL y grabando 5 demos interactivas...");
  const backend = startBackend();
  let browser;
  try {
    await waitForServer(BASE_URL);
    browser = await puppeteer.launch({
      executablePath: CHROME_PATH,
      headless: "new",
      args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"],
    });

    const page = await browser.newPage();
    await page.setViewport({ width: 1920, height: 1080, deviceScaleFactor: 1 });
    if (IS_EN) {
      await page.evaluateOnNewDocument(() => {
        localStorage.setItem("nemotel.idioma", "en");
      });
    }

    // Demo 01: Navegación fluida Resumen -> Salud -> Conexión y red -> Laboratorio
    await page.goto(`${BASE_URL}/#resumen`, { waitUntil: "networkidle2" });
    await waitReady(page, 500);
    await recordClip(page, "demo-01-navegacion.mp4", async () => {
      await sleep(1600);
      const saludTab = await findByTextPoint(page, ".tabs a", IS_EN ? "Health" : "Salud");
      await moveAndClick(page, saludTab, 520);
      await waitReady(page, 1800);
      const conexionTab = await findByTextPoint(page, "button, a", IS_EN ? "Connection and network" : "Conexión y red");
      await moveAndClick(page, conexionTab, 480);
      await waitReady(page, 1700);
      const labTab = await findByTextPoint(page, "button, a", IS_EN ? "Lab" : "Laboratorio");
      await moveAndClick(page, labTab, 480);
      await waitReady(page, 900);
      await smoothScrollBy(page, 380, 900);
      await sleep(2200);
    });

    // Demo 02: Seguridad UE -> UE 4603 -> desglose "¿Por qué se marcó?" -> Evidencia -> Escape
    await page.goto(`${BASE_URL}/#seguridad-ue/ues`, { waitUntil: "networkidle2" });
    await waitReady(page, 500);
    await recordClip(page, "demo-02-seguridad.mp4", async () => {
      await sleep(1000);
      await moveAndClick(page, 'button.su-ue[data-ue="ue-4603"]', 520);
      await sleep(1200);
      await smoothScrollBy(page, 280, 800);
      await sleep(1300);
      const evBtn = await findByTextPoint(page, "button", IS_EN ? "Evidence" : "Evidencia");
      await moveAndClick(page, evBtn, 480);
      await sleep(2900);
      await page.keyboard.press("Escape");
      await sleep(1500);
    });

    // Demo 03: Logs Capturas -> clicar 2 paquetes -> filtro Wireshark -> Aplicar -> Copiar orden
    await page.goto(`${BASE_URL}/#logs/capturas`, { waitUntil: "networkidle2" });
    await waitReady(page, 700);
    await recordClip(page, "demo-03-wireshark.mp4", async () => {
      await sleep(900);
      const rows = await page.evaluate(() => {
        return Array.from(document.querySelectorAll("table.lg-paquetes tbody tr")).slice(0, 4).map((tr) => {
          const r = tr.getBoundingClientRect();
          return { x: r.left + Math.min(r.width * 0.4, 220), y: r.top + r.height / 2 };
        });
      });
      if (rows[1]) {
        await moveAndClick(page, rows[1], 450);
        await sleep(1400);
      }
      if (rows[2]) {
        await moveAndClick(page, rows[2], 420);
        await sleep(1400);
      }
      await moveAndClick(page, "#lg-wireshark", 460);
      await page.evaluate(() => {
        const inp = document.querySelector("#lg-wireshark");
        if (inp) inp.value = "";
      });
      await page.type("#lg-wireshark", "nas-5gs || mac-nr", { delay: 55 });
      await sleep(300);
      const aplicarPt = await page.evaluate(() => {
        const inp = document.querySelector("#lg-wireshark");
        const nextBtn = inp?.nextElementSibling;
        if (nextBtn instanceof HTMLElement && nextBtn.tagName === "BUTTON") {
          const r = nextBtn.getBoundingClientRect();
          return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
        }
        return null;
      });
      const aplicarBtn = aplicarPt ?? (await findByTextPoint(page, "button", IS_EN ? "Apply" : "Aplicar"));
      await moveAndClick(page, aplicarBtn, 380);
      await sleep(1500);
      const copiarBtn = await findByTextPoint(page, "button", IS_EN ? "Copy Wireshark command" : "Copiar orden de Wireshark");
      await moveAndClick(page, copiarBtn, 460);
      await sleep(1800);
    });

    // Demo 04: Mapa interactivo -> velocidad x2 -> hover gNB y UE
    await page.goto(`${BASE_URL}/#mapa`, { waitUntil: "networkidle2" });
    await waitReady(page, 600);
    await recordClip(
      page,
      "demo-04-mapa.mp4",
      async () => {
        await sleep(1400);
        const velBtn = await findByTextPoint(page, ".mapa-controles button", "×2");
        await moveAndClick(page, velBtn, 450);
        await sleep(1600);
        await smoothMove(page, ".mapa-gnb", 650);
        await sleep(1500);
        const uePt = await page.evaluate(() => {
          const el = document.querySelector(".mapa-ue");
          if (!el) return null;
          const r = el.getBoundingClientRect();
          return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
        });
        if (uePt) await smoothMove(page, uePt, 600);
        await sleep(2200);
        await smoothMove(page, ".mapa-gnb", 550);
        await sleep(1400);
      },
      18,
    );
    await page.close();

    // Demo 05: Asistente Edge-Cloud + doble clic de confirmación + SSE verificada
    const mock = mockAssistantPayload(LANG);
    const assistantPage = await browser.newPage();
    await assistantPage.setViewport({ width: 1920, height: 1080, deviceScaleFactor: 1 });
    await assistantPage.setRequestInterception(true);
    assistantPage.on("request", (req) => {
      const url = req.url();
      if (url.includes("/api/asistente/estado")) {
        return req.respond({ status: 200, contentType: "application/json", body: JSON.stringify(mock.estado) });
      }
      if (url.includes("/api/asistente/hilos/demo-continuo/aprobar")) {
        const pAplicada = {
          ...mock.propuesta,
          estado: "aplicada",
          resultado: IS_EN
            ? "UE ue-4603 temporarily blocked in Open5GS/AMF."
            : "UE ue-4603 bloqueado temporalmente en Open5GS/AMF.",
        };
        const pVerificada = {
          ...pAplicada,
          verificacion: "verificada",
          verificacion_detalle: IS_EN
            ? "Confirmed: 0 new registration attempts in the cell after blocking."
            : "Confirmado: 0 nuevos intentos de registro en la celda tras el bloqueo.",
        };
        const sse = [
          `data: ${JSON.stringify({ tipo: "resultado", propuesta: pAplicada })}\n\n`,
          `data: ${JSON.stringify({ tipo: "verificacion", propuesta: pVerificada })}\n\n`,
          `data: ${JSON.stringify({
            tipo: "texto",
            texto: IS_EN
              ? "\n\nAction applied and verified on the Edge. The cell is back to normal with no signaling storm."
              : "\n\nAcción aplicada y verificada en el Edge. La celda vuelve a operar sin tormenta de señalización.",
          })}\n\n`,
          `data: ${JSON.stringify({ tipo: "fin", hilo_id: "demo-continuo" })}\n\n`,
        ].join("");
        return req.respond({
          status: 200,
          contentType: "text/event-stream; charset=utf-8",
          headers: { "Cache-Control": "no-cache" },
          body: sse,
        });
      }
      if (url.includes("/api/asistente/hilos/demo-continuo")) {
        return req.respond({ status: 200, contentType: "application/json", body: JSON.stringify(mock.hilo) });
      }
      if (url.includes("/api/asistente/propuestas")) {
        return req.respond({ status: 200, contentType: "application/json", body: JSON.stringify(mock.propuestas) });
      }
      return req.continue();
    });
    await assistantPage.evaluateOnNewDocument((lang) => {
      if (lang === "en") localStorage.setItem("nemotel.idioma", "en");
      sessionStorage.setItem("nemotel.asistente.hilo", "demo-continuo");
    }, LANG);
    await assistantPage.goto(`${BASE_URL}/#asistente/conversacion`, { waitUntil: "networkidle2" });
    await assistantPage.waitForSelector(".as-prop", { timeout: 6000 });
    await waitReady(assistantPage, 650);

    await recordClip(
      assistantPage,
      "demo-05-asistente.mp4",
      async () => {
        await sleep(1200);
        const edgeChip = await findByTextPoint(assistantPage, ".as-nivel", "Edge");
        await smoothMove(assistantPage, edgeChip, 550);
        await sleep(1300);
        await moveAndClick(assistantPage, ".as-prop__botones .as-btn--primario", 620);
        await sleep(1050);
        await moveAndClick(assistantPage, ".as-prop__botones .as-btn--primario", 240);
        await sleep(600);
        await assistantPage.evaluate(() => {
          const log = document.querySelector(".as-log");
          if (log) log.scrollTop = log.scrollHeight;
        });
        await sleep(3600);
      },
      IS_EN ? 14 : 13.5,
    );
    await assistantPage.close();

    // Extraer 1 fotograma central de control visual de clips clave
    for (const clip of ["demo-02-seguridad.mp4", "demo-03-wireshark.mp4", "demo-05-asistente.mp4"]) {
      const src = path.join(DEMOS_DIR, clip);
      const outImg = path.join(PREVIEW_DIR, clip.replace(".mp4", "-mid.png"));
      runFfmpeg(["-ss", "5", "-i", src, "-frames:v", "1", outImg]);
    }
    console.log("✓ Fotogramas de verificación guardados en out/preview/");
  } finally {
    if (browser) await browser.close();
    backend.kill("SIGTERM");
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
