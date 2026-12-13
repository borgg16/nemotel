// Aviso global: el peor estado de la arquitectura, su motivo y cuántos subsistemas hay en cada estado.
// Los datos salen de overview.global_status; el estado lo calcula el servidor, aquí solo se pinta.

import { h, clear } from "../../core/dom.js";
import { utc } from "../../core/format.js";
import { locale } from "../../core/i18n.js";

// Hora local, como el resto de la consola; la fecha exacta en UTC queda en el title
const horaLocal = (ts) => new Date(ts).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit", second: "2-digit" });
import { STATES, badge, known } from "../../core/status.js";

const COUNT_LABELS = {
  critical: ["Crítico", "Críticos"],
  serious: ["Grave", "Graves"],
  warning: ["Aviso", "Avisos"],
  nodata: ["Sin datos", "Sin datos"],
  na: ["No aplica", "No aplican"],
};

function countsText(global) {
  const parts = [`Evaluados: ${global.evaluated}/${global.total} subsistemas`];
  for (const [state, [one, many]] of Object.entries(COUNT_LABELS)) {
    const n = global.counts?.[state] ?? 0;
    if (n > 0) parts.push(`${n} ${n === 1 ? one : many}`);
  }
  return parts.join(" · ");
}

export function renderBanner(el, overview) {
  const global = overview.global_status;
  const state = known(global.state);
  clear(el);
  el.append(
    h(
      "div",
      { class: "banner__row" },
      badge(state, { label: `${STATES[state].label} · ${global.headline}`, large: true }),
      global.detail && h("p", { class: "banner__detail" }, global.detail),
    ),
    h(
      "p",
      { class: "banner__counts mono num" },
      countsText(global),
      h("time", { class: "muted", datetime: overview.ts, title: utc(overview.ts) }, ` · Último dato: ${horaLocal(overview.ts)}`),
    ),
  );
}
