// Evidencias: de dónde sale un evento (backend/app/core/evidencia.py). Común a todas las pestañas.
//
//   botonEvidencias(evidencias)   un botón «Evidencia (n)» que abre el visor; null si no hay ninguna
//   abrirEvidencias(evidencias)   abre el visor directamente
//
// El visor enseña lo que se guardó al observar el evento (la línea, la muestra del gNB o la salida de la
// orden) y, si es una línea de un log que todavía existe, sus líneas de alrededor (/api/logs/fragmento),
// con la línea marcada. Un enlace lleva a la pestaña Logs con esa fuente y el texto ya buscado.

import { getJSON } from "../core/api.js";
import { clear, h } from "../core/dom.js";
import { icon } from "../core/icons.js";
import { store } from "../core/store.js";

const ICONO = { log: "terminal", metrica: "chart", orden: "tool" };
const TIPO = { log: "Línea de log", metrica: "Muestra de métricas del gNB", orden: "Orden ejecutada" };

let dialogo = null;
let cuerpo = null;

function crearDialogo() {
  if (dialogo) return;
  const titulo = h("h2", { id: "ev-titulo", class: "ev__titulo" }, "Evidencias");
  cuerpo = h("div", { class: "ev__cuerpo" });
  dialogo = h(
    "dialog",
    { class: "ev", "aria-labelledby": "ev-titulo" },
    h("header", { class: "ev__cabecera" }, titulo,
      h("button", { class: "btn btn--icon", type: "button", "aria-label": "Cerrar", onClick: () => dialogo.close() }, icon("close", { size: 16 }))),
    cuerpo,
  );
  dialogo.addEventListener("click", (e) => { if (e.target === dialogo) dialogo.close(); }); // clic fuera
  document.body.append(dialogo);
}

const fecha = (ts) => (ts ? new Date(ts).toISOString().replace("T", " ").replace("Z", " UTC") : null);

function enlaceLogs(ev) {
  if (!ev.fuente || ev.tipo !== "log") return null;
  const q = (ev.texto ?? "").replace(/^\S+\s+/, "").slice(0, 60); // sin la marca de tiempo
  const params = new URLSearchParams({ fuente: ev.fuente, q });
  return h("a", { class: "ev__enlace", href: `#logs?${params}`, onClick: () => dialogo.close() },
    icon("external", { size: 12 }), "Ver en la pestaña Logs");
}

function contexto(ev) {
  // Con datos de ejemplo la evidencia es inventada: no hay fichero detrás que leer
  if (store.get().mock) {
    return h("div", { class: "ev__contexto muted" }, "Datos de ejemplo: esta línea no viene de un fichero real, así que no hay líneas de alrededor que enseñar.");
  }
  const caja = h("div", { class: "ev__contexto muted" }, "Leyendo las líneas de alrededor…");
  const params = new URLSearchParams({ ruta: ev.ruta, linea: String(ev.linea), contexto: "5" });
  getJSON(`/api/logs/fragmento?${params}`)
    .then((f) => {
      if (!f.encontrada) {
        caja.textContent = "La línea ya no está en el fichero (se sobrescribió o se archivó): queda lo que se guardó arriba.";
        return;
      }
      clear(caja).classList.remove("muted");
      caja.append(h("pre", { class: "ev__pre mono" }, f.lineas.map((l) =>
        h("span", { class: l.n === ev.linea ? "ev__linea ev__linea--marcada" : "ev__linea" },
          h("span", { class: "ev__n", "aria-hidden": "true" }, String(l.n)), l.texto, "\n"))));
    })
    .catch((e) => {
      // 404: el fichero se archivó al parar el laboratorio o se borró; la línea guardada arriba sigue valiendo
      caja.textContent = e.status === 404
        ? "El fichero ya no está (se archiva al parar el laboratorio): la línea de arriba es lo que se guardó como prueba."
        : `No se pudieron leer las líneas de alrededor: ${e.detail || e.message}`;
    });
  return caja;
}

function tarjeta(ev) {
  const donde = ev.tipo === "log" && ev.ruta ? `${ev.ruta}${ev.linea ? `:${ev.linea}` : ""}` : ev.fuente;
  return h("section", { class: "ev__item" },
    h("div", { class: "ev__meta" },
      icon(ICONO[ev.tipo] ?? "info", { size: 14 }),
      h("strong", {}, TIPO[ev.tipo] ?? ev.tipo),
      fecha(ev.ts) && h("span", { class: "mono muted" }, fecha(ev.ts))),
    ev.nota && h("p", { class: "ev__nota" }, ev.nota),
    donde && h("p", { class: "mono ev__donde" }, donde),
    ev.orden && h("pre", { class: "ev__pre mono" }, `$ ${ev.orden}`),
    ev.texto && h("pre", { class: "ev__pre mono" }, ev.texto),
    ev.tipo === "log" && ev.ruta && ev.linea ? contexto(ev) : null,
    enlaceLogs(ev));
}

export function abrirEvidencias(evidencias, { titulo = "Evidencias" } = {}) {
  crearDialogo();
  dialogo.querySelector("#ev-titulo").textContent = titulo;
  clear(cuerpo).append(...(evidencias?.length ? evidencias.map(tarjeta)
    : [h("p", { class: "muted" }, "Este evento no guardó ninguna evidencia.")]));
  if (!dialogo.open) dialogo.showModal();
}

export function botonEvidencias(evidencias, { titulo, compacto = true } = {}) {
  if (!evidencias?.length) return null;
  return h("button", {
    class: `btn${compacto ? " btn--sm" : ""} ev__boton`, type: "button",
    title: "Ver de dónde sale este dato",
    onClick: (e) => { e.stopPropagation(); abrirEvidencias(evidencias, { titulo }); },
  }, icon("terminal", { size: 12 }), `Evidencia${evidencias.length > 1 ? ` (${evidencias.length})` : ""}`);
}
