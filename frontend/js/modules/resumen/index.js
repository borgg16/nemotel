// Pestaña Resumen: el laboratorio de un vistazo, para empezar la demo y para saber dónde mirar.
//
//   1. Qué está en marcha: core, gNB, N2 y cada UE, y la última acción con su secuencia (/api/laboratorio).
//   2. Direcciones e interfaces: N2, N3, N6, la radio ZMQ y las métricas (/api/resumen/direcciones).
//   3. Última conexión del UE: el último intento de registro con sus fases y su evidencia (/api/seguridad_ue).
//   4. Avisos recientes: UEs sospechosos o en observación y los últimos errores y avisos de los logs.
//
// Solo lee lo que ya dan los otros módulos (no repite su lógica) y enlaza a cada pestaña para el detalle.
// Si un módulo no responde, su panel lo dice y los demás siguen.

import { getJSON } from "../../core/api.js";
import { clear, h } from "../../core/dom.js";
import { ago, fmt } from "../../core/format.js";
import { locale } from "../../core/i18n.js";
import { icon } from "../../core/icons.js";
import { badge } from "../../core/status.js";
import { botonEvidencias } from "../../shared/evidencia.js";
import { panelHead } from "../../shared/panel.js";
import { stateMessage } from "../../shared/state-message.js";

const CADA_MS = 5000;
const SEGURIDAD = {
  sospechoso: ["serious", "Sospechoso"],
  observacion: ["warning", "En observación"],
  bloqueado: ["critical", "Bloqueado"],
};
const NIVEL = { critical: "critical", serious: "serious", warning: "warning" };

const pieza = (valor, si = "En marcha", no = "Parado") =>
  valor === true ? badge("ok", { label: si, compact: true })
    : valor === false ? badge("critical", { label: no, compact: true })
      : badge("nodata", { label: "Sin datos", compact: true });

const hora = (ts) => new Date(ts).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const segundos = (s) => (typeof s === "number" ? `${fmt(s)} s` : "—");
const enlace = (href, texto) => h("a", { class: "btn btn--sm", href }, icon("arrow-right", { size: 12 }), texto);

/** Vacía el panel y pone los hijos que no son null (Element.append escribiría «null»). */
const poner = (el, ...hijos) => clear(el).append(...hijos.filter(Boolean));

function fallo(error) {
  return stateMessage({ icon: "slash-circle", title: "No se pudo leer", detail: error?.detail || error?.message, compact: true });
}

export default {
  id: "resumen",
  title: "Resumen",
  styles: ["css/resumen.css"],

  mount(container) {
    let parado = false;
    let temporizador = 0;

    const marcha = h("div", { class: "rs__cuerpo" });
    const red = h("div", { class: "rs__cuerpo" });
    const ultima = h("div", { class: "rs__cuerpo" });
    const avisos = h("div", { class: "rs__cuerpo" });

    const panel = (id, title, subtitle, iconName, cuerpo, ir) =>
      h("section", { class: "panel rs__panel", "aria-labelledby": id },
        panelHead({ id, title, subtitle, iconName, right: ir }), cuerpo);

    container.append(h("div", { class: "rs" },
      panel("rs-marcha", "Qué está en marcha", "Core, gNB, N2 y UEs · la última acción y lo que tardó", "network", marcha,
        enlace("#salud", "Control del laboratorio")),
      panel("rs-red", "Direcciones e interfaces", "N2, N3, N6, radio ZMQ y métricas · lo configurado en nemotel.env", "signal", red,
        enlace("#seguridad-ue", "Configuración del laboratorio")),
      panel("rs-ultima", "Última conexión del UE", "El último intento de registro, fase a fase", "clock", ultima,
        enlace("#seguridad-ue", "Historial")),
      panel("rs-avisos", "Avisos recientes", "UEs que vigilar y los últimos errores y avisos de los logs", "alert-triangle", avisos,
        enlace("#logs", "Logs")),
    ));

    // --- 1. Qué está en marcha ---------------------------------------------------------------------
    function pintarMarcha(lab) {
      const filas = [
        ["Core 5G", pieza(lab.core)],
        ["gNB", pieza(lab.gnb)],
        ["N2 (gNB–AMF)", pieza(lab.n2, "Conectado", "Sin conexión")],
        ...(lab.ues ?? []).map((u) => [`UE ${u.id}`, pieza(u.en_marcha), u.imsi && `IMSI ${u.imsi}`]),
      ];
      const sec = lab.secuencia;
      poner(marcha,
        h("dl", { class: "rs__lista" }, filas.map(([nombre, estado, extra]) =>
          h("div", { class: "rs__fila" }, h("dt", {}, nombre), h("dd", {}, estado, extra && h("span", { class: "muted mono" }, extra))))),
        !lab.habilitado && lab.motivo ? h("p", { class: "su-note" }, icon("info", { size: 14 }), h("span", {}, lab.motivo)) : null,
        sec ? h("div", { class: "rs__secuencia" },
          h("span", { class: "label-caps muted" }, "Última acción"),
          h("span", { class: "mono" }, sec.accion.replaceAll("_", " ")),
          badge(sec.estado === "ok" ? "ok" : sec.estado === "error" ? "critical" : "na",
            { label: sec.estado === "ok" ? "Hecho" : sec.estado === "error" ? "Falló" : "En curso", compact: true }),
          h("span", { class: "mono" }, `${segundos(sec.total_s)} · ${sec.pasos.length} pasos · ${hora(sec.inicio)}`))
          : null,
      );
    }

    // --- 2. Direcciones e interfaces --------------------------------------------------------------
    function pintarRed(d) {
      const nombre = Object.fromEntries(d.nodos.map((n) => [n.id, n.nombre]));
      poner(red,
        h("div", { class: "table-wrap" }, h("table", { class: "data rs__tabla" },
          h("thead", {}, h("tr", {}, ["Interfaz", "Entre", "Protocolo", "IP:puerto"].map((c) => h("th", { scope: "col" }, c)))),
          h("tbody", {}, d.interfaces.map((i) => h("tr", {},
            h("th", { scope: "row" }, i.nombre),
            h("td", {}, `${nombre[i.desde] ?? i.desde} → ${nombre[i.hasta] ?? i.hasta}`),
            h("td", { class: "mono" }, i.protocolo),
            h("td", { class: "mono" }, i.puerto ?? "—")))))),
        h("dl", { class: "rs__lista rs__lista--nodos" }, d.nodos.map((n) =>
          h("div", { class: "rs__fila" }, h("dt", {}, n.nombre), h("dd", { class: "mono" }, n.ip ?? "—", n.detalle && h("span", { class: "muted" }, n.detalle))))),
      );
    }

    // --- 3. Última conexión del UE ---------------------------------------------------------------
    function pintarUltima(historial) {
      const r = historial.registros?.[0];
      if (!r) {
        poner(ultima, stateMessage({ icon: "info", compact: true, title: "Sin registros todavía",
          detail: "Cada intento de registro del UE (leído de ue.log) aparecerá aquí con sus fases." }));
        return;
      }
      poner(ultima,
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

    // --- 4. Avisos recientes ----------------------------------------------------------------------
    function pintarAvisos(panorama, eventos) {
      const ues = (panorama?.ues ?? []).filter((u) => u.seguridad in SEGURIDAD);
      const lineas = (eventos?.eventos ?? []).filter((e) => e.nivel in NIVEL).slice(0, 6);
      if (!ues.length && !lineas.length) {
        poner(avisos, stateMessage({ icon: "check-circle", compact: true, title: "Sin avisos",
          detail: "Ningún UE sospechoso y ningún error ni aviso reciente en los logs." }));
        return;
      }
      poner(avisos,
        ues.length ? h("ul", { class: "rs__avisos" }, ues.map((u) => {
          const [estado, texto] = SEGURIDAD[u.seguridad];
          return h("li", {}, badge(estado, { label: texto, compact: true }),
            h("a", { href: "#seguridad-ue", class: "mono" }, u.rnti ? `UE ${u.rnti.replace(/^0x/i, "")}` : u.id),
            h("span", {}, u.factores.map((f) => f.titulo).join(" · ")),
            botonEvidencias(u.factores.flatMap((f) => f.evidencias), { titulo: u.id }));
        })) : null,
        lineas.length ? h("ul", { class: "rs__avisos rs__avisos--logs" }, lineas.map((e) =>
          h("li", {}, badge(NIVEL[e.nivel], { label: e.capa ?? e.fuente, compact: true }),
            h("span", { class: "mono muted" }, e.ts ? hora(e.ts) : ""),
            h("span", { class: "mono rs__msg", "data-sin-traducir": "" }, e.mensaje)))) : null,
      );
    }

    const firmas = {};
    function siCambia(clave, datos, pintar) {
      const firma = JSON.stringify(datos, (_, v) => (v instanceof Error ? `${v.name}:${v.message}` : v));
      if (firmas[clave] === firma) return;
      firmas[clave] = firma;
      pintar();
    }

    // --- Lectura periódica (cada panel por su cuenta: si uno falla, los demás siguen) --------------
    async function leer() {
      const [lab, hist, pan, ev] = await Promise.allSettled([
        getJSON("/api/laboratorio/estado"),
        getJSON("/api/seguridad_ue/historial?limite=5"),
        getJSON("/api/seguridad_ue/panorama"),
        getJSON("/api/logs/eventos?nivel=warning&limite=20", { timeoutMs: 15000 }),
      ]);
      if (parado) return;
      // Solo se repinta un panel si sus datos cambian: repintar cada 5 s rehace sus botones y
      // enlaces, y quien navega con teclado o lector perdería el foco (WCAG 2.4.3).
      siCambia("marcha", lab, () => (lab.status === "fulfilled" ? pintarMarcha(lab.value) : poner(marcha, fallo(lab.reason))));
      siCambia("ultima", hist, () => (hist.status === "fulfilled" ? pintarUltima(hist.value) : poner(ultima, fallo(hist.reason))));
      siCambia("avisos", [pan.value, ev.value], () => pintarAvisos(pan.value, ev.value));
      temporizador = setTimeout(leer, CADA_MS);
    }

    getJSON("/api/resumen/direcciones").then(pintarRed).catch((e) => poner(red, fallo(e)));
    leer();

    return {
      unmount() {
        parado = true;
        clearTimeout(temporizador);
      },
    };
  },
};
