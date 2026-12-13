// UEs conectados: tabla (por defecto) o gráficas de tráfico por UE. Datos de /api/salud/ues.
// Las dos vistas muestran los mismos datos: la tabla es la alternativa accesible a las barras.

import { h, clear } from "../../core/dom.js";
import { icon } from "../../core/icons.js";
import { fmt1, fmtRate, ueName, withUnit } from "../../core/format.js";
import { STATES, badge, known } from "../../core/status.js";
import { bar } from "../../shared/bar.js";
import { panelHead } from "../../shared/panel.js";
import { stateMessage } from "../../shared/state-message.js";

const SNR_MAX_DB = 40; // la barra de SNR llega a 40 dB

/** Un valor sin medida (null) se muestra como «—», nunca como 0,0: sin dato no es cero. */
const num1 = (value) => (typeof value === "number" ? fmt1(value) : "—");
const conUnidad = (value, unit) => (typeof value === "number" ? withUnit(fmt1(value), unit) : "—");

/** El estado siempre lleva su palabra: «Aviso · SNR bajo», nunca solo el motivo. */
const stateLabel = (ue) =>
  ue.reason ? `${STATES[known(ue.state)].label} · ${ue.reason}` : undefined;

/**
 * renderUes(el, tabla, { view: "table" | "chart", onView(view), error })
 */
export function renderUes(el, tabla, { view = "table", onView, error } = {}) {
  clear(el);
  el.append(
    panelHead({
      id: "ues-titulo",
      title: `UEs conectados en celda${tabla?.band ? ` (banda ${tabla.band})` : ""}`,
      subtitle: `Planificación de enlaces de radiofrecuencia${tabla?.mimo ? ` (${tabla.mimo})` : ""}`,
      right: tabla && viewToggle(view, onView),
    }),
  );

  if (!tabla) {
    el.append(
      stateMessage({
        icon: "slash-circle",
        title: "No se pudo cargar la tabla de UEs",
        detail: error ?? "La API no devolvió datos. Se reintentará en el siguiente ciclo.",
        compact: true,
      }),
    );
    return;
  }

  if (tabla.ues.length === 0) {
    el.append(
      stateMessage({
        icon: "info",
        title: "No hay UEs conectados en la celda",
        detail: "Cuando un UE se registre en el gNB, aparecerá aquí con su SNR, BLER y tráfico.",
        compact: true,
      }),
    );
  } else {
    el.append(view === "chart" ? chartView(tabla) : tableView(tabla));
  }

  el.append(
    h(
      "div",
      { class: "panel__foot" },
      h(
        "span",
        {},
        "Suma de tráfico activo: ",
        h(
          "strong",
          { class: "num", style: "color:var(--text)" },
          `${fmtRate(tabla.total_dl_mbps)} DL / ${fmtRate(tabla.total_ul_mbps)} UL`,
        ),
      ),
      h(
        "button",
        {
          class: "btn btn--link",
          type: "button",
          "aria-disabled": "true",
          title: "Detalle físico: próximamente",
        },
        "Detalle físico PHY",
        icon("arrow-right", { size: 14 }),
      ),
    ),
  );
}

function viewToggle(view, onView) {
  const button = (id, label, iconName) =>
    h(
      "button",
      { type: "button", "aria-pressed": String(view === id), onClick: () => onView?.(id) },
      icon(iconName, { size: 14 }),
      label,
    );
  return h("div", { class: "seg", role: "group", "aria-label": "Vista de UEs" }, button("table", "Tabla", "table"), button("chart", "Gráficas", "chart"));
}

function tableView(tabla) {
  return h(
    "div",
    { class: "table-wrap" },
    h(
      "table",
      { class: "data", "aria-labelledby": "ues-titulo" },
      h(
        "thead",
        {},
        h(
          "tr",
          {},
          h("th", { scope: "col" }, "UE ID / RNTI"),
          h("th", { scope: "col" }, "SNR (dB)"),
          h("th", { scope: "col", class: "num-col" }, "BLER"),
          h("th", { scope: "col", class: "num-col" }, "MCS"),
          h("th", { scope: "col", class: "num-col" }, "Bajada / Subida"),
          h("th", { scope: "col", class: "state-col" }, "Estado"),
        ),
      ),
      h("tbody", {}, tabla.ues.map(tableRow)),
    ),
  );
}

function tableRow(ue) {
  const flagged = ["warning", "serious", "critical"].includes(ue.state);
  const sub = [ue.rnti, ue.imsi && `IMSI: ${ue.imsi}`].filter(Boolean).join(" · ");
  return h(
    "tr",
    { class: flagged ? `row--${ue.state}` : null },
    h("th", { scope: "row", style: "font-weight:400" }, h("div", { class: "mono" }, ueName(ue)), h("div", { class: "cell-sub" }, sub)),
    h(
      "td",
      {},
      h(
        "div",
        { class: "snr" },
        h("span", { class: "mono num" }, num1(ue.snr_db)),
        bar({ value: ue.snr_db, max: SNR_MAX_DB, state: ue.state, label: `SNR de ${ueName(ue)}: ${typeof ue.snr_db === "number" ? `${fmt1(ue.snr_db)} dB` : "sin medida"}` }),
      ),
    ),
    h("td", { class: "mono num num-col" }, conUnidad(ue.bler_pct, "%")),
    h("td", { class: "mono num num-col" }, String(ue.mcs)),
    h(
      "td",
      { class: "mono num num-col" },
      h("div", {}, fmtRate(ue.dl_mbps)),
      h("div", { class: "cell-sub" }, fmtRate(ue.ul_mbps)),
    ),
    h("td", { class: "state-col" }, badge(ue.state, { compact: true, label: stateLabel(ue) })),
  );
}

function chartView(tabla) {
  const maxDl = Math.max(...tabla.ues.map((u) => u.dl_mbps), 1);
  const maxUl = Math.max(...tabla.ues.map((u) => u.ul_mbps), 1);
  return h(
    "div",
    { class: "ue-charts", role: "list" },
    tabla.ues.map((ue) =>
      h(
        "div",
        { class: `ue-chart${ue.state === "warning" ? " ue-chart--warning" : ""}`, role: "listitem", "data-entity": "ues" },
        h(
          "div",
          { class: "ue-chart__head" },
          h("span", { class: "mono" }, ueName(ue)),
          badge(ue.state, { compact: true, label: stateLabel(ue) }),
        ),
        trafficRow("Bajada", ue.dl_mbps, maxDl, ueName(ue)),
        trafficRow("Subida", ue.ul_mbps, maxUl, ueName(ue)),
      ),
    ),
  );
}

function trafficRow(label, value, max, who) {
  return h(
    "div",
    { class: "ue-chart__row" },
    h("span", { class: "label-caps muted" }, label),
    bar({ value, max, entity: true, label: `${label} de ${who}: ${fmtRate(value)}` }),
    h("span", { class: "mono num" }, fmtRate(value)),
  );
}
