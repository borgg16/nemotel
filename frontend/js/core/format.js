// Formato de números, unidades y fechas en español de España (coma decimal, hora de 24 h).
import { locale, t } from "./i18n.js";


const NBSP = " "; // espacio que no se parte entre el número y su unidad

const nf = new Intl.NumberFormat(locale(), { maximumFractionDigits: 2 });
const nf1 = new Intl.NumberFormat(locale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 });

/** 6.96 → "6,96" */
export const fmt = (value) => nf.format(value);

/** 26.4 → "26,4"; 0 → "0,0" (siempre un decimal, para columnas que deben alinearse) */
export const fmt1 = (value) => nf1.format(value);

/** ("87", "%") → "87 %" con espacio fino que no se parte */
export function withUnit(text, unit) {
  return unit ? `${text}${NBSP}${unit}` : text;
}

/**
 * Tasa de datos a partir de Mb/s: por debajo de 1 Mb/s se muestra en kb/s para que el tráfico
 * pequeño (un ping son unos pocos kb/s) no aparezca como «0,0 Mb/s».
 * 28.9 → "28,9 Mb/s"; 0.0123 → "12 kb/s"; 0.0004 → "<1 kb/s"; 0 → "0 kb/s"; null → "—"
 */
export function fmtRate(mbps) {
  if (typeof mbps !== "number") return "—";
  if (mbps >= 1) return withUnit(fmt1(mbps), "Mb/s");
  const kbps = Math.round(mbps * 1000);
  if (kbps === 0 && mbps > 0) return withUnit("<1", "kb/s");
  return withUnit(String(kbps), "kb/s");
}

/** Texto de un indicador de la API: número con unidad, texto tal cual o "—" si no hay valor. */
export function fmtValue(indicator) {
  const value = indicator.value;
  if (value === null || value === undefined) return "—";
  if (typeof value === "string") return value;
  if (indicator.unit === "Mb/s") return fmtRate(value);
  // «1 UE», no «1 UEs»: las unidades que son un recuento van en singular con un 1
  const unidad = value === 1 && SINGULAR[indicator.unit] ? SINGULAR[indicator.unit] : indicator.unit;
  return withUnit(fmt(value), unidad);
}

const SINGULAR = { UEs: "UE", sesiones: "sesión", procesos: "proceso" };

/** Tiempo transcurrido: "hace 2 s", "hace 3 min", "hace 1 h". */
export function ago(sinceMs, nowMs = Date.now()) {
  const s = Math.max(0, Math.round((nowMs - sinceMs) / 1000));
  if (s < 60) return t("hace {n} s", { n: s });
  const m = Math.floor(s / 60);
  if (m < 60) return t("hace {n} min", { n: m });
  return t("hace {n} h", { n: Math.floor(m / 60) });
}

/** Fecha ISO en UTC sin milésimas: 2026-12-02T10:00:03Z */
export function utc(ts) {
  return new Date(ts).toISOString().replace(/\.\d+Z$/, "Z");
}

/** "UE 4601 [1]" a partir del RNTI y el identificador. */
export function ueName(ue) {
  return `UE ${String(ue.rnti).replace(/^0x/i, "")} [${ue.ue_id}]`;
}
