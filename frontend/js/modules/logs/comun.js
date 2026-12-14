// Piezas comunes de la pantalla de Logs: API, iconos propios, formato de horas y textos.

import { getJSON, getJSONConEtag } from "../../core/api.js";
import { h, svgEl } from "../../core/dom.js";
import { icon } from "../../core/icons.js";
import { locale } from "../../core/i18n.js";

export const API = "/api/logs";
const _cacheEventos = new Map();

export const logsApi = {
  fuentes: () => getJSON(`${API}/fuentes`),
  filtros: () => getJSON(`${API}/filtros`),
  sesiones: () => getJSON(`${API}/sesiones`),
  lineasSesion: (sesion, fichero, params) =>
    getJSON(`${API}/sesiones/${encodeURIComponent(sesion)}/${encodeURIComponent(fichero)}?${new URLSearchParams(params)}`, { timeoutMs: 15000 }),
  urlDescargaSesion: (sesion, fichero) =>
    `${API}/sesiones/${encodeURIComponent(sesion)}/${encodeURIComponent(fichero)}/descargar`,
  eventos: (params) => getJSONConEtag(`${API}/eventos?${new URLSearchParams(params)}`, _cacheEventos, { timeoutMs: 15000 }),
  paquetes: (params) => getJSON(`${API}/paquetes?${new URLSearchParams(params)}`, { timeoutMs: 25000 }),
  paquete: (captura, numero) =>
    getJSON(`${API}/paquetes/${encodeURIComponent(captura)}/${encodeURIComponent(numero)}`, { timeoutMs: 25000 }),
};

// Iconos que solo usa esta pantalla (trazo 24×24, como core/icons.js). Constantes: no llevan datos.
const PROPIOS = {
  search: [["circle", { cx: 11, cy: 11, r: 6.5 }], ["path", { d: "M16 16l4.5 4.5" }]],
  copy: [["rect", { x: 8, y: 8, width: 12, height: 12, rx: 2 }], ["path", { d: "M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3" }]],
  filter: [["path", { d: "M4 5h16l-6 7.5V19l-4 1.5v-8z" }]],
  layers: [["path", { d: "M12 4l9 5-9 5-9-5z" }], ["path", { d: "M3 14l9 5 9-5" }]],
  refresh: [["path", { d: "M20 11a8 8 0 1 0-2.3 5.7" }], ["path", { d: "M20 5v6h-6" }]],
};

export function iconoLocal(nombre, { size = 16 } = {}) {
  if (!(nombre in PROPIOS)) return icon(nombre, { size });
  return svgEl(
    "svg",
    {
      viewBox: "0 0 24 24", width: size, height: size, fill: "none", stroke: "currentColor",
      "stroke-width": 1.75, "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true", focusable: "false",
      class: "icon",
    },
    PROPIOS[nombre].map(([tag, attrs]) => svgEl(tag, attrs)),
  );
}

// Niveles de un evento. Los tres primeros usan los colores e iconos de los estados de telemetría.
export const NIVELES = [
  { id: "critical", label: "Crítico", icon: "x-circle" },
  { id: "serious", label: "Grave", icon: "alert-octagon" },
  { id: "warning", label: "Aviso", icon: "alert-triangle" },
  { id: "info", label: "Info", icon: "info" },
  { id: "debug", label: "Depuración", icon: "minus-circle" },
];
export const NIVEL = Object.fromEntries(NIVELES.map((n) => [n.id, n]));

export function insigniaNivel(nivel) {
  const n = NIVEL[nivel] ?? NIVEL.info;
  return h("span", { class: `lg-nivel lg-nivel--${n.id}` }, icon(n.icon, { size: 12 }), h("span", {}, n.label));
}

export const BLOQUE = { gnb: "gNB", core: "Core", ue: "UE", control: "Control" };

/** Etiqueta de la fuente con el color de su entidad (gNB, core, UE). */
export function etiquetaFuente(evento, nombres) {
  const texto = nombres?.[evento.fuente] ?? evento.fuente;
  return h("span", { class: `lg-fuente lg-fuente--${evento.bloque}`, title: texto }, corto(evento.fuente));
}

function corto(id) {
  if (id.startsWith("ue.")) return id.slice(3).replace(".consola", " · consola");
  return id.replace(".consola", " · consola");
}

const dosDig = (n, d = 2) => String(n).padStart(d, "0");

/** «18:06:18.651» en hora local; si no es de hoy, «03/12 19:59:25» (sin milésimas, para que quepa).
 *  La fecha completa va en el title. */
export function hora(ts, hoy = new Date()) {
  if (!ts) return "—";
  const d = new Date(ts);
  const hms = `${dosDig(d.getHours())}:${dosDig(d.getMinutes())}:${dosDig(d.getSeconds())}`;
  return d.toDateString() === hoy.toDateString()
    ? `${hms}.${dosDig(d.getMilliseconds(), 3)}`
    : `${dosDig(d.getDate())}/${dosDig(d.getMonth() + 1)} ${hms}`;
}

export function fechaLarga(ts) {
  if (!ts) return "Sin fecha (la consola no la escribe)";
  return new Date(ts).toLocaleString(locale(), { dateStyle: "medium", timeStyle: "medium" });
}

export function bytes(n) {
  if (n == null) return "—";
  if (n < 1024) return `${n} B`;
  const fmtDec = (v) => v.toLocaleString(locale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  if (n < 1024 * 1024) return `${fmtDec(n / 1024)} KB`;
  return `${fmtDec(n / 1024 / 1024)} MB`;
}

export const entero = (n) => (typeof n === "number" ? n.toLocaleString(locale()) : "—");

/** Copia un texto al portapapeles y avisa. */
export async function copiar(texto, toast, que = "Copiado") {
  try {
    await navigator.clipboard.writeText(texto);
    toast?.(`${que} al portapapeles`);
  } catch {
    toast?.("No se pudo copiar: el navegador no da acceso al portapapeles");
  }
}
