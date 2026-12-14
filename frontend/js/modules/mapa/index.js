// Pestaña Mapa (T23, T35): plano del laboratorio con el gNB en un punto fijo y el UE moviéndose por
// una ruta simulada. Es solo visual: la potencia y la radio real (ZMQ) no cambian.
//
// El escenario (plano, gNB y ruta, en metros) viene de /api/mapa/escenario. La posición depende solo
// del reloj (el UE recorre la ruta en bucle desde el instante cero, como calcula el backend en
// /api/mapa/posicion), así que se anima aquí sin preguntar en cada fotograma. Pausa y velocidad
// solo cambian esta vista.

import { getJSON } from "../../core/api.js";
import { clear, h, svgEl } from "../../core/dom.js";
import { fmt1, withUnit } from "../../core/format.js";
import { icon } from "../../core/icons.js";
import { panelHead, pageHead } from "../../shared/panel.js";
import { stateMessage } from "../../shared/state-message.js";

const API = "/api/mapa";
const VELOCIDADES = [1, 2, 4];
const ESTELA = 12; // posiciones que deja el UE detrás (una cada 0,5 s)

function tramos(ruta) {
  const puntos = [...ruta, ruta[0]];
  return puntos.slice(1).map((b, i) => {
    const a = puntos[i];
    return { a, b, l: Math.hypot(b.x - a.x, b.y - a.y) };
  });
}

/** La misma cuenta que escenario.posicion() en el backend. */
export function posicion(esc, segundos) {
  const lista = tramos(esc.ue.ruta);
  const total = lista.reduce((s, t) => s + t.l, 0);
  let dentro = (((segundos * esc.ue.velocidad_m_s) % total) + total) % total;
  for (const t of lista) {
    if (dentro <= t.l) {
      const f = t.l ? dentro / t.l : 0;
      const x = t.a.x + (t.b.x - t.a.x) * f;
      const y = t.a.y + (t.b.y - t.a.y) * f;
      return { x, y, desde: t.a.nombre, hacia: t.b.nombre, progreso: ((segundos * esc.ue.velocidad_m_s) % total) / total };
    }
    dentro -= t.l;
  }
  const p = esc.ue.ruta[0];
  return { x: p.x, y: p.y, desde: p.nombre, hacia: p.nombre, progreso: 0 };
}

function dibujarPlano(esc) {
  const { plano, gnb, ue } = esc;
  const svg = svgEl("svg", {
    class: "mapa-svg",
    viewBox: `-0.5 -0.5 ${plano.ancho_m + 1} ${plano.alto_m + 1}`,
    role: "img",
    "aria-label": `${esc.titulo}: gNB fijo en ${gnb.nombre} y ruta simulada del UE`,
  });
  svg.append(
    svgEl("defs", {}, svgEl("clipPath", { id: "mapa-recorte" }, svgEl("rect", { x: 0, y: 0, width: plano.ancho_m, height: plano.alto_m }))),
    svgEl("rect", { class: "mapa-suelo", x: 0, y: 0, width: plano.ancho_m, height: plano.alto_m, rx: 0.3 }),
  );
  for (const s of plano.salas) {
    svg.append(
      svgEl("rect", { class: `mapa-sala${s.pasillo ? " mapa-sala--pasillo" : ""}`, x: s.x, y: s.y, width: s.ancho, height: s.alto }),
      svgEl("text", { class: "mapa-sala__nombre", x: s.x + 0.4, y: s.y + 0.8 }, s.nombre),
    );
  }
  for (const m of plano.muebles) {
    svg.append(svgEl("rect", { class: "mapa-mueble", x: m.x, y: m.y, width: m.ancho, height: m.alto, rx: 0.1 }, svgEl("title", {}, m.nombre)));
  }
  for (const p of plano.puertas) {
    svg.append(svgEl("line", { class: "mapa-puerta", x1: p.x - 0.6, y1: p.y, x2: p.x + 0.6, y2: p.y }));
  }
  // Anillos de distancia alrededor del gNB (referencia visual, no cobertura real), dentro del plano
  const anillos = svgEl("g", { "clip-path": "url(#mapa-recorte)" });
  for (const r of gnb.anillos_m) {
    anillos.append(
      svgEl("circle", { class: "mapa-anillo", cx: gnb.x, cy: gnb.y, r }),
      svgEl("text", { class: "mapa-anillo__texto", x: gnb.x + r * Math.SQRT1_2 + 0.15, y: gnb.y + r * Math.SQRT1_2 + 0.45 }, `${r} m`),
    );
  }
  svg.append(anillos);
  // Ruta del UE
  const puntos = [...ue.ruta, ue.ruta[0]].map((p) => `${p.x},${p.y}`).join(" ");
  svg.append(svgEl("polyline", { class: "mapa-ruta", points: puntos }));
  const vistos = new Set();
  for (const p of ue.ruta) {
    const clave = `${p.x},${p.y}`;
    if (vistos.has(clave)) continue;
    vistos.add(clave);
    svg.append(svgEl("circle", { class: "mapa-punto", cx: p.x, cy: p.y, r: 0.15 }, svgEl("title", {}, p.nombre)));
  }
  // gNB: antena con ondas (clicable → Salud)
  const gnbGrupo = svgEl(
    "g",
    {
      class: "mapa-gnb mapa-interactivo",
      transform: `translate(${gnb.x} ${gnb.y})`,
      role: "button",
      tabindex: "0",
      "aria-label": `${gnb.nombre}: abrir Salud`,
    },
    svgEl("title", {}, `${gnb.nombre}${gnb.detalle ? ` · ${gnb.detalle}` : ""} (clic para abrir Salud)`),
    svgEl("circle", { r: 0.55, class: "mapa-gnb__fondo" }),
    svgEl("path", { class: "mapa-gnb__antena", d: "M 0 -0.35 L -0.25 0.3 M 0 -0.35 L 0.25 0.3 M -0.17 0.1 L 0.17 0.1" }),
    svgEl("path", { class: "mapa-gnb__onda", d: "M -0.32 -0.55 A 0.45 0.45 0 0 0 -0.32 -0.15 M 0.32 -0.55 A 0.45 0.45 0 0 1 0.32 -0.15" }),
  );
  const irSalud = () => { location.hash = "salud/estado"; };
  gnbGrupo.addEventListener("click", irSalud);
  gnbGrupo.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); irSalud(); } });
  svg.append(
    gnbGrupo,
    svgEl("text", { class: "mapa-etiqueta mapa-etiqueta--gnb", x: gnb.x + 0.8, y: gnb.y + 0.2 }, gnb.nombre),
  );
  // Escala de 5 m
  const y = plano.alto_m - 0.5;
  svg.append(
    svgEl("line", { class: "mapa-escala", x1: plano.ancho_m - 5.5, y1: y, x2: plano.ancho_m - 0.5, y2: y }),
    svgEl("text", { class: "mapa-escala__texto", x: plano.ancho_m - 3, y: y - 0.25, "text-anchor": "middle" }, "5 m"),
  );
  // Capa del UE (se mueve; clicable → Seguridad UE)
  const linea = svgEl("line", { class: "mapa-distancia" });
  const estela = svgEl("polyline", { class: "mapa-estela" });
  const ueCirculo = svgEl("circle", {
    class: "mapa-ue mapa-interactivo",
    r: 0.42,
    role: "button",
    tabindex: "0",
    "aria-label": `${ue.nombre}: abrir Seguridad UE`,
  }, svgEl("title", {}, `${ue.nombre} (clic para abrir Seguridad UE)`));
  const irUe = () => { location.hash = "seguridad-ue/ues"; };
  ueCirculo.addEventListener("click", irUe);
  ueCirculo.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); irUe(); } });
  const ueTexto = svgEl("text", { class: "mapa-etiqueta mapa-etiqueta--ue" }, ue.nombre);
  const distTexto = svgEl("text", { class: "mapa-distancia__texto", "text-anchor": "middle" });
  svg.append(linea, estela, ueCirculo, ueTexto, distTexto);
  return { svg, linea, estela, ueCirculo, ueTexto, distTexto };
}

export default {
  styles: ["css/mapa.css"],

  mount(container) {
    const panel = h("section", { class: "panel", "aria-labelledby": "mapa-panel-titulo" });
    container.append(
      h(
        "div",
        { class: "mapa" },
        pageHead({
          id: "mapa-titulo",
          title: "Mapa",
          description: "Plano ilustrativo del laboratorio: gNB fijo y recorrido simulado del UE.",
          right: h("span", { class: "chip chip--info" }, "Movimiento simulado"),
        }),
        panel,
      ),
    );
    panel.append(h("div", { class: "skeleton", "aria-hidden": "true" }));

    const estado = { esc: null, partes: null, velocidad: 1, pausado: false, tSim: Date.now() / 1000, tReal: performance.now(), frame: null, estela: [], ultimaEstela: 0 };
    const lecturas = {
      distancia: h("dd", { class: "mono num mapa-lectura__valor" }, "—"),
      tramo: h("dd", { class: "mapa-lectura__valor" }, "—"),
      vuelta: h("dd", { class: "mono num mapa-lectura__valor" }, "—"),
    };

    function ahoraSim() {
      if (estado.pausado) return estado.tSim;
      return estado.tSim + ((performance.now() - estado.tReal) / 1000) * estado.velocidad;
    }

    function fijarReferencia() {
      estado.tSim = ahoraSim();
      estado.tReal = performance.now();
    }

    function pintar() {
      const { esc, partes } = estado;
      const p = posicion(esc, ahoraSim());
      const d = Math.hypot(p.x - esc.gnb.x, p.y - esc.gnb.y);
      partes.ueCirculo.setAttribute("cx", p.x);
      partes.ueCirculo.setAttribute("cy", p.y);
      partes.ueTexto.setAttribute("x", p.x + 0.6);
      partes.ueTexto.setAttribute("y", p.y - 0.5);
      partes.linea.setAttribute("x1", esc.gnb.x);
      partes.linea.setAttribute("y1", esc.gnb.y);
      partes.linea.setAttribute("x2", p.x);
      partes.linea.setAttribute("y2", p.y);
      partes.distTexto.setAttribute("x", (p.x + esc.gnb.x) / 2);
      partes.distTexto.setAttribute("y", (p.y + esc.gnb.y) / 2 - 0.2);
      partes.distTexto.textContent = withUnit(fmt1(d), "m");
      const ahora = performance.now();
      if (ahora - estado.ultimaEstela > 500 && !estado.pausado) {
        estado.ultimaEstela = ahora;
        estado.estela = [...estado.estela, `${p.x},${p.y}`].slice(-ESTELA);
        partes.estela.setAttribute("points", estado.estela.join(" "));
      }
      lecturas.distancia.textContent = withUnit(fmt1(d), "m");
      lecturas.tramo.textContent = p.desde === p.hacia ? p.desde : `${p.desde} → ${p.hacia}`;
      lecturas.vuelta.textContent = `${Math.round(p.progreso * 100)} %`;
      estado.frame = requestAnimationFrame(pintar);
    }

    const pausa = h("button", { type: "button", class: "btn", "aria-label": "Pausar movimiento", onClick: () => alternarPausa() }, icon("pause", { size: 14 }), h("span", {}, "Pausar"));
    function alternarPausa() {
      fijarReferencia();
      estado.pausado = !estado.pausado;
      clear(pausa);
      pausa.append(icon(estado.pausado ? "play" : "pause", { size: 14 }), h("span", {}, estado.pausado ? "Seguir" : "Pausar"));
      pausa.setAttribute("aria-label", estado.pausado ? "Seguir movimiento" : "Pausar movimiento");
      pausa.classList.toggle("btn--active", estado.pausado);
    }
    const velocidades = VELOCIDADES.map((v) =>
      h(
        "button",
        {
          type: "button",
          "aria-pressed": String(v === 1),
          onClick: () => {
            fijarReferencia();
            estado.velocidad = v;
            velocidades.forEach((b, i) => b.setAttribute("aria-pressed", String(VELOCIDADES[i] === v)));
          },
        },
        `×${v}`,
      ),
    );

    function montar(esc) {
      estado.esc = esc;
      estado.partes = dibujarPlano(esc);
      clear(panel);
      panel.append(
        panelHead({
          id: "mapa-panel-titulo",
          title: esc.titulo,
          subtitle: "gNB fijo y UE con movimiento simulado · pulsa sobre el gNB o el UE para ver su detalle",
          iconName: "network",
          right: h("div", { class: "mapa-controles" }, h("div", { class: "seg", role: "group", "aria-label": "Velocidad de la simulación" }, velocidades), pausa),
        }),
        h(
          "div",
          { class: "mapa-cuerpo" },
          h("div", { class: "mapa-lienzo" }, estado.partes.svg),
          h(
            "aside",
            { class: "mapa-lado" },
            h(
              "dl",
              { class: "mapa-lecturas" },
              h("div", {}, h("dt", { class: "label-caps muted" }, "Distancia al gNB"), lecturas.distancia),
              h("div", {}, h("dt", { class: "label-caps muted" }, "Tramo"), lecturas.tramo),
              h("div", {}, h("dt", { class: "label-caps muted" }, "Vuelta"), lecturas.vuelta),
              h(
                "div",
                {},
                h("dt", { class: "label-caps muted" }, "Ruta"),
                h("dd", { class: "mono mapa-lectura__valor" }, `${withUnit(fmt1(esc.longitud_m), "m")} · ${withUnit(fmt1(esc.ue.velocidad_m_s), "m/s")} · ${withUnit(fmt1(esc.periodo_s), "s")} por vuelta`),
              ),
            ),
            h(
              "ul",
              { class: "mapa-leyenda" },
              h("li", {}, h("span", { class: "mapa-leyenda__gnb", "aria-hidden": "true" }), h("span", {}, h("a", { href: "#salud/estado" }, esc.gnb.nombre), esc.gnb.detalle && h("span", { class: "cell-sub" }, esc.gnb.detalle))),
              h("li", {}, h("span", { class: "mapa-leyenda__ue", "aria-hidden": "true" }), h("span", {}, h("a", { href: "#seguridad-ue/ues" }, esc.ue.nombre), esc.ue.detalle && h("span", { class: "cell-sub" }, esc.ue.detalle))),
              h("li", {}, h("span", { class: "mapa-leyenda__ruta", "aria-hidden": "true" }), h("span", {}, "Ruta simulada")),
            ),
            h("p", { class: "mapa-nota" }, icon("info", { size: 16 }), h("span", {}, esc.nota)),
            h("p", { class: "cell-sub mono mapa-fichero" }, `Escenario: ${esc.fichero ? esc.fichero.split("/").pop() : "—"}`),
          ),
        ),
      );
      estado.frame = requestAnimationFrame(pintar);
    }

    // Quien pide menos movimiento ve el mapa en pausa; puede ponerlo en marcha con «Seguir»
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) alternarPausa();

    getJSON(`${API}/escenario`)
      .then(montar)
      .catch((error) => {
        clear(panel);
        panel.append(stateMessage({ icon: "x-circle", title: "No se pudo cargar el mapa", detail: error.message }));
      });

    return {
      unmount() {
        cancelAnimationFrame(estado.frame);
      },
    };
  },
};
