import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import puppeteer from "puppeteer-core";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PITCH_DIR = path.resolve(__dirname, "..");
const REPO_DIR = path.resolve(PITCH_DIR, "..");
const LANG = process.argv.find((a) => a.startsWith("--lang="))?.split("=")[1] === "en" ? "en" : "es";
const OUT_DIR = path.join(PITCH_DIR, "public", LANG === "en" ? "captures-en" : "captures");
const PORT = 8095;
const BASE_URL = `http://127.0.0.1:${PORT}`;
const CHROME_PATH = "/usr/bin/google-chrome";

fs.mkdirSync(OUT_DIR, { recursive: true });

async function waitForServer(url, timeoutMs = 15000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(`${url}/api/health`);
      if (res.ok) return;
    } catch {
      // retry
    }
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error(`El servidor NEMOTEL no respondió en ${url} tras ${timeoutMs} ms`);
}

function startBackend() {
  const uvicorn = path.join(REPO_DIR, "backend", ".venv", "bin", "uvicorn");
  const child = spawn(uvicorn, ["app.main:app", "--host", "127.0.0.1", "--port", String(PORT)], {
    cwd: path.join(REPO_DIR, "backend"),
    env: { ...process.env, NEMOTEL_SOURCE: "mock", NEMOTEL_PORT: String(PORT) },
    stdio: ["ignore", "pipe", "pipe"],
  });
  return child;
}

const HIDE_MOCK_PILLS_CSS = `
  .topbar [title*="fuente de ejemplo"],
  .topbar [title*="sample source"],
  .su-chips .chip--info,
  .lg .pagina__der .chip:first-child {
    display: none !important;
  }
`;

async function waitReady(page, extraWaitMs = 500) {
  await page.evaluate(async () => {
    await document.fonts.ready;
  });
  await page
    .waitForFunction(() => document.querySelectorAll(".skeleton").length === 0, { timeout: 8000 })
    .catch(() => {});
  await new Promise((r) => setTimeout(r, extraWaitMs));
}

async function gotoAndCapture(page, hash, filename, beforeShot) {
  await page.goto(`${BASE_URL}/#${hash}`, { waitUntil: "networkidle2" });
  await page.addStyleTag({ content: HIDE_MOCK_PILLS_CSS });
  await waitReady(page, 600);
  if (beforeShot) await beforeShot(page);
  await page.evaluate(() => {
    if (document.activeElement instanceof HTMLElement && !document.activeElement.closest("dialog")) {
      document.activeElement.blur();
    }
  });
  const dest = path.join(OUT_DIR, filename);
  await page.screenshot({ path: dest, type: "png" });
  const sizeKb = Math.round(fs.statSync(dest).size / 1024);
  console.log(`✓ ${filename} (${sizeKb} KB)`);
}

function mockAssistantPayload(lang = "es") {
  const nowIso = new Date().toISOString();
  const isEn = lang === "en";
  return {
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
        {
          rol: "herramienta",
          nombre: "panorama_seguridad",
          texto: "",
        },
        {
          rol: "herramienta",
          nombre: "diagnosticar_logs",
          texto: "",
        },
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
      pendiente: {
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
      },
    },
    propuestas: {
      disponible: true,
      propuestas: [],
    },
  };
}

async function main() {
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
    await page.setViewport({ width: 1920, height: 1080, deviceScaleFactor: 2 });
    if (LANG === "en") {
      await page.evaluateOnNewDocument(() => {
        localStorage.setItem("nemotel.idioma", "en");
      });
    }

    await gotoAndCapture(page, "resumen", "01-resumen.png");
    await gotoAndCapture(page, "salud/estado", "02-salud-estado.png");
    await gotoAndCapture(page, "salud/laboratorio", "03-salud-laboratorio.png");
    await gotoAndCapture(page, "salud/conexion", "04-salud-conexion.png");

    await gotoAndCapture(page, "seguridad-ue/ues", "05-seguridad-ues.png", async (p) => {
      await p.evaluate(() => {
        const btn = document.querySelector('button.su-ue[data-ue="ue-4603"]') || document.querySelector("button.su-ue");
        btn?.click();
      });
      await new Promise((r) => setTimeout(r, 450));
    });

    await gotoAndCapture(page, "seguridad-ue/ues", "06-seguridad-evidencia.png", async (p) => {
      await p.evaluate(() => {
        const btn = document.querySelector('button.su-ue[data-ue="ue-4603"]');
        btn?.click();
      });
      await new Promise((r) => setTimeout(r, 350));
      await p.evaluate((label) => {
        const evBtn = Array.from(document.querySelectorAll("button")).find((b) => b.textContent?.includes(label));
        evBtn?.click();
      }, LANG === "en" ? "Evidence" : "Evidencia");
      await new Promise((r) => setTimeout(r, 500));
    });
    // Cerrar cualquier diálogo modal antes de las siguientes capturas
    await page.evaluate(() => {
      document.querySelectorAll("dialog[open]").forEach((d) => d.close());
    });

    await gotoAndCapture(page, "seguridad-ue/ajustes", "07-seguridad-politicas.png");
    await gotoAndCapture(page, "logs/registros?nivel=warning", "08-logs-registros.png");
    await gotoAndCapture(page, "logs/capturas", "09-logs-capturas.png", async (p) => {
      await new Promise((r) => setTimeout(r, 700));
    });
    await gotoAndCapture(page, "mapa", "10-mapa.png", async (p) => {
      await new Promise((r) => setTimeout(r, 600));
    });

    // Asistente con estado continuo Edge-Cloud + propuesta pendiente real en una pestaña limpia
    const assistantMock = mockAssistantPayload(LANG);
    const assistantPage = await browser.newPage();
    await assistantPage.setViewport({ width: 1920, height: 1080, deviceScaleFactor: 2 });
    await assistantPage.setRequestInterception(true);
    assistantPage.on("request", (req) => {
      const url = req.url();
      if (url.includes("/api/asistente/estado")) {
        return req.respond({ status: 200, contentType: "application/json", body: JSON.stringify(assistantMock.estado) });
      }
      if (url.includes("/api/asistente/hilos/demo-continuo")) {
        return req.respond({ status: 200, contentType: "application/json", body: JSON.stringify(assistantMock.hilo) });
      }
      if (url.includes("/api/asistente/propuestas")) {
        return req.respond({ status: 200, contentType: "application/json", body: JSON.stringify(assistantMock.propuestas) });
      }
      return req.continue();
    });
    await assistantPage.evaluateOnNewDocument((lang) => {
      if (lang === "en") localStorage.setItem("nemotel.idioma", "en");
      sessionStorage.setItem("nemotel.asistente.hilo", "demo-continuo");
    }, LANG);
    await gotoAndCapture(assistantPage, "asistente/conversacion", "11-asistente-propuesta.png", async (p) => {
      await p.waitForSelector(".as-prop", { timeout: 5000 }).catch(() => {});
      await new Promise((r) => setTimeout(r, 700));
    });
    await assistantPage.close();
  } finally {
    if (browser) await browser.close();
    backend.kill("SIGTERM");
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
