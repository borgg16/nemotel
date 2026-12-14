// Comparativa de las tres políticas de mitigación de Seguridad UE (SRP).
// Permite decidir entre Solo avisar, Semiautomático y Automático sin cambiar de pestaña.

import { h } from "../../core/dom.js";

export const COMPARATIVA_POLITICAS = [
  {
    id: "avisar",
    nombre: "Solo avisar",
    umbral: "Informativo (no mitiga)",
    accion: "Detecta anomalías y muestra reglas y evidencias, sin limitar ni bloquear ningún UE.",
    reversion: "No requiere reversión.",
  },
  {
    id: "semiautomatico",
    nombre: "Semiautomático",
    umbral: "Riesgo ≥ 40 (observación) / ≥ 70 (sospechoso)",
    accion: "Recomienda limitar o bloquear, pero espera tu clic de aprobación explícita antes de actuar.",
    reversion: "Botón «Liberar» en UEs (con aprobación).",
  },
  {
    id: "automatico",
    nombre: "Automático",
    umbral: "Riesgo ≥ 70 (sospechoso confirmado)",
    accion: "Aplica la mitigación recomendada automáticamente sobre el UE del laboratorio y la registra en Historial.",
    reversion: "Botón «Liberar» en UEs o cambio a «Solo avisar».",
  },
];

export function tablaComparativaPoliticas() {
  const filas = new Map();
  const tbody = h(
    "tbody",
    {},
    COMPARATIVA_POLITICAS.map((p) => {
      const tr = h(
        "tr",
        { "data-modo": p.id },
        h("th", { scope: "row" }, p.nombre),
        h("td", { class: "mono" }, p.umbral),
        h("td", {}, p.accion),
        h("td", { class: "cell-sub" }, p.reversion),
      );
      filas.set(p.id, tr);
      return tr;
    }),
  );
  const el = h(
    "div",
    { class: "table-wrap su-mode__comp" },
    h(
      "table",
      { class: "data", "aria-label": "Comparativa de políticas de mitigación" },
      h(
        "thead",
        {},
        h(
          "tr",
          {},
          h("th", { scope: "col" }, "Modo"),
          h("th", { scope: "col" }, "Cuándo actúa"),
          h("th", { scope: "col" }, "Qué hace"),
          h("th", { scope: "col" }, "Cómo se revierte"),
        ),
      ),
      tbody,
    ),
  );
  return {
    el,
    marcar(modoActivo) {
      for (const [id, tr] of filas) {
        tr.classList.toggle("su-row--selected", id === modoActivo);
        if (id === modoActivo) tr.setAttribute("aria-current", "true");
        else tr.removeAttribute("aria-current");
      }
    },
  };
}
