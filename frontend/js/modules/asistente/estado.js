// Tarjeta de estado del chat: cuando el asistente consulta Salud, el backend envía un resumen
// (evento «estado») y aquí se pinta con los mismos colores e iconos que la pestaña Salud.
// Sale de los datos consultados, no del texto del modelo: es exacta aunque el modelo resuma mal.

import { h } from "../../core/dom.js";
import { icon } from "../../core/icons.js";
import { badge, known, STATES } from "../../core/status.js";

const HORA = new Intl.DateTimeFormat("es-ES", { hour: "2-digit", minute: "2-digit", second: "2-digit" });

/**
 * ¿Sigue igual el sistema que cuando se hizo la tarjeta? Se compara el estado global y el de cada
 * elemento (no el texto del motivo, que lleva cifras que cambian a cada segundo).
 */
export function mismoEstado(resumen, overview) {
  const ahora = Object.fromEntries((overview.cards ?? []).map((c) => [c.id, c.state]));
  return (
    overview.global_status?.state === resumen.estado &&
    (resumen.elementos ?? []).every((e) => ahora[e.id] === e.estado)
  );
}

/** Marca una tarjeta como desactualizada y enseña el estado actual (una sola vez). */
export function marcarDesactualizada(tarjeta, overview) {
  if (tarjeta.querySelector(".as-estado__cambio")) return;
  const general = overview.global_status ?? {};
  tarjeta.classList.add("as-estado--desactualizada");
  tarjeta.querySelector("footer")?.before(
    h(
      "p",
      { class: "as-estado__cambio", role: "note" },
      icon("info", { size: 14 }),
      h("span", {}, "El estado ha cambiado desde esta consulta. Ahora:"),
      badge(general.state, { compact: true }),
      h("span", {}, general.headline ?? ""),
      h("span", { class: "as-estado__sugerencia" }, "Pregunta de nuevo para ver el detalle."),
    ),
  );
}

/** tarjetaEstado({ estado, titular, detalle, elementos: [{ id, titulo, estado }], fuente, ts }) */
export function tarjetaEstado(resumen) {
  const estado = known(resumen.estado);
  const ts = resumen.ts ? new Date(resumen.ts) : null;
  return h(
    "section",
    {
      class: `as-estado as-estado--${estado}`,
      role: "status",
      "aria-label": `Estado del sistema: ${STATES[estado].label}. ${resumen.titular ?? ""}`,
    },
    h(
      "header",
      { class: "as-estado__cabecera" },
      badge(estado, { large: true }),
      h("strong", { class: "as-estado__titular" }, resumen.titular ?? ""),
    ),
    resumen.detalle && h("p", { class: "as-estado__detalle" }, resumen.detalle),
    h(
      "ul",
      { class: "as-estado__elementos" },
      (resumen.elementos ?? []).map((e) =>
        h(
          "li",
          { class: "as-estado__elemento" },
          h("span", { class: "as-estado__nombre" }, e.titulo),
          badge(e.estado, { compact: true }),
        ),
      ),
    ),
    h(
      "footer",
      { class: "as-estado__pie mono" },
      h(
        "span",
        {},
        resumen.fuente === "mock" ? "Datos de ejemplo" : "Datos del laboratorio",
        ts && !Number.isNaN(ts.getTime()) ? ` · ${HORA.format(ts)}` : "",
      ),
      h("a", { class: "as-estado__enlace", href: "#salud" }, "Ver en Salud", icon("arrow-right", { size: 12 })),
    ),
  );
}
