// Mini-gráfica de tendencia: una línea fina con el último punto marcado.
// El color lo pone el CSS (variable --entity de la tarjeta), no este fichero.

import { svgEl } from "../../core/dom.js";

const WIDTH = 240;
const HEIGHT = 48;
const PAD = 6;

/**
 * points: [{ ts, value }]. label: descripción para lectores de pantalla.
 * zeroBased: escala de 0 al máximo (tráfico). Sin ella, la escala se ajusta a la variación, que sirve
 * para porcentajes pero aplanaría un tráfico de pocos kb/s.
 */
export function sparkline(points, label, { zeroBased = false } = {}) {
  const svg = svgEl("svg", {
    class: "spark",
    viewBox: `0 0 ${WIDTH} ${HEIGHT}`,
    role: "img",
    "aria-label": label,
  });

  // línea base discreta
  svg.append(
    svgEl("line", {
      x1: 0,
      x2: WIDTH,
      y1: HEIGHT - 1,
      y2: HEIGHT - 1,
      stroke: "var(--grid)",
      "stroke-width": 1,
    }),
  );
  if (points.length < 2) return svg;

  const values = points.map((p) => p.value);
  let min = Math.min(...values);
  let max = Math.max(...values);

  // La escala nunca es menor que el 25 % del valor medio: así una variación de 2 puntos
  // sobre 22 se ve como lo que es (casi plana) y no como un zigzag que contradice «Estable».
  const mean = values.reduce((sum, v) => sum + v, 0) / values.length;
  const minSpan = Math.max(Math.abs(mean) * 0.25, 1);
  if (zeroBased) {
    // Tráfico: el suelo es 0 y el techo el pico; sin tráfico, la línea queda pegada abajo
    min = 0;
    max = max > 0 ? max : 1;
  } else if (max - min < minSpan) {
    const middle = (max + min) / 2;
    min = middle - minSpan / 2;
    max = middle + minSpan / 2;
  }
  const span = max - min;

  const coords = points.map((p, i) => {
    const x = PAD + (i / (points.length - 1)) * (WIDTH - 2 * PAD);
    const y = HEIGHT - PAD - ((p.value - min) / span) * (HEIGHT - 2 * PAD);
    return [x, y];
  });

  svg.append(
    svgEl("polyline", {
      points: coords.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" "),
      fill: "none",
      stroke: "currentColor",
      "stroke-width": 2,
      "stroke-linejoin": "round",
      "stroke-linecap": "round",
      "vector-effect": "non-scaling-stroke",
    }),
  );

  const [lastX, lastY] = coords[coords.length - 1];
  svg.append(
    svgEl("circle", {
      cx: lastX.toFixed(1),
      cy: lastY.toFixed(1),
      r: 4,
      fill: "currentColor",
      stroke: "var(--tile)",
      "stroke-width": 2,
    }),
  );
  return svg;
}
