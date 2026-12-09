// Gráfica de la subida de un UE frente a su línea base (percentil 95 de su historial).
// La línea base va discontinua; el último punto, marcado. Los colores los pone el CSS.

import { svgEl } from "../../core/dom.js";
import { fmt1, withUnit } from "../../core/format.js";

const WIDTH = 560;
const HEIGHT = 180;
const PAD = { top: 12, right: 12, bottom: 22, left: 44 };

/**
 * points: [{ ts, value }] de antiguo a reciente. base: Mb/s o null. label: para lectores de pantalla.
 */
export function trafficChart(points, base, label) {
  const svg = svgEl("svg", {
    class: "su-chart",
    viewBox: `0 0 ${WIDTH} ${HEIGHT}`,
    role: "img",
    "aria-label": label,
  });
  if (points.length < 2) return svg;

  const values = points.map((p) => p.value);
  const top = Math.max(1, ...values, base ?? 0) * 1.15;
  const x0 = PAD.left;
  const x1 = WIDTH - PAD.right;
  const y0 = HEIGHT - PAD.bottom;
  const y1 = PAD.top;
  const x = (i) => x0 + (i / (points.length - 1)) * (x1 - x0);
  const y = (v) => y0 - (v / top) * (y0 - y1);

  // Rejilla: 0, mitad y máximo, con su valor a la izquierda
  for (const v of [0, top / 2, top]) {
    svg.append(
      svgEl("line", { class: "su-chart__grid", x1: x0, x2: x1, y1: y(v), y2: y(v) }),
      svgEl("text", { class: "su-chart__axis", x: x0 - 6, y: y(v) + 4, "text-anchor": "end" }, fmt1(v)),
    );
  }

  // Eje de tiempo: inicio y fin de la serie
  const minutes = Math.round((Date.parse(points.at(-1).ts) - Date.parse(points[0].ts)) / 60000);
  svg.append(
    svgEl("text", { class: "su-chart__axis", x: x0, y: HEIGHT - 6 }, `hace ${minutes} min`),
    svgEl("text", { class: "su-chart__axis", x: x1, y: HEIGHT - 6, "text-anchor": "end" }, "ahora"),
  );

  if (typeof base === "number") {
    svg.append(
      svgEl("line", { class: "su-chart__base", x1: x0, x2: x1, y1: y(base), y2: y(base) }),
      svgEl(
        "text",
        { class: "su-chart__base-label", x: x0 + 6, y: y(base) - 6 },
        `Habitual (P95) ${withUnit(fmt1(base), "Mb/s")}`,
      ),
    );
  }

  svg.append(
    svgEl("polyline", {
      class: "su-chart__line",
      points: points.map((p, i) => `${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join(" "),
      fill: "none",
      "vector-effect": "non-scaling-stroke",
    }),
    svgEl("circle", {
      class: "su-chart__dot",
      cx: x(points.length - 1).toFixed(1),
      cy: y(points.at(-1).value).toFixed(1),
      r: 4,
    }),
  );
  return svg;
}
