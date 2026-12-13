// Subpestaña «Conexión y red» de Salud: cómo se conectó el UE la última vez y por dónde habla cada pieza.
//
//   1. Última conexión del UE: el último intento de registro con sus fases y su evidencia (/api/seguridad_ue).
//   2. Direcciones e interfaces: N2, N3, N6, la radio ZMQ y las métricas (/api/resumen/direcciones).
//
// Antes estaban en Resumen; allí solo queda lo que hay que mirar ahora. Solo se pide al backend mientras
// la vista está a la vista.

import { getJSON } from "../../core/api.js";
import { clear, h } from "../../core/dom.js";
import { ago, fmt } from "../../core/format.js";
import { locale } from "../../core/i18n.js";
import { badge } from "../../core/status.js";
import { botonEvidencias } from "../../shared/evidencia.js";
import { panelHead } from "../../shared/panel.js";
import { stateMessage } from "../../shared/state-message.js";

const CADA_MS = 5000;

const hora = (ts) => new Date(ts).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const segundos = (s) => (typeof s === "number" ? `${fmt(s)} s` : "—");
const enlace = (href, texto) => h("a", { class: "btn btn--sm", href }, texto);

/** Vacía el panel y pone los hijos que no son null (Element.append escribiría «null»). */
const poner = (el, ...hijos) => clear(el).append(...hijos.filter(Boolean));
const fallo = (error) => stateMessage({ icon: "slash-circle", title: "No se pudo leer", detail: error?.detail || error?.message, compact: true });

function pintarUltima(el, historial) {
  const r = historial.registros?.[0];
  if (!r) {
    poner(el, stateMessage({ icon: "info", compact: true, title: "Sin registros todavía",
      detail: "Cada intento de registro del UE (leído de ue.log) aparecerá aquí con sus fases." }));
    return;
  }
  poner(el,
    h("div", { class: "rs__cabecera" },
      r.ok ? badge("ok", { label: "Registrado", compact: true }) : badge("critical", { label: "Fallido", compact: true }),
      h("span", { class: "mono" }, `${hora(r.inicio)} · ${ago(new Date(r.inicio).getTime())}`),
      botonEvidencias(r.evidencias, { titulo: "Última conexión del UE" })),
    !r.ok && r.causa ? h("p", { class: "rs__causa" }, r.causa) : null,
    h("ol", { class: "rs__fases" }, r.fases.map((f) =>
      h("li", {}, h("span", {}, f.nombre), h("span", { class: "mono" }, segundos(f.segundos))))),
    h("p", { class: "mono muted" }, `Total ${segundos(r.duracion_s)}`, r.ip ? ` · IP ${r.ip}` : "", r.rnti ? ` · RNTI ${r.rnti}` : ""),
  );
}

function pintarRed(el, d) {
  const nombre = Object.fromEntries(d.nodos.map((n) => [n.id, n.nombre]));
  poner(el,
    h("div", { class: "table-wrap" }, h("table", { class: "data rs__tabla" },
      h("thead", {}, h("tr", {}, ["Interfaz", "Entre", "Protocolo", "IP:puerto"].map((c) => h("th", { scope: "col" }, c)))),
      h("tbody", {}, d.interfaces.map((i) => h("tr", {},
        h("th", { scope: "row" }, i.nombre),
        h("td", {}, `${nombre[i.desde] ?? i.desde} → ${nombre[i.hasta] ?? i.hasta}`),
        h("td", { class: "mono" }, i.protocolo),
        h("td", { class: "mono" }, i.puerto ?? "—")))))),
    h("details", { class: "rs__plegable" },
      h("summary", {}, "Direcciones de cada pieza"),
      h("dl", { class: "rs__lista rs__lista--nodos" }, d.nodos.map((n) =>
        h("div", { class: "rs__fila" }, h("dt", {}, n.nombre), h("dd", { class: "mono" }, n.ip ?? "—", n.detalle && h("span", { class: "muted" }, n.detalle)))))),
  );
}

export function vistaConexion() {
  const ultima = h("div", { class: "rs__cuerpo" }, h("div", { class: "skeleton", "aria-hidden": "true" }));
  const red = h("div", { class: "rs__cuerpo" }, h("div", { class: "skeleton", "aria-hidden": "true" }));
  let temporizador = 0;
  let visible = false;
  let firma = null;
  let redLeida = false;

  const el = h("div", { class: "rs rs--dos" },
    h("section", { class: "panel rs__panel", "aria-labelledby": "sa-ultima" },
      panelHead({ id: "sa-ultima", title: "Última conexión del UE", subtitle: "El último intento de registro, fase a fase", iconName: "clock",
        right: enlace("#seguridad-ue/historial", "Historial completo") }), ultima),
    h("section", { class: "panel rs__panel", "aria-labelledby": "sa-red" },
      panelHead({ id: "sa-red", title: "Direcciones e interfaces", subtitle: "N2, N3, N6, radio ZMQ y métricas · lo configurado en nemotel.env", iconName: "signal",
        right: enlace("#seguridad-ue/ajustes", "Configuración del laboratorio") }), red),
  );

  async function leer() {
    if (!redLeida) {
      getJSON("/api/resumen/direcciones").then((d) => { redLeida = true; pintarRed(red, d); }).catch((e) => poner(red, fallo(e)));
    }
    try {
      const hist = await getJSON("/api/seguridad_ue/historial?limite=5");
      const nueva = JSON.stringify(hist.registros?.[0] ?? null);
      // Solo se repinta si cambia: rehacer el botón de evidencias cada 5 s movería el foco (WCAG 2.4.3)
      if (nueva !== firma) { firma = nueva; pintarUltima(ultima, hist); }
    } catch (e) {
      firma = null;
      poner(ultima, fallo(e));
    }
    if (visible) temporizador = setTimeout(leer, CADA_MS);
  }

  return {
    el,
    mostrar(si) {
      if (si === visible) return;
      visible = si;
      clearTimeout(temporizador);
      if (si) leer();
    },
    destruir() {
      visible = false;
      clearTimeout(temporizador);
    },
  };
}
