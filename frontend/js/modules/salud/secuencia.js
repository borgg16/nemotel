// Secuencia de la última acción del laboratorio, paso a paso (T24): cada paso con lo que tardó, cuándo terminó
// contado desde el principio, su estado y sus evidencias (la línea del log o la orden que lo demuestra).
// La acción en curso se ve avanzar; la última se conserva hasta la siguiente (la guarda scripts/lab.sh).

import { clear, h } from "../../core/dom.js";
import { icon } from "../../core/icons.js";
import { badge } from "../../core/status.js";
import { botonEvidencias } from "../../shared/evidencia.js";
import { locale } from "../../core/i18n.js";

// Estado de un paso → estado de la interfaz (siempre icono y texto)
const ESTADO = {
  ok: ["ok", "Hecho"],
  aviso: ["warning", "Aviso"],
  error: ["critical", "Falló"],
  en_curso: ["na", "En curso"],
};

const segundos = (s) => (s == null ? "—" : `${s.toLocaleString(locale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 })} s`);
const hora = (ts) => new Date(ts).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit", second: "2-digit" });

export function vistaSecuencia() {
  const titulo = h("h3", { class: "ctl__titulo" });
  const resumen = h("p", { class: "ctl__detalle muted mono" });
  const lista = h("ol", { class: "seq__pasos" });
  const el = h("section", { class: "seq", "aria-label": "Secuencia de la última acción" },
    h("div", { class: "seq__cab" }, icon("clock", { size: 16 }), titulo), resumen, lista);
  el.hidden = true;
  let firma = "";

  function pintar(secuencia) {
    el.hidden = !secuencia;
    if (!secuencia) return;
    // Solo se repinta si algo cambió (el panel se lee cada segundo durante una acción)
    const nueva = JSON.stringify([secuencia.inicio, secuencia.estado, secuencia.total_s, secuencia.pasos.map((p) => [p.estado, p.duracion_s, p.evidencias.length])]);
    if (nueva === firma) return;
    firma = nueva;

    const [est, etiqueta] = ESTADO[secuencia.estado] ?? ESTADO.en_curso;
    titulo.replaceChildren(`Secuencia · ${secuencia.accion.replaceAll("_", " ")}${secuencia.ue ? ` ${secuencia.ue}` : ""} `,
      badge(est, { label: etiqueta, compact: true }));
    resumen.textContent = `Empezó a las ${hora(secuencia.inicio)}${secuencia.usuario ? ` (${secuencia.usuario})` : ""} · total ${segundos(secuencia.total_s)}`
      + (secuencia.estado === "en_curso" ? " y sigue" : "");

    clear(lista).append(...secuencia.pasos.map((p) => {
      const [e, et] = ESTADO[p.estado] ?? ESTADO.en_curso;
      return h("li", { class: `seq__paso seq__paso--${p.estado}` },
        h("span", { class: "seq__n mono", "aria-hidden": "true" }, String(p.n)),
        h("span", { class: "seq__texto" }, p.texto),
        badge(e, { label: et, compact: true }),
        h("span", { class: "seq__t mono", title: "Lo que tardó este paso" }, segundos(p.duracion_s)),
        h("span", { class: "seq__t mono muted", title: "Cuándo terminó, desde el principio de la acción" }, p.desde_inicio_s == null ? "" : `+${segundos(p.desde_inicio_s)}`),
        botonEvidencias(p.evidencias, { titulo: `Paso ${p.n}: ${p.texto}` }) ?? h("span"));
    }));
  }

  return { el, pintar };
}
