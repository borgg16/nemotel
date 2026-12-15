import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import PptxGenJS from "pptxgenjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PRES_DIR = path.resolve(__dirname, "..");
const REPO_DIR = path.resolve(PRES_DIR, "..");
const CAPTURES_DIR = path.join(REPO_DIR, "video-pitch", "public", "captures");
const DEMOS_DIR = path.join(REPO_DIR, "video-pitch", "public", "demos");
const ASSETS_DIR = path.join(PRES_DIR, "assets");
const OUT_PPTX = path.join(PRES_DIR, "NEMOTEL-Pitch-Inversores.pptx");

const C = {
  bg: "0D0D0D",
  surface: "1A1A19",
  tile: "141413",
  border: "2E2E2B",
  text: "F0EFEC",
  text2: "C3C2B7",
  text3: "8C8B82",
  accent: "9085E9",
  accentDim: "231F3D",
  gnb: "3987E5",
  core: "D95926",
  ue: "199E70",
  warn: "FAB219",
  crit: "D03B3B",
};

const FONT_SANS = "Calibri";
const FONT_MONO = "Liberation Mono";

const cap = (name) => path.join(CAPTURES_DIR, name);
const demo = (name) => path.join(DEMOS_DIR, name);
const asset = (name) => path.join(ASSETS_DIR, name);

const coverDataUri = (jpgPath) =>
  `data:image/jpeg;base64,${fs.readFileSync(jpgPath).toString("base64")}`;

const pptx = new PptxGenJS();
pptx.layout = "LAYOUT_WIDE"; // 13.333" x 7.5"
pptx.author = "Equipo NEMOTEL";
pptx.company = "NEMOTEL";
pptx.subject = "Pitch Deck Inversores — Consola Visual y Seguridad para 5G Privado";
pptx.title = "NEMOTEL · Pitch de Inversores (13 min)";
pptx.theme = { headFontFace: FONT_SANS, bodyFontFace: FONT_SANS };

function newBaseSlide(notesText) {
  const slide = pptx.addSlide();
  slide.background = { color: C.bg };
  if (notesText) slide.addNotes(notesText);
  return slide;
}

function addHeader(slide, { eyebrow, title, speaker, duration, slideNum, accentColor = C.accent }) {
  slide.addText(eyebrow.toUpperCase(), {
    x: 0.65,
    y: 0.34,
    w: 9.2,
    h: 0.28,
    fontFace: FONT_MONO,
    fontSize: 10.5,
    bold: true,
    color: accentColor,
    charSpacing: 1.5,
    margin: 0,
  });

  slide.addText(title, {
    x: 0.65,
    y: 0.62,
    w: 9.6,
    h: 0.48,
    fontFace: FONT_SANS,
    fontSize: 24.5,
    bold: true,
    color: C.text,
    margin: 0,
  });

  slide.addShape(pptx.ShapeType.roundRect, {
    x: 10.52,
    y: 0.42,
    w: 2.16,
    h: 0.42,
    rectRadius: 0.21,
    fill: { color: C.surface },
    line: { color: accentColor, width: 1.1 },
  });
  slide.addText(`${speaker} · ${duration}`, {
    x: 10.52,
    y: 0.42,
    w: 2.16,
    h: 0.42,
    fontFace: FONT_MONO,
    fontSize: 10.5,
    bold: true,
    color: C.text,
    align: "center",
    valign: "middle",
    margin: 0,
  });

  slide.addShape(pptx.ShapeType.line, {
    x: 0.65,
    y: 1.18,
    w: 12.03,
    h: 0,
    line: { color: C.border, width: 0.8 },
  });

  // Pie de página con isotipo oficial orbital
  slide.addImage({ path: asset("nemo-symbol-dark.png"), x: 0.65, y: 7.05, w: 0.22, h: 0.22 });
  slide.addText("NEMOTEL · El sistema operativo visual para las redes 5G privadas", {
    x: 0.94,
    y: 7.04,
    w: 8.5,
    h: 0.24,
    fontFace: FONT_SANS,
    fontSize: 9.5,
    color: C.text3,
    margin: 0,
  });
  slide.addText(`${String(slideNum).padStart(2, "0")} / 16`, {
    x: 11.4,
    y: 7.04,
    w: 1.28,
    h: 0.24,
    fontFace: FONT_MONO,
    fontSize: 9.5,
    color: C.text3,
    align: "right",
    margin: 0,
  });
}

function addCard(slide, { x, y, w, h, topColor, fillColor = C.surface, borderColor = C.border }) {
  slide.addShape(pptx.ShapeType.roundRect, {
    x,
    y,
    w,
    h,
    rectRadius: 0.08,
    fill: { color: fillColor },
    line: { color: borderColor, width: 1 },
  });
  if (topColor) {
    slide.addShape(pptx.ShapeType.rect, {
      x: x + 0.04,
      y,
      w: w - 0.08,
      h: 0.045,
      fill: { color: topColor },
      line: { color: topColor, width: 0 },
    });
  }
}

function addFramedCapture(slide, imgPath, { x, y, w, caption, borderColor = C.border }) {
  const h = (w * 9) / 16;
  slide.addShape(pptx.ShapeType.roundRect, {
    x: x - 0.04,
    y: y - 0.04,
    w: w + 0.08,
    h: h + 0.08,
    rectRadius: 0.08,
    fill: { color: C.tile },
    line: { color: borderColor, width: 1.2 },
  });
  slide.addImage({ path: imgPath, x, y, w, h });
  if (caption) {
    slide.addText(caption, {
      x,
      y: y + h + 0.07,
      w,
      h: 0.24,
      fontFace: FONT_MONO,
      fontSize: 8.8,
      color: C.text3,
      align: "center",
      margin: 0,
    });
  }
  return h;
}

function addFramedDemoVideo(slide, mp4Path, coverJpgPath, { x, y, w, caption, borderColor = C.accent, badge = "▶ Demo en vídeo" }) {
  const h = (w * 9) / 16;
  slide.addShape(pptx.ShapeType.roundRect, {
    x: x - 0.04,
    y: y - 0.04,
    w: w + 0.08,
    h: h + 0.08,
    rectRadius: 0.08,
    fill: { color: C.tile },
    line: { color: borderColor, width: 1.3 },
  });
  // Imagen base garantiza vista previa nítida en LibreOffice/PDF incluso si el visor no dibuja el poster del vídeo
  slide.addImage({ path: coverJpgPath, x, y, w, h });
  // Vídeo MP4 nativo embebido encima para reproducción interactiva en PowerPoint
  slide.addMedia({
    type: "video",
    path: mp4Path,
    cover: coverDataUri(coverJpgPath),
    x,
    y,
    w,
    h,
  });
  // Píldora flotante estilo Keynote
  const badgeW = 1.62;
  slide.addShape(pptx.ShapeType.roundRect, {
    x: x + w - badgeW - 0.12,
    y: y + 0.1,
    w: badgeW,
    h: 0.28,
    rectRadius: 0.14,
    fill: { color: C.bg, transparency: 14 },
    line: { color: borderColor, width: 1 },
  });
  slide.addText(badge, {
    x: x + w - badgeW - 0.12,
    y: y + 0.1,
    w: badgeW,
    h: 0.28,
    fontFace: FONT_MONO,
    fontSize: 8.5,
    bold: true,
    color: C.text,
    align: "center",
    valign: "middle",
    margin: 0,
  });
  if (caption) {
    slide.addText(caption, {
      x,
      y: y + h + 0.07,
      w,
      h: 0.24,
      fontFace: FONT_MONO,
      fontSize: 8.8,
      color: C.text3,
      align: "center",
      margin: 0,
    });
  }
  return h;
}

// ============================================================================
// SLIDE 1 · PORTADA (Borja · 0:15)
// ============================================================================
{
  const slide = newBaseSlide(
    "BORJA (0:15): Saludo breve mientras orbita el satélite del logo igual que en el vídeo. «Buenos días, somos Borja, Edison, Jacobs y Raúl. Esto es NEMOTEL: el sistema operativo visual para operar, proteger y automatizar redes 5G privadas.» Relevo directo a diapositiva 2."
  );

  // GIF animado del logo con halo radial suave sobre #0D0D0D (sin bordes rígidos)
  slide.addImage({ path: asset("nemotel-logo-orbit.gif"), x: 3.16, y: 0.72, w: 7.0, h: 3.27 });

  slide.addText("El sistema operativo visual para las redes 5G privadas.", {
    x: 1.2,
    y: 4.1,
    w: 10.93,
    h: 0.55,
    fontFace: FONT_SANS,
    fontSize: 28,
    bold: true,
    color: C.text,
    align: "center",
    margin: 0,
  });

  slide.addText("Observabilidad en tiempo real · Seguridad UE explicable · Trazabilidad Wireshark · IA soberana Edge–Cloud", {
    x: 1.3,
    y: 4.72,
    w: 10.73,
    h: 0.35,
    fontFace: FONT_SANS,
    fontSize: 13.5,
    color: C.text2,
    align: "center",
    margin: 0,
  });

  slide.addShape(pptx.ShapeType.roundRect, {
    x: 2.15,
    y: 5.65,
    w: 9.03,
    h: 0.76,
    rectRadius: 0.12,
    fill: { color: C.surface },
    line: { color: C.border, width: 1 },
  });
  slide.addText("Borja (Salud)   ·   Edison (Logs)   ·   Jacobs (Seguridad UE)   ·   Raúl (Asistente IA)", {
    x: 2.25,
    y: 5.73,
    w: 8.83,
    h: 0.32,
    fontFace: FONT_SANS,
    fontSize: 12.5,
    bold: true,
    color: C.text,
    align: "center",
    margin: 0,
  });
  slide.addText("RONDA PRE-SEED · €450K  |  PITCH DE INVERSORES · 13 MIN", {
    x: 2.25,
    y: 6.06,
    w: 8.83,
    h: 0.25,
    fontFace: FONT_MONO,
    fontSize: 9.5,
    color: C.accent,
    align: "center",
    margin: 0,
  });
}

// ============================================================================
// SLIDE 2 · PROBLEMA (Borja · 0:45) — Hook idéntico al Acto 1 del vídeo
// ============================================================================
{
  const slide = newBaseSlide(
    "BORJA (0:45): Reproducir el hook del vídeo: «Las fábricas, puertos y hospitales están desplegando 5G privado, pero cuando algo falla a las 3 AM operarlas exige 8 terminales abiertas y gigabytes de ruido sin puente entre radio, core y seguridad.» Citar +2.000 redes privadas (GSA) y la directiva NIS2."
  );
  addHeader(slide, {
    eyebrow: "01 · El punto ciego del 5G privado",
    title: "Demasiado crítico para ir a ciegas.",
    speaker: "Borja",
    duration: "0:45",
    slideNum: 2,
    accentColor: C.crit,
  });

  const pains = [
    {
      kpi: "8 terminales",
      color: C.crit,
      title: "Fragmentación operativa a las 3 AM",
      body: "Para diagnosticar un corte hay que cruzar tmux, docker logs, Prometheus, Grafana y PCAPs manuales de tshark.",
      foot: "Tiempo medio de aislamiento: horas en lugar de segundos.",
    },
    {
      kpi: "Sin puente",
      color: C.warn,
      title: "Ceguera entre RAN, Core y SecOps",
      body: "El gNB conoce el RNTI radio, el Core gestiona sesiones PDU y los logs guardan el IMSI. Ninguna consola los correlaciona en un clic.",
      foot: "Las alertas genéricas no dicen qué dispositivo ni por qué.",
    },
    {
      kpi: "Root + NIS2",
      color: C.gnb,
      title: "Paneles inseguros y cajas negras",
      body: "Las suites de operadora cuestan cientos de miles de euros, y los paneles DIY suelen pedir sudo en la API web sin auditoría.",
      foot: "Directiva UE NIS2 exige evidencias e informes trazables.",
    },
  ];

  pains.forEach((p, i) => {
    const x = 0.65 + i * 4.11;
    addCard(slide, { x, y: 1.44, w: 3.81, h: 4.1, topColor: p.color });
    slide.addText(p.kpi, {
      x: x + 0.26,
      y: 1.7,
      w: 3.29,
      h: 0.44,
      fontFace: FONT_MONO,
      fontSize: 22,
      bold: true,
      color: p.color,
      margin: 0,
    });
    slide.addText(p.title, {
      x: x + 0.26,
      y: 2.24,
      w: 3.29,
      h: 0.54,
      fontFace: FONT_SANS,
      fontSize: 15.5,
      bold: true,
      color: C.text,
      margin: 0,
    });
    slide.addText(p.body, {
      x: x + 0.26,
      y: 2.88,
      w: 3.29,
      h: 1.55,
      fontFace: FONT_SANS,
      fontSize: 12.5,
      color: C.text2,
      valign: "top",
      margin: 0,
    });
    slide.addShape(pptx.ShapeType.line, {
      x: x + 0.26,
      y: 4.7,
      w: 3.29,
      h: 0,
      line: { color: C.border, width: 0.8 },
    });
    slide.addText(p.foot, {
      x: x + 0.26,
      y: 4.82,
      w: 3.29,
      h: 0.55,
      fontFace: FONT_SANS,
      fontSize: 11,
      bold: true,
      color: C.text,
      margin: 0,
    });
  });

  // Franja inferior estilo terminal Acto 1 + dato real GSA/NIS2
  addCard(slide, { x: 0.65, y: 5.74, w: 12.03, h: 1.12, fillColor: C.tile, borderColor: C.crit });
  slide.addText(
    "13:02:11 [PHY1-NR] pusch_snr=4.2dB  ·  [amf] [E] Registration Reject cause=11  ·  tshark gnb_ngap.pcap",
    {
      x: 0.88,
      y: 5.84,
      w: 11.57,
      h: 0.26,
      fontFace: FONT_MONO,
      fontSize: 9.5,
      color: C.crit,
      margin: 0,
    }
  );
  slide.addText(
    "Dato real del mercado: Más de 2.000 organizaciones operan redes móviles privadas (>100 k€) según GSA, mientras los entornos Open RAN / Open5GS carecen de una consola unificada lista para producción y cumplimiento NIS2.",
    {
      x: 0.88,
      y: 6.14,
      w: 11.57,
      h: 0.58,
      fontFace: FONT_SANS,
      fontSize: 11.5,
      color: C.text2,
      valign: "middle",
      margin: 0,
    }
  );
}

// ============================================================================
// SLIDE 3 · SOLUCIÓN (Borja · 0:40)
// ============================================================================
{
  const slide = newBaseSlide(
    "BORJA (0:40): NEMOTEL resuelve esto reuniendo 6 módulos en una sola web nativa (~250 ms de carga, cero compilación Node en runtime). Señalar la captura real de Resumen: en 3 segundos ves si la red está Sana, el mapa de direcciones N2/N3/N6 y «Qué mirar ahora»."
  );
  addHeader(slide, {
    eyebrow: "02 · La Solución",
    title: "NEMOTEL: una consola de precisión para toda la pila 5G",
    speaker: "Borja",
    duration: "0:40",
    slideNum: 3,
    accentColor: C.accent,
  });

  const pillars = [
    {
      tag: "PRINCIPIO 01",
      title: "Una sola verdad en servidor",
      body: "Contratos Pydantic estrictos y estados de 6 niveles. «Sin datos» jamás se pinta en verde.",
      color: C.gnb,
    },
    {
      tag: "PRINCIPIO 02",
      title: "De la alerta al paquete en 2 clics",
      body: "Cada aviso en Resumen, Salud o Seguridad UE enlaza a la línea exacta de log y al árbol Wireshark.",
      color: C.ue,
    },
    {
      tag: "PRINCIPIO 03",
      title: "Web sin root + IA con permiso",
      body: "Defensa en 6 capas sin privilegios en la API y asistente Edge–Cloud bajo aprobación humana.",
      color: C.accent,
    },
  ];

  pillars.forEach((p, idx) => {
    const y = 1.48 + idx * 1.78;
    addCard(slide, { x: 0.65, y, w: 4.55, h: 1.6, topColor: p.color });
    slide.addText(p.tag, {
      x: 0.85,
      y: y + 0.16,
      w: 4.15,
      h: 0.24,
      fontFace: FONT_MONO,
      fontSize: 9.5,
      bold: true,
      color: p.color,
      margin: 0,
    });
    slide.addText(p.title, {
      x: 0.85,
      y: y + 0.42,
      w: 4.15,
      h: 0.34,
      fontFace: FONT_SANS,
      fontSize: 15,
      bold: true,
      color: C.text,
      margin: 0,
    });
    slide.addText(p.body, {
      x: 0.85,
      y: y + 0.8,
      w: 4.15,
      h: 0.68,
      fontFace: FONT_SANS,
      fontSize: 11.5,
      color: C.text2,
      margin: 0,
    });
  });

  addFramedCapture(slide, cap("01-resumen-2560.jpg"), {
    x: 5.48,
    y: 1.54,
    w: 7.15,
    borderColor: C.accent,
    caption: "Captura real · Pestaña Resumen: estado global, topología, direcciones N2/N3/N6 y avisos",
  });

  const stats = [
    ["~250 ms", "Carga nativa", C.gnb],
    ["6 módulos", "Auto-descubiertos", C.accent],
    ["ES / EN", "Bilingüe + WCAG AA", C.ue],
    ["--mock", "Demo en < 2 min", C.core],
  ];
  stats.forEach(([k, lbl, col], i) => {
    const x = 5.48 + i * 1.81;
    addCard(slide, { x, y: 6.02, w: 1.72, h: 0.8, fillColor: C.tile, borderColor: C.border });
    slide.addText(k, {
      x,
      y: 6.1,
      w: 1.72,
      h: 0.32,
      fontFace: FONT_MONO,
      fontSize: 13.5,
      bold: true,
      color: col,
      align: "center",
      margin: 0,
    });
    slide.addText(lbl, {
      x,
      y: 6.44,
      w: 1.72,
      h: 0.25,
      fontFace: FONT_SANS,
      fontSize: 10,
      color: C.text2,
      align: "center",
      margin: 0,
    });
  });
}

// ============================================================================
// SLIDE 4 · PRODUCTO 1/4: ARQUITECTURA Y SALUD (Borja · 0:45) + DEMO VÍDEO 01
// ============================================================================
{
  const slide = newBaseSlide(
    "BORJA (0:45): [Clic en ▶ Demo en vídeo de navegación Resumen → Salud → Conexión → Laboratorio mientras hablas]. Cuatro tarjetas (gNB OCUDU, Core Open5GS con 12 procesos, UEs srsUE y Host) alimentadas en una lectura atómica cada 1 s desde Prometheus, WebSocket del gNB y docker exec del SMF."
  );
  addHeader(slide, {
    eyebrow: "03 · Producto (1/4) · Arquitectura y Módulo Salud",
    title: "De cuatro fuentes aisladas a un snapshot único cada segundo",
    speaker: "Borja",
    duration: "0:45",
    slideNum: 4,
    accentColor: C.gnb,
  });

  const nodes = [
    { name: "UE (srsUE)", sub: "Radio ZMQ / RF", col: C.ue },
    { name: "gNB (OCUDU)", sub: "WebSocket · N2/N3", col: C.gnb },
    { name: "Open5GS Core", sub: "AMF · SMF · UPF (N6)", col: C.core },
    { name: "Prometheus", sub: "5 s · 24 h local", col: C.accent },
  ];
  nodes.forEach((n, i) => {
    const x = 0.65 + i * 3.05;
    addCard(slide, { x, y: 1.38, w: 2.8, h: 0.86, topColor: n.col, fillColor: C.tile });
    slide.addText(n.name, {
      x: x + 0.14,
      y: 1.5,
      w: 2.52,
      h: 0.3,
      fontFace: FONT_SANS,
      fontSize: 13,
      bold: true,
      color: n.col,
      margin: 0,
    });
    slide.addText(n.sub, {
      x: x + 0.14,
      y: 1.82,
      w: 2.52,
      h: 0.28,
      fontFace: FONT_MONO,
      fontSize: 9.5,
      color: C.text2,
      margin: 0,
    });
    if (i < 3) {
      slide.addText("→", {
        x: x + 2.8,
        y: 1.58,
        w: 0.25,
        h: 0.4,
        fontFace: FONT_SANS,
        fontSize: 16,
        bold: true,
        color: C.text3,
        align: "center",
        margin: 0,
      });
    }
  });

  addFramedDemoVideo(slide, demo("demo-01-navegacion.mp4"), cap("02-salud-estado-2560.jpg"), {
    x: 0.65,
    y: 2.46,
    w: 7.45,
    borderColor: C.gnb,
    caption: "Demo en vídeo · Navegación en vivo: Resumen → Salud → Conexión y red → Laboratorio",
  });

  addCard(slide, { x: 8.35, y: 2.46, w: 4.33, h: 4.34, topColor: C.warn });
  slide.addText("Validado contra el laboratorio real", {
    x: 8.58,
    y: 2.66,
    w: 3.88,
    h: 0.36,
    fontFace: FONT_SANS,
    fontSize: 15.5,
    bold: true,
    color: C.text,
    margin: 0,
  });
  slide.addText(
    "Las pruebas unitarias no ven los fallos de hardware. Al conectar OCUDU + Open5GS reales detectamos y resolvimos:",
    {
      x: 8.58,
      y: 3.04,
      w: 3.88,
      h: 0.56,
      fontFace: FONT_SANS,
      fontSize: 11,
      color: C.text2,
      margin: 0,
    }
  );

  const lessons = [
    ["Salto de reloj NTP", "Prometheus descartaba muestras; ventana de 2 h fuera de orden."],
    ["PUSCH vs PUCCH (ZMQ)", "El SNR útil en radio ZMQ viaja en PUSCH (~3 dB), no PUCCH."],
    ["gNB con exec()", "process-exporter fallaba al reclasificar; añadido --recheck."],
    ["Core = 12 procesos", "Padre 5gc + 11 hijos reales, verificando N2/N3 y N6/ogstun."],
  ];
  lessons.forEach(([t, d], idx) => {
    const y = 3.72 + idx * 0.74;
    slide.addShape(pptx.ShapeType.roundRect, {
      x: 8.58,
      y,
      w: 3.88,
      h: 0.64,
      rectRadius: 0.06,
      fill: { color: C.tile },
      line: { color: C.border, width: 0.8 },
    });
    slide.addText(t, {
      x: 8.72,
      y: y + 0.06,
      w: 3.6,
      h: 0.24,
      fontFace: FONT_MONO,
      fontSize: 10,
      bold: true,
      color: C.gnb,
      margin: 0,
    });
    slide.addText(d, {
      x: 8.72,
      y: y + 0.3,
      w: 3.6,
      h: 0.3,
      fontFace: FONT_SANS,
      fontSize: 10,
      color: C.text2,
      margin: 0,
    });
  });
}

// ============================================================================
// SLIDE 5 · PRODUCTO 1b: CONTROL SIN ROOT Y MAPA (Borja · 0:40) + DEMO VÍDEO 04
// ============================================================================
{
  const slide = newBaseSlide(
    "BORJA (0:40): Cómo arrancamos y paramos toda la red 5G sin darle root jamás al navegador ni a la IA: 6 capas de defensa hasta scripts/lab.sh en terminal con sudo -k. Enseñar la secuencia verificada de arranque (~14-15 s) y el Mapa interactivo (▶ Demo en vídeo a ×2). Ceder el paso a Edison."
  );
  addHeader(slide, {
    eyebrow: "03 · Producto (1b) · Control Rootless y Topología",
    title: "Arranque en 9 pasos y cero privilegios root en la web",
    speaker: "Borja",
    duration: "0:40",
    slideNum: 5,
    accentColor: C.ue,
  });

  addFramedCapture(slide, cap("03-salud-laboratorio-2560.jpg"), {
    x: 0.65,
    y: 1.5,
    w: 5.95,
    borderColor: C.ue,
    caption: "Captura real · #salud/laboratorio: secuencia Core → gNB → UE",
  });

  addFramedDemoVideo(slide, demo("demo-04-mapa.mp4"), cap("10-mapa-2560.jpg"), {
    x: 6.85,
    y: 1.5,
    w: 5.83,
    borderColor: C.gnb,
    caption: "Demo en vídeo · #mapa: plano interactivo gNB ↔ UE en tiempo real",
  });

  addCard(slide, { x: 0.65, y: 5.34, w: 12.03, h: 1.48, topColor: C.ue });
  slide.addText("Arquitectura de control sin privilegios (6 capas de seguridad por diseño)", {
    x: 0.88,
    y: 5.48,
    w: 11.5,
    h: 0.3,
    fontFace: FONT_SANS,
    fontSize: 13.5,
    bold: true,
    color: C.text,
    margin: 0,
  });

  const layers = [
    ["1. Host local", "Anti DNS-rebinding"],
    ["2. Cabecera", "X-Nemotel anti-CSRF"],
    ["3. Token R7", "Enlazado por sesión"],
    ["4. Lista cerrada", "Sin shell ni texto libre"],
    ["5. Terminal sudo -k", "scripts/lab.sh presencial"],
    ["6. Auditoría", "pasos.jsonl verificable"],
  ];
  layers.forEach(([l, sub], i) => {
    const x = 0.88 + i * 1.94;
    slide.addShape(pptx.ShapeType.roundRect, {
      x,
      y: 5.9,
      w: 1.84,
      h: 0.78,
      rectRadius: 0.06,
      fill: { color: C.tile },
      line: { color: C.border, width: 0.8 },
    });
    slide.addText(l, {
      x: x + 0.06,
      y: 5.98,
      w: 1.72,
      h: 0.26,
      fontFace: FONT_MONO,
      fontSize: 9.5,
      bold: true,
      color: C.ue,
      align: "center",
      margin: 0,
    });
    slide.addText(sub, {
      x: x + 0.06,
      y: 6.26,
      w: 1.72,
      h: 0.32,
      fontFace: FONT_SANS,
      fontSize: 9.5,
      color: C.text2,
      align: "center",
      margin: 0,
    });
  });
}

// ============================================================================
// SLIDE 6 · PRODUCTO 2/4: LOGS Y WIRESHARK (Edison · 1:15) + DEMO VÍDEO 03
// ============================================================================
{
  const slide = newBaseSlide(
    "EDISON (1:15): Mostrar el corazón de diagnóstico: Logs y Capturas Wireshark [clic en ▶ Demo en vídeo derecha]. Destacar la cifra real: un gnb.log de 41,9 MB se lee en 0,16 s gracias a la lectura incremental. Enseñar los 12 filtros rápidos que se aplican a la vez al log y a tshark -Y sobre PCAP, el árbol tshark -V y la copia directa de orden Wireshark."
  );
  addHeader(slide, {
    eyebrow: "03 · Producto (2/4) · Módulo Logs y Capturas PCAP",
    title: "41,9 MB de trazas leídos en 0,16 s y salto directo a Wireshark",
    speaker: "Edison",
    duration: "1:15",
    slideNum: 6,
    accentColor: C.gnb,
  });

  const logKpis = [
    ["0,16 s", "para 41,9 MB de gnb.log\n(antes 1,8 s por 8 MB)", C.gnb],
    ["12 filtros", "sincronizados entre logs\ny capturas PCAP (tshark -Y)", C.accent],
    ["×N", "agrupación de repetidos +\nsesiones guardadas Logs/old/", C.ue],
  ];
  logKpis.forEach(([k, d, col], i) => {
    const x = 0.65 + i * 4.11;
    addCard(slide, { x, y: 1.4, w: 3.81, h: 1.14, topColor: col });
    slide.addText(k, {
      x: x + 0.2,
      y: 1.54,
      w: 1.38,
      h: 0.84,
      fontFace: FONT_MONO,
      fontSize: 18,
      bold: true,
      color: col,
      valign: "middle",
      margin: 0,
    });
    slide.addText(d, {
      x: x + 1.62,
      y: 1.54,
      w: 2.02,
      h: 0.84,
      fontFace: FONT_SANS,
      fontSize: 11,
      color: C.text2,
      valign: "middle",
      margin: 0,
    });
  });

  addFramedCapture(slide, cap("08-logs-registros-2560.jpg"), {
    x: 0.65,
    y: 2.74,
    w: 5.82,
    borderColor: C.gnb,
    caption: "Captura real · #logs/registros: lectura incremental y ETag",
  });

  addFramedDemoVideo(slide, demo("demo-03-wireshark.mp4"), cap("09-logs-capturas-2560.jpg"), {
    x: 6.86,
    y: 2.74,
    w: 5.82,
    borderColor: C.accent,
    caption: "Demo en vídeo · #logs/capturas: tshark -V y orden Wireshark",
  });

  addCard(slide, { x: 0.65, y: 6.38, w: 12.03, h: 0.5, fillColor: C.tile, borderColor: C.border });
  slide.addText(
    "Fallos reales destapados en 1 clic durante el piloto: rechazo IPv6 en el UPF · FATAL del core al reiniciar · NGReset · CPU sin gobernador performance.",
    {
      x: 0.85,
      y: 6.42,
      w: 11.63,
      h: 0.42,
      fontFace: FONT_SANS,
      fontSize: 11.5,
      bold: true,
      color: C.text2,
      valign: "middle",
      margin: 0,
    }
  );
}

// ============================================================================
// SLIDE 7 · PRODUCTO 3/4: SEGURIDAD UE EXPLICABLE (Jacobs · 1:15) + DEMO VÍDEO 02
// ============================================================================
{
  const slide = newBaseSlide(
    "JACOBS (1:15): Explicar el módulo Seguridad UE [clic en ▶ Demo en vídeo arriba derecha]. NEMOTEL calcula riesgo 0–100 con tres reglas transparentes, abre el visor Evidencia con la línea exacta de ue.log y permite simular ataques iperf3 o limitar/bloquear/liberar el UE pidiendo sudo en terminal segura (sin sudo en la web). Relevo a Raúl."
  );
  addHeader(slide, {
    eyebrow: "03 · Producto (3/4) · Módulo Seguridad UE",
    title: "Seguridad explicable (0–100), evidencia al byte y contención",
    speaker: "Jacobs",
    duration: "1:15",
    slideNum: 7,
    accentColor: C.crit,
  });

  addCard(slide, { x: 0.65, y: 1.44, w: 5.25, h: 5.36, topColor: C.crit });
  slide.addText("Motor de puntuación explicable (0–100)", {
    x: 0.88,
    y: 1.64,
    w: 4.8,
    h: 0.34,
    fontFace: FONT_SANS,
    fontSize: 15,
    bold: true,
    color: C.text,
    margin: 0,
  });

  const rules = [
    ["Exceso subida vs. p95 del UE", "×3 → +35 pts   |   ×6 → +60 pts", C.warn],
    ["Tormenta de señalización", "5/min → +25 pts   |   10/min → +40 pts", C.warn],
    ["Fallos de registro repetidos", "3/min → +30 pts   |   6/min → +50 pts", C.crit],
  ];
  rules.forEach(([r, pts, col], idx) => {
    const y = 2.08 + idx * 0.72;
    slide.addShape(pptx.ShapeType.roundRect, {
      x: 0.88,
      y,
      w: 4.79,
      h: 0.6,
      rectRadius: 0.06,
      fill: { color: C.tile },
      line: { color: C.border, width: 0.8 },
    });
    slide.addText(r, {
      x: 1.02,
      y: y + 0.06,
      w: 4.5,
      h: 0.24,
      fontFace: FONT_SANS,
      fontSize: 11.5,
      bold: true,
      color: C.text,
      margin: 0,
    });
    slide.addText(pts, {
      x: 1.02,
      y: y + 0.3,
      w: 4.5,
      h: 0.24,
      fontFace: FONT_MONO,
      fontSize: 10,
      color: col,
      margin: 0,
    });
  });

  slide.addText("Contención, simulador y políticas graduables", {
    x: 0.88,
    y: 4.35,
    w: 4.8,
    h: 0.3,
    fontFace: FONT_SANS,
    fontSize: 13.5,
    bold: true,
    color: C.text,
    margin: 0,
  });

  const secBullets = [
    "• Políticas: Solo avisar · Semiautomática · Automática.",
    "• Acciones reales (limitar a 1 Mb/s, bloquear, liberar) con doble pulsación.",
    "• Nuevo: limitar/bloquear/liberar y simulador iperf3 piden contraseña en terminal segura (sin sudo en la web).",
    "• Identidad UE resiliente incluso con ue.log > 2 MB.",
  ];
  slide.addText(secBullets.join("\n"), {
    x: 0.88,
    y: 4.7,
    w: 4.79,
    h: 1.95,
    fontFace: FONT_SANS,
    fontSize: 11.5,
    color: C.text2,
    valign: "top",
    margin: 0,
  });

  addFramedDemoVideo(slide, demo("demo-02-seguridad.mp4"), cap("05-seguridad-ues-2560.jpg"), {
    x: 6.18,
    y: 1.44,
    w: 6.5,
    borderColor: C.crit,
    caption: "Demo en vídeo · UE 4603 (riesgo 90/100) y apertura de Evidencia",
  });

  addCard(slide, { x: 6.18, y: 5.5, w: 6.5, h: 1.3, fillColor: C.tile, borderColor: C.accent });
  const evW = 1.95;
  slide.addImage({ path: cap("06-seguridad-evidencia-2560.jpg"), x: 6.3, y: 5.6, w: evW, h: (evW * 9) / 16 });
  slide.addText("Visor de Evidencia + trazabilidad NIS2", {
    x: 8.42,
    y: 5.64,
    w: 4.1,
    h: 0.28,
    fontFace: FONT_SANS,
    fontSize: 12.5,
    bold: true,
    color: C.accent,
    margin: 0,
  });
  slide.addText(
    "Cada punto sumado enlaza a las líneas exactas de ue.log, muestra del gNB y orden ejecutada en auditoría.",
    {
      x: 8.42,
      y: 5.95,
      w: 4.1,
      h: 0.72,
      fontFace: FONT_SANS,
      fontSize: 11,
      color: C.text2,
      margin: 0,
    }
  );
}

// ============================================================================
// SLIDE 8 · PRODUCTO 4/4: ASISTENTE IA EDGE–FOG–CLOUD (Raúl · 1:15) + DEMO VÍDEO 05
// ============================================================================
{
  const slide = newBaseSlide(
    "RAÚL (1:15): Presentar el Asistente de IA sobre LangGraph y el continuo Cloud → Fog → Edge [clic en ▶ Demo en vídeo derecha]. Destacar qwen3.5:9b local (9/9 en 21 s, 8 GB GPU), filtro alcance (6/6 + 8/8), corrección anti-alucinaciones y doble confirmación humana interrupt(). Relevo a Jacobs."
  );
  addHeader(slide, {
    eyebrow: "03 · Producto (4/4) · Módulo Asistente IA Soberano",
    title: "La IA propone y conmuta al Edge; la persona siempre aprueba",
    speaker: "Raúl",
    duration: "1:15",
    slideNum: 8,
    accentColor: C.accent,
  });

  addCard(slide, { x: 0.65, y: 1.44, w: 5.35, h: 1.85, topColor: C.accent });
  slide.addText("Continuo resiliente Cloud → Fog → Edge (Ollama)", {
    x: 0.85,
    y: 1.58,
    w: 4.95,
    h: 0.28,
    fontFace: FONT_SANS,
    fontSize: 13,
    bold: true,
    color: C.text,
    margin: 0,
  });

  const tiers = [
    ["CLOUD", "qwen3.5:32b", "SIN ENLACE", C.crit],
    ["FOG", "qwen3.5:14b", "DISPONIBLE", C.warn],
    ["EDGE LOCAL", "qwen3.5:9b", "ACTIVO · 21 s", C.ue],
  ];
  tiers.forEach(([name, mod, st, col], i) => {
    const x = 0.85 + i * 1.72;
    const cardW = 1.52;
    slide.addShape(pptx.ShapeType.roundRect, {
      x,
      y: 1.96,
      w: cardW,
      h: 1.15,
      rectRadius: 0.06,
      fill: { color: C.tile },
      line: { color: col, width: 1.2 },
    });
    slide.addText(name, {
      x: x + 0.04,
      y: 2.04,
      w: cardW - 0.08,
      h: 0.24,
      fontFace: FONT_MONO,
      fontSize: 9.5,
      bold: true,
      color: col,
      align: "center",
      margin: 0,
    });
    slide.addText(mod, {
      x: x + 0.04,
      y: 2.34,
      w: cardW - 0.08,
      h: 0.26,
      fontFace: FONT_MONO,
      fontSize: 9.2,
      color: C.text,
      align: "center",
      margin: 0,
    });
    slide.addText(st, {
      x: x + 0.04,
      y: 2.7,
      w: cardW - 0.08,
      h: 0.26,
      fontFace: FONT_MONO,
      fontSize: 8.5,
      bold: true,
      color: col,
      align: "center",
      margin: 0,
    });
    if (i < 2) {
      slide.addText("→", {
        x: x + cardW,
        y: 2.32,
        w: 0.2,
        h: 0.36,
        fontFace: FONT_SANS,
        fontSize: 13,
        bold: true,
        color: C.text3,
        align: "center",
        margin: 0,
      });
    }
  });

  addCard(slide, { x: 0.65, y: 3.48, w: 5.35, h: 3.32, topColor: C.ue });
  slide.addText("Guardarraíles verificados del agente LangGraph", {
    x: 0.85,
    y: 3.66,
    w: 4.95,
    h: 0.3,
    fontFace: FONT_SANS,
    fontSize: 13.5,
    bold: true,
    color: C.text,
    margin: 0,
  });

  const aiPoints = [
    ["Filtro de alcance", "6/6 preguntas ajenas rechazadas y 8/8 de red aceptadas."],
    ["Anti-alucinaciones", "Si inventa una cifra sin llamar a herramientas, se autocorrige."],
    ["interrupt() humano", "El LLM jamás ejecuta rutas críticas: pide doble clic + token."],
    ["Modelo Edge 9B", "9/9 aciertos en 21 s y cabe en 8 GB VRAM (vs 57 s en modo R1)."],
  ];
  aiPoints.forEach(([k, v], i) => {
    const y = 4.06 + i * 0.66;
    slide.addText(`▸ ${k}:`, {
      x: 0.85,
      y,
      w: 1.78,
      h: 0.52,
      fontFace: FONT_MONO,
      fontSize: 10,
      bold: true,
      color: C.accent,
      valign: "top",
      margin: 0,
    });
    slide.addText(v, {
      x: 2.65,
      y,
      w: 3.18,
      h: 0.54,
      fontFace: FONT_SANS,
      fontSize: 11,
      color: C.text2,
      valign: "top",
      margin: 0,
    });
  });

  addFramedDemoVideo(slide, demo("demo-05-asistente.mp4"), cap("11-asistente-propuesta-2560.jpg"), {
    x: 6.26,
    y: 1.54,
    w: 6.42,
    borderColor: C.accent,
    caption: "Demo en vídeo · Conmutación Edge + aprobación humana verificada",
  });
}

// ============================================================================
// SLIDE 9 · VENTAJA COMPETITIVA / MOAT (Jacobs · 1:00)
// ============================================================================
{
  const slide = newBaseSlide(
    "JACOBS (1:00): Cerrar por qué nadie más combina estas 4 ventajas en una sola pieza ligera. Compararlo frente a las cajas negras telco y los paneles DIY. Ceder el paso a Edison para Mercado y Competencia."
  );
  addHeader(slide, {
    eyebrow: "04 · Ventaja Competitiva (Moat)",
    title: "Cuatro barreras de ingeniería difíciles de replicar",
    speaker: "Jacobs",
    duration: "1:00",
    slideNum: 9,
    accentColor: C.ue,
  });

  const moats = [
    {
      num: "01",
      title: "Seguridad UE explicable y trazable (NIS2-ready)",
      body: "No es un «anomaly score» opaco. Cada punto enlaza a su regla YAML, muestra del gNB y línea de log exacta, listo para auditorías industriales y portuarias bajo NIS2.",
      col: C.crit,
    },
    {
      num: "02",
      title: "IA soberana que sobrevive sin Internet",
      body: "Mientras los copilotos cloud mueren al caer la fibra, el continuo Cloud → Fog → Edge sigue diagnosticando en local con Ollama y memoria compartida.",
      col: C.accent,
    },
    {
      num: "03",
      title: "Zero-trust en el plano de control (Rootless)",
      body: "6 capas de defensa: la API jamás tiene root. Tanto lab.sh como simular.sh y la contención de UEs delegan la elevación a terminal presencial con token.",
      col: C.ue,
    },
    {
      num: "04",
      title: "Agnóstico de hardware y vendible en 2 minutos",
      body: "Corre sobre stacks Open RAN / Open5GS / OCUDU y cuenta con --mock coherente para demos comerciales inmediatas y despliegue ligero (~250 ms).",
      col: C.gnb,
    },
  ];

  moats.forEach((m, i) => {
    const colIdx = i % 2;
    const rowIdx = Math.floor(i / 2);
    const x = 0.65 + colIdx * 6.12;
    const y = 1.48 + rowIdx * 2.66;
    addCard(slide, { x, y, w: 5.91, h: 2.42, topColor: m.col });
    slide.addText(m.num, {
      x: x + 0.25,
      y: y + 0.22,
      w: 0.72,
      h: 0.45,
      fontFace: FONT_MONO,
      fontSize: 22,
      bold: true,
      color: m.col,
      margin: 0,
    });
    slide.addText(m.title, {
      x: x + 1.0,
      y: y + 0.24,
      w: 4.68,
      h: 0.45,
      fontFace: FONT_SANS,
      fontSize: 15.5,
      bold: true,
      color: C.text,
      margin: 0,
    });
    slide.addText(m.body, {
      x: x + 0.25,
      y: y + 0.88,
      w: 5.4,
      h: 1.32,
      fontFace: FONT_SANS,
      fontSize: 12.5,
      color: C.text2,
      valign: "top",
      margin: 0,
    });
  });
}

// ============================================================================
// SLIDE 10 · MERCADO TAM / SAM / SOM (Edison · 1:00)
// ============================================================================
{
  const slide = newBaseSlide(
    "EDISON (1:00): Tamaño de oportunidad con cifras reales contrastadas. Global 5G privado: $3,9B–$5,3B (2025), $5,9B–$7,2B (2026) y >$22B hacia 2030 (CAGR 36%–50%+). +2.000 redes privadas reales registradas por GSA. SAM Europa/open-stack y SOM inicial 150–250 centros."
  );
  addHeader(slide, {
    eyebrow: "05 · Mercado (TAM · SAM · SOM)",
    title: "Un mercado de $5,9B–$7,2B en 2026 creciendo >36 % anual",
    speaker: "Edison",
    duration: "1:00",
    slideNum: 10,
    accentColor: C.gnb,
  });

  addCard(slide, { x: 0.65, y: 1.44, w: 6.45, h: 4.55, topColor: C.gnb });
  slide.addText("Mercado global de redes 5G privadas (USD miles de millones)", {
    x: 0.88,
    y: 1.6,
    w: 6.0,
    h: 0.3,
    fontFace: FONT_SANS,
    fontSize: 13.5,
    bold: true,
    color: C.text,
    margin: 0,
  });

  slide.addChart(
    pptx.ChartType.bar,
    [
      {
        name: "TAM Global 5G Privado ($B USD)",
        labels: ["2025", "2026E", "2027E", "2028E", "2029E", "2030E"],
        values: [4.5, 6.5, 9.4, 13.6, 19.6, 26.5],
      },
    ],
    {
      x: 0.85,
      y: 2.0,
      w: 6.05,
      h: 3.45,
      barDir: "col",
      chartColors: [C.gnb],
      chartArea: { fill: { color: C.tile }, border: { color: C.border, pt: 1 } },
      plotArea: { fill: { color: C.tile } },
      showLegend: false,
      showTitle: false,
      showValue: true,
      dataLabelColor: C.text,
      dataLabelFontFace: FONT_MONO,
      dataLabelFontSize: 10,
      dataLabelPosition: "outEnd",
      dataLabelFormatCode: "0.0",
      catAxisLabelColor: C.text,
      catAxisLabelFontFace: FONT_MONO,
      catAxisLabelFontSize: 10,
      valAxisLabelColor: C.text2,
      valAxisLabelFontFace: FONT_MONO,
      valAxisLabelFontSize: 9.5,
      valGridLine: { color: C.border, size: 0.75 },
      valAxisMinVal: 0,
      valAxisMaxVal: 30,
      valAxisMajorUnit: 5,
    }
  );
  slide.addText("Fuentes: Grand View Research ($3,9B 2025), Mordor ($4,3–5,3B), Fortune BI (>36%–50% CAGR hasta 2030).", {
    x: 0.88,
    y: 5.56,
    w: 6.0,
    h: 0.34,
    fontFace: FONT_SANS,
    fontSize: 9.5,
    color: C.text3,
    margin: 0,
  });

  const funnel = [
    {
      tag: "TAM · GLOBAL",
      val: "$5,9B – $7,2B (2026)",
      desc: "Software, núcleo, RAN y servicios de operación privada 5G en industria, puertos, defensa y salud (>2.000 despliegues GSA >100 k€).",
      col: C.gnb,
    },
    {
      tag: "SAM · EUROPA + OPEN RAN / INTEGRABLES",
      val: "€780M – €1,1B / año",
      desc: "Capa de observabilidad, seguridad y operación sobre despliegues Open5GS, O-RAN y redes de campus reguladas bajo NIS2 (Alemania, Francia, España).",
      col: C.accent,
    },
    {
      tag: "SOM · FOCO INICIAL (24–36 MESES)",
      val: "€12M – €18M ARR alcanzable",
      desc: "150–250 centros entre labs I+D/universidades, puertos españoles (Algeciras, Valencia, Barcelona), plantas piloto e integradores medianos.",
      col: C.ue,
    },
  ];
  funnel.forEach((f, idx) => {
    const y = 1.44 + idx * 1.56;
    addCard(slide, { x: 7.35, y, w: 5.33, h: 1.42, topColor: f.col });
    slide.addText(f.tag, {
      x: 7.56,
      y: y + 0.14,
      w: 4.9,
      h: 0.24,
      fontFace: FONT_MONO,
      fontSize: 9.5,
      bold: true,
      color: f.col,
      margin: 0,
    });
    slide.addText(f.val, {
      x: 7.56,
      y: y + 0.38,
      w: 4.9,
      h: 0.34,
      fontFace: FONT_MONO,
      fontSize: 16,
      bold: true,
      color: C.text,
      margin: 0,
    });
    slide.addText(f.desc, {
      x: 7.56,
      y: y + 0.75,
      w: 4.9,
      h: 0.58,
      fontFace: FONT_SANS,
      fontSize: 10.5,
      color: C.text2,
      margin: 0,
    });
  });

  addCard(slide, { x: 0.65, y: 6.14, w: 12.03, h: 0.72, fillColor: C.tile, borderColor: C.border });
  slide.addText(
    "Catalizadores reales: Espectro local europeo (3,7–4,2 GHz y 26 GHz) · Automatización industrial (AGVs, puertos) · Cumplimiento obligatorio NIS2 en infraestructuras críticas.",
    {
      x: 0.88,
      y: 6.24,
      w: 11.57,
      h: 0.52,
      fontFace: FONT_SANS,
      fontSize: 11.5,
      bold: true,
      color: C.text2,
      valign: "middle",
      margin: 0,
    }
  );
}

// ============================================================================
// SLIDE 11 · COMPETENCIA (Edison · 1:00)
// ============================================================================
{
  const slide = newBaseSlide(
    "EDISON (1:00): Comparar NEMOTEL con Nokia NDAC, Ericsson EP5G, Celona, HPE Athonet/Druid y Amarisoft/OSS. Destacar el hueco claro que cubrimos. Relevo a Jacobs para Modelo de Negocio."
  );
  addHeader(slide, {
    eyebrow: "06 · Panorama Competitivo",
    title: "Ni caja negra de operadora ni diez terminales sueltas",
    speaker: "Edison",
    duration: "1:00",
    slideNum: 11,
    accentColor: C.warn,
  });

  const headerStyle = {
    fill: { color: C.tile },
    color: C.text,
    bold: true,
    fontFace: FONT_MONO,
    fontSize: 10,
    align: "center",
    valign: "middle",
  };
  const cellBase = {
    fill: { color: C.surface },
    color: C.text2,
    fontFace: FONT_SANS,
    fontSize: 10.5,
    align: "center",
    valign: "middle",
  };
  const nemotelCell = {
    fill: { color: C.accentDim },
    color: C.text,
    bold: true,
    fontFace: FONT_SANS,
    fontSize: 10.5,
    align: "center",
    valign: "middle",
  };

  const rows = [
    [
      { text: "Solución", options: { ...headerStyle, align: "left" } },
      { text: "Modelo / Despliegue", options: headerStyle },
      { text: "Sin Lock-in RAN/Core", options: headerStyle },
      { text: "Trazabilidad PCAP/Log", options: headerStyle },
      { text: "Seguridad UE Explicable", options: headerStyle },
      { text: "IA Edge Offline", options: headerStyle },
    ],
    [
      { text: "Nokia NDAC / Ericsson EP5G", options: { ...cellBase, align: "left", bold: true, color: C.text } },
      { text: "Llave en mano · Alto TCO", options: cellBase },
      { text: "No (hardware propio)", options: { ...cellBase, color: C.crit } },
      { text: "Limitada / soporte", options: cellBase },
      { text: "Caja negra", options: cellBase },
      { text: "No", options: { ...cellBase, color: C.crit } },
    ],
    [
      { text: "Celona (5G LAN)", options: { ...cellBase, align: "left", bold: true, color: C.text } },
      { text: "NaaS por AP · SaaS cloud", options: cellBase },
      { text: "Parcial (APs propios)", options: cellBase },
      { text: "Panel IT abstracto", options: cellBase },
      { text: "Políticas QoS/VLAN", options: cellBase },
      { text: "Dependiente cloud", options: cellBase },
    ],
    [
      { text: "HPE Athonet / Druid Raemis", options: { ...cellBase, align: "left", bold: true, color: C.text } },
      { text: "Core software / GreenLake", options: cellBase },
      { text: "Sí (solo capa Core)", options: { ...cellBase, color: C.ue } },
      { text: "Externa (Wireshark manual)", options: cellBase },
      { text: "Básica / alertas SIM", options: cellBase },
      { text: "No incluida", options: { ...cellBase, color: C.crit } },
    ],
    [
      { text: "Amarisoft / Open5GS puro", options: { ...cellBase, align: "left", bold: true, color: C.text } },
      { text: "Licencia I+D o OSS crudo", options: cellBase },
      { text: "Sí (máxima flexibilidad)", options: { ...cellBase, color: C.ue } },
      { text: "Manual (CLI / tmux)", options: cellBase },
      { text: "No viene de serie", options: { ...cellBase, color: C.crit } },
      { text: "No", options: { ...cellBase, color: C.crit } },
    ],
    [
      { text: "NEMOTEL", options: { ...nemotelCell, align: "left", color: C.accent, fontSize: 12 } },
      { text: "Consola Open-Core B2B", options: nemotelCell },
      { text: "Sí (Open5GS / O-RAN)", options: { ...nemotelCell, color: C.ue } },
      { text: "2 clics a log y tshark", options: { ...nemotelCell, color: C.ue } },
      { text: "Motor 0–100 + Evidencia", options: { ...nemotelCell, color: C.ue } },
      { text: "Sí (Cloud→Fog→Edge)", options: { ...nemotelCell, color: C.ue } },
    ],
  ];

  slide.addTable(rows, {
    x: 0.65,
    y: 1.48,
    w: 12.03,
    colW: [2.55, 2.15, 1.85, 1.95, 1.9, 1.63],
    rowH: [0.55, 0.72, 0.72, 0.72, 0.72, 0.82],
    border: { type: "solid", color: C.border, pt: 1 },
  });

  addCard(slide, { x: 0.65, y: 5.95, w: 12.03, h: 0.86, fillColor: C.tile, borderColor: C.accent });
  slide.addText(
    "Posicionamiento clave: No competimos fabricando antenas ni sustituyendo el core Open5GS/OCUDU; somos el plano de operación, seguridad explicable e IA que convierte esas redes abiertas en infraestructura operable por cualquier equipo.",
    {
      x: 0.88,
      y: 6.06,
      w: 11.57,
      h: 0.64,
      fontFace: FONT_SANS,
      fontSize: 12,
      color: C.text,
      valign: "middle",
      margin: 0,
    }
  );
}

// ============================================================================
// SLIDE 12 · MODELO DE NEGOCIO (Jacobs · 1:00)
// ============================================================================
{
  const slide = newBaseSlide(
    "JACOBS (1:00): Cómo ganamos dinero con modelo B2B Open-Core. Adopción gratuita en universidades/labs (Community), suscripción por emplazamiento para plantas y campus (Pro Site 490 €/mes) y Enterprise multi-sitio/NIS2 (1.800 €/mes) más marca blanca para integradores. Relevo a Raúl."
  );
  addHeader(slide, {
    eyebrow: "07 · Modelo de Negocio",
    title: "Software B2B recurrente por emplazamiento + canal integrador",
    speaker: "Jacobs",
    duration: "1:00",
    slideNum: 12,
    accentColor: C.ue,
  });

  const tiers = [
    {
      name: "COMMUNITY / LAB",
      price: "0 € / mes",
      target: "Universidades, investigadores y prueba con --mock",
      col: C.text3,
      items: [
        "• Consola completa 1 sitio / 1 gNB",
        "• Salud + Mapa + Logs básicos",
        "• Modo demo sin hardware",
        "• Embudo orgánico de talento y prescripción",
      ],
    },
    {
      name: "PRO SITE",
      price: "490 € / mes",
      target: "Fábricas, almacenes y campus piloto (facturación anual)",
      col: C.gnb,
      items: [
        "• Multi-UE y retención histórica 90 días",
        "• Motor Seguridad UE + Evidencias PCAP",
        "• Asistente IA Edge local (Ollama)",
        "• Soporte SLA 8×5 y actualizaciones",
      ],
    },
    {
      name: "ENTERPRISE & NIS2",
      price: "1.800 € / mes",
      target: "Puertos, hospitales, defensa e infraestructuras críticas",
      col: C.accent,
      items: [
        "• Gestión multi-emplazamiento y RBAC/polkit",
        "• Auditoría SQLite inalterable e informes NIS2",
        "• Continuo Cloud → Fog → Edge completo",
        "• Licencia OEM / marca blanca para integradores",
      ],
    },
  ];

  tiers.forEach((t, i) => {
    const x = 0.65 + i * 4.11;
    addCard(slide, {
      x,
      y: 1.46,
      w: 3.81,
      h: 4.15,
      topColor: t.col,
      borderColor: i === 2 ? C.accent : C.border,
    });
    slide.addText(t.name, {
      x: x + 0.24,
      y: 1.66,
      w: 3.33,
      h: 0.28,
      fontFace: FONT_MONO,
      fontSize: 10.5,
      bold: true,
      color: t.col,
      margin: 0,
    });
    slide.addText(t.price, {
      x: x + 0.24,
      y: 2.0,
      w: 3.33,
      h: 0.48,
      fontFace: FONT_MONO,
      fontSize: 24,
      bold: true,
      color: C.text,
      margin: 0,
    });
    slide.addText(t.target, {
      x: x + 0.24,
      y: 2.52,
      w: 3.33,
      h: 0.56,
      fontFace: FONT_SANS,
      fontSize: 11,
      color: C.text2,
      margin: 0,
    });
    slide.addShape(pptx.ShapeType.line, {
      x: x + 0.24,
      y: 3.16,
      w: 3.33,
      h: 0,
      line: { color: C.border, width: 0.8 },
    });
    slide.addText(t.items.join("\n"), {
      x: x + 0.24,
      y: 3.3,
      w: 3.33,
      h: 2.1,
      fontFace: FONT_SANS,
      fontSize: 11.5,
      color: C.text,
      valign: "top",
      margin: 0,
    });
  });

  addCard(slide, { x: 0.65, y: 5.82, w: 12.03, h: 1.0, fillColor: C.tile, borderColor: C.ue });
  const ueStats = [
    ["~85 %", "Margen bruto software (IA Edge corre en GPU del cliente)"],
    ["6.000 – 21.600 €", "ACV medio por emplazamiento (expansión por nº de celdas/sitios)"],
    ["Integradores SI", "Modelo partner: 20–25 % rev-share para escalar sin fuerza comercial pesada"],
  ];
  ueStats.forEach(([k, txt], i) => {
    const x = 0.88 + i * 3.98;
    slide.addText(k, {
      x,
      y: 5.92,
      w: 3.7,
      h: 0.34,
      fontFace: FONT_MONO,
      fontSize: 14,
      bold: true,
      color: C.ue,
      margin: 0,
    });
    slide.addText(txt, {
      x,
      y: 6.28,
      w: 3.7,
      h: 0.44,
      fontFace: FONT_SANS,
      fontSize: 10.5,
      color: C.text2,
      margin: 0,
    });
  });
}

// ============================================================================
// SLIDE 13 · TRACCIÓN Y VALIDACIÓN REAL (Raúl · 0:40) — Estilo Bento Acto 5 del vídeo
// ============================================================================
{
  const slide = newBaseSlide(
    "RAÚL (0:40): Mostrar el Bento Grid de validación técnica real (mismo estilo del Acto 5 del vídeo): 932 pruebas (94 % cobertura), 50 perfiles de beta testers, 4 revisiones ECC, 0 hallazgos de complejidad en Archify y 8 fallos físicos cazados en el laboratorio real."
  );
  addHeader(slide, {
    eyebrow: "08 · Tracción y Validación Técnica",
    title: "No es un concepto: probado en red 5G real y auditado al detalle",
    speaker: "Raúl",
    duration: "0:40",
    slideNum: 13,
    accentColor: C.ue,
  });

  const bento = [
    ["932 pruebas", "94 % de cobertura + CI", "Suite automatizada Python y contratos Pydantic + JS.", C.ue],
    ["50 perfiles", "Campaña Beta Testers", "Validado con perfiles RAN, Core, Wireshark, SecOps y QA.", C.warn],
    ["4 auditorías", "Revisión ECC estricta", "Seguridad, FastAPI, accesibilidad WCAG 2.2 AA y navegador.", C.accent],
    ["0 hallazgos", "Complejidad Archify", "Arquitectura modular limpia y 5 diagramas sincronizados.", C.gnb],
    ["8 fallos reales", "Cazados en campo", "NTP, PUSCH ZMQ, process-exporter, IPv6 UPF y CPU gov.", C.core],
    ["~250 ms", "UX lista para vender", "Bilingüe ES/EN, URL compartible y modo --mock en < 2 min.", C.ue],
  ];

  bento.forEach(([kpi, title, desc, col], i) => {
    const colIdx = i % 3;
    const rowIdx = Math.floor(i / 3);
    const x = 0.65 + colIdx * 4.11;
    const y = 1.48 + rowIdx * 2.66;
    addCard(slide, { x, y, w: 3.81, h: 2.4, topColor: col });
    slide.addText(kpi, {
      x: x + 0.24,
      y: y + 0.22,
      w: 3.33,
      h: 0.48,
      fontFace: FONT_MONO,
      fontSize: 23,
      bold: true,
      color: col,
      margin: 0,
    });
    slide.addText(title, {
      x: x + 0.24,
      y: y + 0.78,
      w: 3.33,
      h: 0.36,
      fontFace: FONT_SANS,
      fontSize: 15,
      bold: true,
      color: C.text,
      margin: 0,
    });
    slide.addText(desc, {
      x: x + 0.24,
      y: y + 1.24,
      w: 3.33,
      h: 0.92,
      fontFace: FONT_SANS,
      fontSize: 11.5,
      color: C.text2,
      margin: 0,
    });
  });
}

// ============================================================================
// SLIDE 14 · GTM Y PROYECCIÓN FINANCIERA (Raúl · 0:40)
// ============================================================================
{
  const slide = newBaseSlide(
    "RAÚL (0:40): Go-To-Market en 3 fases (Labs/universidades -> Puertos e industria 4.0 con presión NIS2 -> Canal integradores en Europa) y proyección bottom-up Año 1 a Año 3 (55 k€ -> 340 k€ -> 1,18 M€ ARR)."
  );
  addHeader(slide, {
    eyebrow: "09 · Go-To-Market (GTM) y Proyección",
    title: "De laboratorios y pilotos NIS2 a escala vía integradores",
    speaker: "Raúl",
    duration: "0:40",
    slideNum: 14,
    accentColor: C.accent,
  });

  const gtmPhases = [
    {
      phase: "FASE 1 · MESES 1–9 · VALIDACIÓN",
      title: "Labs 5G, universidades y demostradores",
      body: "Adopción Community + 3 pilotos pagados en entornos Open5GS/OCUDU. Cero fricción comercial gracias al modo --mock.",
      col: C.gnb,
    },
    {
      phase: "FASE 2 · MESES 10–20 · TRACCIÓN B2B",
      title: "Puertos, industria 4.0 y cumplimiento NIS2",
      body: "Conversión a Pro/Enterprise (490–1.800 €/mes) en polos industriales españoles y europeos (Algeciras, Valencia, automoción).",
      col: C.ue,
    },
    {
      phase: "FASE 3 · MESES 21–36 · ESCALA CANAL",
      title: "Integradores de sistemas y OEMs O-RAN",
      body: "Licencia embebida / marca blanca junto a integradores de red privada (Alemania, Francia, España) como capa estándar.",
      col: C.accent,
    },
  ];

  gtmPhases.forEach((g, i) => {
    const y = 1.48 + i * 1.78;
    addCard(slide, { x: 0.65, y, w: 5.75, h: 1.6, topColor: g.col });
    slide.addText(g.phase, {
      x: 0.86,
      y: y + 0.16,
      w: 5.33,
      h: 0.24,
      fontFace: FONT_MONO,
      fontSize: 9.5,
      bold: true,
      color: g.col,
      margin: 0,
    });
    slide.addText(g.title, {
      x: 0.86,
      y: y + 0.42,
      w: 5.33,
      h: 0.34,
      fontFace: FONT_SANS,
      fontSize: 14.5,
      bold: true,
      color: C.text,
      margin: 0,
    });
    slide.addText(g.body, {
      x: 0.86,
      y: y + 0.8,
      w: 5.33,
      h: 0.68,
      fontFace: FONT_SANS,
      fontSize: 11,
      color: C.text2,
      margin: 0,
    });
  });

  addCard(slide, { x: 6.65, y: 1.48, w: 6.03, h: 5.16, topColor: C.accent });
  slide.addText("Proyección ARR bottom-up (miles de € · hipótesis de negocio)", {
    x: 6.88,
    y: 1.66,
    w: 5.58,
    h: 0.32,
    fontFace: FONT_SANS,
    fontSize: 13.5,
    bold: true,
    color: C.text,
    margin: 0,
  });

  slide.addChart(
    pptx.ChartType.bar,
    [
      {
        name: "ARR estimado (k€)",
        labels: ["Año 1 (6 sitios)", "Año 2 (28 sitios)", "Año 3 (82 sitios)"],
        values: [55, 340, 1180],
      },
    ],
    {
      x: 6.85,
      y: 2.08,
      w: 5.63,
      h: 3.4,
      barDir: "col",
      chartColors: [C.accent],
      chartArea: { fill: { color: C.tile }, border: { color: C.border, pt: 1 } },
      plotArea: { fill: { color: C.tile } },
      showLegend: false,
      showTitle: false,
      showValue: true,
      dataLabelColor: C.text,
      dataLabelFontFace: FONT_MONO,
      dataLabelFontSize: 11,
      dataLabelPosition: "outEnd",
      catAxisLabelColor: C.text,
      catAxisLabelFontFace: FONT_MONO,
      catAxisLabelFontSize: 10,
      valAxisLabelColor: C.text2,
      valAxisLabelFontFace: FONT_MONO,
      valAxisLabelFontSize: 9.5,
      valGridLine: { color: C.border, size: 0.75 },
      valAxisMinVal: 0,
      valAxisMaxVal: 1400,
      valAxisMajorUnit: 200,
    }
  );

  slide.addText(
    "Desglose Año 3: 52 sitios Pro (490 €/mes) + 30 sitios Enterprise (1.800 €/mes) + paquetes integrador ≈ 1,18 M€ ARR (conservador frente al SOM).",
    {
      x: 6.88,
      y: 5.64,
      w: 5.58,
      h: 0.76,
      fontFace: FONT_SANS,
      fontSize: 10.5,
      color: C.text2,
      margin: 0,
    }
  );
}

// ============================================================================
// SLIDE 15 · EQUIPO Y RONDA PRE-SEED (Raúl · 0:30)
// ============================================================================
{
  const slide = newBaseSlide(
    "RAÚL (0:30): Presentar al equipo técnico dueño de cada capa (Borja, Edison, Jacobs y Raúl) y la solicitud financiera: ronda Pre-Seed de 450.000 € ampliable vía subvención pública española no dilutiva CDTI NEOTEC (250–325 k€), para 18 meses de runway."
  );
  addHeader(slide, {
    eyebrow: "10 · Equipo y Ronda Pre-Seed",
    title: "Equipo dueño de toda la pila + €450k Pre-Seed (18 meses)",
    speaker: "Raúl",
    duration: "0:30",
    slideNum: 15,
    accentColor: C.gnb,
  });

  const team = [
    ["Borja", "Salud · Infraestructura & Lab", "Contratos, Prometheus, snapshots 1 s, rootless control y arquitectura.", C.gnb],
    ["Edison", "Logs · PCAP & Wireshark", "Lectura incremental (41,9 MB/0,16 s), tshark -V y análisis forense.", C.ue],
    ["Jacobs", "Seguridad UE & Contención", "Motor de riesgo 0–100, simulador iperf3, evidencias y hardening.", C.crit],
    ["Raúl", "IA Agéntica Edge–Cloud", "LangGraph, continuo Ollama, filtro de alcance y control humano.", C.accent],
  ];
  team.forEach(([name, role, desc, col], i) => {
    const x = 0.65 + i * 3.07;
    addCard(slide, { x, y: 1.46, w: 2.82, h: 2.38, topColor: col });
    slide.addText(name, {
      x: x + 0.2,
      y: 1.66,
      w: 2.42,
      h: 0.36,
      fontFace: FONT_SANS,
      fontSize: 18,
      bold: true,
      color: C.text,
      margin: 0,
    });
    slide.addText(role, {
      x: x + 0.2,
      y: 2.04,
      w: 2.42,
      h: 0.38,
      fontFace: FONT_MONO,
      fontSize: 9.5,
      bold: true,
      color: col,
      margin: 0,
    });
    slide.addText(desc, {
      x: x + 0.2,
      y: 2.5,
      w: 2.42,
      h: 1.15,
      fontFace: FONT_SANS,
      fontSize: 11,
      color: C.text2,
      margin: 0,
    });
  });

  addCard(slide, { x: 0.65, y: 4.12, w: 5.5, h: 2.68, topColor: C.accent });
  slide.addText("RONDA PRE-SEED", {
    x: 0.88,
    y: 4.28,
    w: 5.04,
    h: 0.26,
    fontFace: FONT_MONO,
    fontSize: 10,
    bold: true,
    color: C.accent,
    margin: 0,
  });
  slide.addText("450.000 €", {
    x: 0.88,
    y: 4.58,
    w: 5.04,
    h: 0.56,
    fontFace: FONT_MONO,
    fontSize: 30,
    bold: true,
    color: C.text,
    margin: 0,
  });
  slide.addText(
    "+ Apalancamiento no dilutivo CDTI NEOTEC (hasta 250–325 k€, 70–85 % subvencionable en EBTs españolas).",
    {
      x: 0.88,
      y: 5.24,
      w: 5.04,
      h: 0.6,
      fontFace: FONT_SANS,
      fontSize: 11.5,
      color: C.ue,
      bold: true,
      margin: 0,
    }
  );
  slide.addText("Runway objetivo: 18 meses hasta Serie Seed (~340 k€ ARR).", {
    x: 0.88,
    y: 5.95,
    w: 5.04,
    h: 0.52,
    fontFace: FONT_SANS,
    fontSize: 11.5,
    color: C.text2,
    margin: 0,
  });

  addCard(slide, { x: 6.4, y: 4.12, w: 6.28, h: 2.68, topColor: C.ue });
  slide.addText("Uso de fondos e hitos a 18 meses", {
    x: 6.64,
    y: 4.28,
    w: 5.8,
    h: 0.34,
    fontFace: FONT_SANS,
    fontSize: 14.5,
    bold: true,
    color: C.text,
    margin: 0,
  });

  const alloc = [
    ["50 % Producto e I+D", "Multi-UE (GNU Radio broker), radio RF real, polkit e IA Edge.", 0.5, C.gnb],
    ["30 % GTM e Integradores", "Primeros 10 clientes B2B (puertos/industria) y canal partner.", 0.3, C.ue],
    ["20 % Seguridad y Ops", "Certificación NIS2, pruebas en laboratorio RF y soporte.", 0.2, C.accent],
  ];
  alloc.forEach(([lbl, sub, ratio, col], i) => {
    const y = 4.74 + i * 0.65;
    slide.addText(lbl, {
      x: 6.64,
      y,
      w: 2.15,
      h: 0.26,
      fontFace: FONT_MONO,
      fontSize: 10,
      bold: true,
      color: col,
      margin: 0,
    });
    slide.addShape(pptx.ShapeType.roundRect, {
      x: 8.85,
      y: y + 0.04,
      w: 3.55,
      h: 0.16,
      rectRadius: 0.08,
      fill: { color: C.tile },
      line: { color: C.border, width: 0.5 },
    });
    slide.addShape(pptx.ShapeType.roundRect, {
      x: 8.85,
      y: y + 0.04,
      w: 3.55 * ratio,
      h: 0.16,
      rectRadius: 0.08,
      fill: { color: col },
      line: { color: col, width: 0 },
    });
    slide.addText(sub, {
      x: 6.64,
      y: y + 0.28,
      w: 5.78,
      h: 0.26,
      fontFace: FONT_SANS,
      fontSize: 10,
      color: C.text2,
      margin: 0,
    });
  });
}

// ============================================================================
// SLIDE 16 · CIERRE (Raúl 0:10 + Borja 0:10)
// ============================================================================
{
  const slide = newBaseSlide(
    "RAÚL (0:10) + BORJA (0:10): Mientras vuelve el logo animado del vídeo, Raúl cierra: «El 5G privado ya tiene la velocidad. Con NEMOTEL, por fin tiene el control.» Borja remata: «Tenemos la consola lista tanto en laboratorio real como en modo --mock en menos de 2 minutos. Gracias; quedamos a vuestra disposición para preguntas o ver la demo.»"
  );

  // GIF animado idéntico al cierre Act6Close del vídeo
  slide.addImage({ path: asset("nemotel-logo-orbit.gif"), x: 3.16, y: 0.68, w: 7.0, h: 3.27 });

  slide.addText("El 5G privado ya tiene la velocidad.\nCon NEMOTEL, por fin tiene el control.", {
    x: 1.2,
    y: 4.02,
    w: 10.93,
    h: 0.96,
    fontFace: FONT_SANS,
    fontSize: 28,
    bold: true,
    color: C.text,
    align: "center",
    margin: 0,
  });

  slide.addShape(pptx.ShapeType.roundRect, {
    x: 2.8,
    y: 5.24,
    w: 7.73,
    h: 0.68,
    rectRadius: 0.34,
    fill: { color: C.surface },
    line: { color: C.accent, width: 1.2 },
  });
  slide.addText("Turno de preguntas y demo en directo (--mock o laboratorio real)", {
    x: 2.9,
    y: 5.24,
    w: 7.53,
    h: 0.68,
    fontFace: FONT_SANS,
    fontSize: 13.5,
    bold: true,
    color: C.accent,
    align: "center",
    valign: "middle",
    margin: 0,
  });

  slide.addText("OPEN5GS  ·  OCUDU GNB  ·  ZEROMQ / RF  ·  TSHARK / WIRESHARK  ·  LANGGRAPH EDGE–CLOUD AI", {
    x: 1.0,
    y: 6.45,
    w: 11.33,
    h: 0.3,
    fontFace: FONT_MONO,
    fontSize: 10,
    color: C.text3,
    align: "center",
    margin: 0,
  });
}

await pptx.writeFile({ fileName: OUT_PPTX });
const mb = (fs.statSync(OUT_PPTX).size / (1024 * 1024)).toFixed(2);
console.log(`✓ Presentación generada en ${OUT_PPTX} (${mb} MB)`);
