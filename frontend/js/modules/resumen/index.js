// Pestaña Resumen: la portada. Responde a una sola pregunta, «¿todo bien o hay algo que mirar?», y
// lleva a la subpestaña donde se arregla. El detalle vive en las demás pestañas.
//
//   1. Banda de estado: una frase (laboratorio parado, N cosas que mirar o todo en orden) y el botón
//      con el siguiente paso.
//   2. Cuatro cifras: salud de la red, laboratorio, UEs y logs; cada una enlaza a su subpestaña.
//   3. Qué mirar ahora: como mucho cinco avisos (UEs sospechosos primero, luego errores de los logs).
//   4. Accesos rápidos a las tareas más comunes.
//
// Solo lee lo que ya dan los otros módulos (no repite su lógica). Si un módulo no responde, su cifra
// lo dice y las demás siguen.

import { getJSON } from "../../core/api.js";
import { clear, h, poner } from "../../core/dom.js";
import { locale, t } from "../../core/i18n.js";
import { icon } from "../../core/icons.js";
import { STATES, badge, known } from "../../core/status.js";
import { desdeSegunVentana } from "../../core/url-state.js";
import { botonEvidencias } from "../../shared/evidencia.js";
import { pageHead, panelHead } from "../../shared/panel.js";
import { stateMessage } from "../../shared/state-message.js";

const CADA_MS = 5000;
const MAX_AVISOS = 5;
const SEGURIDAD = {
  sospechoso: ["serious", "Sospechoso"],
  observacion: ["warning", "En observación"],
  bloqueado: ["critical", "Bloqueado"],
};
const NIVEL = { critical: "critical", serious: "serious", warning: "warning" };
const GRAVEDAD = ["ok", "na", "nodata", "warning", "serious", "critical"];
const peor = (estados) => estados.reduce((a, b) => (GRAVEDAD.indexOf(b) > GRAVEDAD.indexOf(a) ? b : a), "ok");

const hora = (ts) => new Date(ts).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const plural = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`;
const valor = (r) => (r.status === "fulfilled" ? r.value : null);

function consejoSalud(global) {
  const txt = `${global?.headline ?? ""} ${global?.detail ?? ""}`.toLowerCase();
  if (txt.includes("temp") || txt.includes("soc")) {
    return "Revisa ventilación, carga de CPU y procesos del equipo en Salud.";
  }
  if (txt.includes("ram")) return "Revisa el consumo de memoria del proceso en Salud › Detalle técnico.";
  return global?.detail || "Abre Salud para ver qué componente tiene el aviso.";
}

/** El laboratorio en una palabra: en marcha (core, gNB y N2), parado, a medias o sin datos. */
function estadoRed(lab) {
  if (!lab) return { estado: "nodata", texto: "Sin datos" };
  const piezas = [lab.core, lab.gnb, lab.n2];
  if (piezas.every((p) => p === true)) return { estado: "ok", texto: "En marcha" };
  if (piezas.every((p) => p === false)) return { estado: "na", texto: "Parado" };
  if (piezas.some((p) => p === null || p === undefined)) return { estado: "nodata", texto: "Sin datos" };
  return { estado: "warning", texto: "A medias" };
}

/** Lo que hay que mirar: avisos activos de Salud, UEs marcados y errores o avisos recientes de los logs. */
function avisosDe(panorama, eventos, global) {
  const salud = global && ["warning", "serious", "critical"].includes(known(global.state))
    ? [{ tipo: "salud", estado: known(global.state), global }]
    : [];
  const ues = (panorama?.ues ?? []).filter((u) => u.seguridad in SEGURIDAD).map((u) => ({ tipo: "ue", estado: SEGURIDAD[u.seguridad][0], u }));
  const lineas = (eventos?.eventos ?? []).filter((e) => e.nivel in NIVEL).map((e) => ({ tipo: "log", estado: NIVEL[e.nivel], e }));
  const r = eventos?.recuento;
  const nLineas = r ? (r.warning ?? 0) + (r.serious ?? 0) + (r.critical ?? 0) : lineas.length;
  return { salud, ues, lineas, nLineas, graves: r ? (r.serious ?? 0) + (r.critical ?? 0) : null, todos: [...salud, ...ues, ...lineas] };
}

/** La banda cuando hay avisos de salud, UEs marcados o errores en los logs: cuántos de cada y por dónde empezar. */
function titularAvisos(avisos) {
  const haySalud = avisos.salud.length > 0;
  const hayUes = avisos.ues.length > 0;
  const partes = [
    haySalud && avisos.salud[0].global.headline,
    hayUes && plural(avisos.ues.length, "UE que vigilar", "UEs que vigilar"),
    avisos.nLineas && plural(avisos.nLineas, "línea de error o aviso en los logs", "líneas de error o aviso en los logs"),
  ].filter(Boolean);
  const titulo = haySalud && !hayUes && !avisos.nLineas
    ? avisos.salud[0].global.headline
    : hayUes && avisos.nLineas
      ? "Hay UEs y logs que mirar"
      : hayUes ? "Hay UEs que mirar" : haySalud ? "Hay avisos de salud y logs que mirar" : "Hay errores en los logs";
  const accion = haySalud
    ? { href: "#salud/estado", texto: "Ver la salud de la red" }
    : hayUes ? { href: "#seguridad-ue/ues", texto: "Revisar los UEs" } : { href: "#logs/registros", texto: "Ver los logs" };
  return {
    estado: peor(avisos.todos.map((a) => a.estado)),
    icono: "alert-triangle",
    titulo,
    texto: haySalud && !hayUes && !avisos.nLineas
      ? consejoSalud(avisos.salud[0].global)
      : `${partes.join(" · ")}. Empieza por el primer punto de la lista.`,
    accion,
  };
}

/** La frase de la banda y su siguiente paso. */
function titular({ red, lab, avisos, global, ejemplo }) {
  // Con datos de ejemplo el laboratorio figura parado pero los demás datos se simulan: se habla de ellos
  if (red.estado === "na" && !ejemplo) {
    return { estado: "na", icono: "power", titulo: "El laboratorio está parado",
      texto: lab?.motivo || "Arranca el core, el gNB y los UEs para empezar a ver datos reales.",
      accion: { href: "#salud/laboratorio", texto: "Ir al control del laboratorio" } };
  }
  if (avisos.todos.length) return titularAvisos(avisos);
  const st = known(global?.state ?? "ok");
  return { estado: st, icono: st === "ok" ? "check-circle" : STATES[st].icon, titulo: st === "ok" ? "Todo en orden" : global.headline,
    texto: st === "ok" ? "La red funciona y no hay UEs sospechosos ni errores recientes." : global.detail || "Mira la salud de la red.",
    accion: st === "ok" ? null : { href: "#salud/estado", texto: "Ver la salud de la red" } };
}

function cifra({ href, etiqueta, iconName, estado, valorTexto, nota }) {
  return h("a", { class: `rs-cifra rs-cifra--${known(estado)}`, href },
    h("span", { class: "rs-cifra__cab" }, icon(iconName, { size: 16 }), h("span", {}, etiqueta), icon("arrow-right", { size: 14 })),
    h("span", { class: "rs-cifra__valor" }, valorTexto),
    nota && h("span", { class: "rs-cifra__nota" }, nota));
}

function itemAviso(a) {
  if (a.tipo === "salud") {
    const g = a.global;
    return h("li", { class: "rs-aviso" }, badge(a.estado, { label: STATES[a.estado]?.label ?? "Aviso", compact: true }),
      h("a", { href: "#salud/estado" }, g.headline),
      h("span", { class: "rs-aviso__texto" }, consejoSalud(g)));
  }
  if (a.tipo === "ue") {
    const { u } = a;
    const [estado, texto] = SEGURIDAD[u.seguridad];
    return h("li", { class: "rs-aviso" }, badge(estado, { label: texto, compact: true }),
      h("a", { href: "#seguridad-ue/ues", class: "mono" }, u.rnti ? `UE ${u.rnti.replace(/^0x/i, "")}` : u.id),
      h("span", { class: "rs-aviso__texto" }, u.factores.map((f) => f.titulo).join(" · ")),
      botonEvidencias(u.factores.flatMap((f) => f.evidencias), { titulo: u.id }));
  }
  const { e } = a;
  return h("li", { class: "rs-aviso" }, badge(a.estado, { label: e.capa ?? e.fuente, compact: true }),
    h("span", { class: "mono muted" }, e.ts ? hora(e.ts) : ""),
    h("span", { class: "rs-aviso__texto mono", "data-sin-traducir": "" }, e.mensaje));
}

// --- Las cuatro cifras: una función por cifra (qué estado, qué valor y qué nota) -----------------------

const notaLaboratorio = ({ lab, fallos, ejemplo }) => {
  if (fallos.lab) return "No se pudo leer el laboratorio";
  if (ejemplo) return "Datos de ejemplo: no hay nada que arrancar";
  const ues = lab?.ues ?? [];
  return ues.length ? `${ues.filter((u) => u.en_marcha).length} de ${plural(ues.length, "UE", "UEs")} en marcha` : "Core, gNB y N2";
};

function cifraUes({ panorama, av }) {
  const enCelda = panorama?.ues?.length;
  const base = { href: "#seguridad-ue/ues", etiqueta: "UEs", iconName: "shield" };
  if (enCelda === undefined) return { ...base, estado: "nodata", valorTexto: "Sin datos", nota: "No se pudo leer Seguridad UE" };
  const vigilar = av.ues.length;
  return { ...base, estado: vigilar ? peor(av.ues.map((a) => a.estado)) : "ok", valorTexto: plural(enCelda, "en la celda", "en la celda"),
    nota: vigilar ? plural(vigilar, "que vigilar", "que vigilar") : "Ninguno sospechoso" };
}

/** Cuándo empezó a arrancar el laboratorio, si está en marcha gracias a ese arranque; si no, null. */
function desdeArranque(lab) {
  const s = lab?.secuencia;
  const arrancado = s?.estado === "ok" && /iniciar|reiniciar/.test(s.accion ?? "") && estadoRed(lab).estado === "ok";
  return arrancado ? (s.inicio ?? s.fin) : null;
}

/** De dónde salen las cifras de logs: desde el arranque o, sin él, lo leído (lo mismo que cuenta Logs). */
function notaLogs(av, desde) {
  if (av.graves === null) return "Recientes, de todas las fuentes";
  const origen = desde ? t("desde el arranque de las {t}", { t: hora(desde) }) : t("como en Logs");
  if (!av.nLineas) return desde ? t("Ninguno desde el arranque de las {t}", { t: hora(desde) }) : t("Ninguno en lo leído");
  const graves = plural(av.graves, "grave o crítico", "graves o críticos");
  const avisos = plural(av.nLineas - av.graves, "aviso", "avisos");
  return `${graves} · ${avisos}, ${origen}`;
}

function cifraLogs({ eventos, av, desde }) {
  const base = { href: "#logs/registros", etiqueta: "Logs", iconName: "file-text" };
  if (!eventos) return { ...base, estado: "nodata", valorTexto: "Sin datos", nota: "No se pudieron leer los logs" };
  return { ...base, estado: av.lineas.length ? peor(av.lineas.map((a) => a.estado)) : "ok",
    valorTexto: plural(av.nLineas, "error o aviso", "errores o avisos"), nota: notaLogs(av, desde) };
}

const CIFRAS = [
  ({ global }) => ({ href: "#salud/estado", etiqueta: "Salud de la red", iconName: "activity", estado: global?.state ?? "nodata",
    valorTexto: global ? STATES[known(global.state)].label : "Sin datos", nota: global?.headline }),
  // Con datos de ejemplo no se dice «Parado» junto a UEs simulados en la celda: no hay laboratorio, hay una simulación
  (ctx) => ({ href: "#salud/laboratorio", etiqueta: "Laboratorio", iconName: "power", estado: ctx.ejemplo ? "na" : ctx.red.estado,
    valorTexto: ctx.ejemplo ? "Simulado" : ctx.red.texto, nota: notaLaboratorio(ctx) }),
  cifraUes,
  cifraLogs,
];

const ATAJOS = [
  { href: "#salud/laboratorio", iconName: "power", titulo: "Arrancar o parar el laboratorio", texto: "Core, gNB y UEs" },
  { href: "#seguridad-ue/simulador", iconName: "zap", titulo: "Probar la detección", texto: "Simula un ataque desde un UE" },
  { href: "#logs/registros", iconName: "search", titulo: "Buscar en los logs", texto: "Registros y capturas" },
  { href: "#asistente", iconName: "terminal", titulo: "Preguntar al asistente", texto: "En lenguaje natural" },
];

export default {
  id: "resumen",
  title: "Resumen",
  styles: ["css/resumen.css"],

  mount(container, { store }) {
    let parado = false;
    let temporizador = 0;
    let firma = null;

    const banda = h("section", { class: "panel rs-banda", "aria-live": "polite", "aria-labelledby": "rs-banda-titulo" },
      h("div", { class: "skeleton", "aria-hidden": "true" }));
    const cifras = h("div", { class: "rs-cifras" });
    const avisos = h("div", { class: "rs__cuerpo" });
    const masAvisos = h("a", { class: "btn btn--sm", href: "#logs/registros" }, "Ver todo en Logs");

    container.append(h("div", { class: "rs" },
      pageHead({ id: "rs-titulo", title: "Resumen", description: "El laboratorio de un vistazo: qué funciona, qué hay que mirar y por dónde seguir." }),
      banda,
      cifras,
      h("section", { class: "panel", "aria-labelledby": "rs-avisos" },
        panelHead({ id: "rs-avisos", title: "Qué mirar ahora", subtitle: "Lo más reciente: UEs que vigilar y errores o avisos de los logs", iconName: "alert-triangle", right: masAvisos }),
        avisos),
      h("section", { class: "rs-atajos", "aria-labelledby": "rs-atajos-titulo" },
        h("h2", { id: "rs-atajos-titulo", class: "label-caps muted" }, "¿Qué quieres hacer?"),
        h("ul", { class: "rs-atajos__lista" }, ATAJOS.map((a) => h("li", {},
          h("a", { class: "rs-atajo", href: a.href }, icon(a.iconName, { size: 20 }),
            h("span", {}, h("strong", {}, a.titulo), h("span", { class: "muted" }, a.texto))))))),
    ));

    function pintar({ lab, panorama, eventos, desde, fallos }) {
      const red = estadoRed(lab);
      const global = store.get().global;
      const av = avisosDe(panorama, eventos, global);
      const t = titular({ red, lab, avisos: av, global, ejemplo: store.get().mock });

      poner(banda,
        h("span", { class: `rs-banda__icono rs-banda__icono--${known(t.estado)}` }, icon(t.icono, { size: 28 })),
        h("div", { class: "rs-banda__texto" },
          h("h2", { id: "rs-banda-titulo", class: "rs-banda__titulo" }, t.titulo),
          h("p", { class: "rs-banda__desc" }, t.texto)),
        t.accion ? h("a", { class: "btn btn--primary", href: t.accion.href }, t.accion.texto, icon("arrow-right", { size: 14 })) : null);

      const ctx = { lab, red, panorama, eventos, desde, fallos, av, global, ejemplo: store.get().mock };
      poner(cifras, ...CIFRAS.map((hacer) => cifra(hacer(ctx))));

      poner(avisos, av.todos.length
        ? h("ul", { class: "rs-avisos" }, av.todos.slice(0, MAX_AVISOS).map(itemAviso))
        : stateMessage({ icon: "check-circle", compact: true, title: "Nada que mirar",
          detail: desde ? `Ningún UE sospechoso y ningún error ni aviso en los logs desde que arrancó el laboratorio (${hora(desde)}).`
            : "Ningún UE sospechoso y ningún error ni aviso reciente en los logs." }));
    }

    async function leer() {
      const panorama = getJSON("/api/seguridad_ue/panorama");
      const [lab] = await Promise.allSettled([getJSON("/api/laboratorio/estado")]);
      const desde = desdeSegunVentana(store.get().window) ?? desdeArranque(valor(lab));
      const [pan, ev] = await Promise.allSettled([panorama,
        getJSON(`/api/logs/eventos?nivel=warning&limite=20${desde ? `&desde=${encodeURIComponent(desde)}` : ""}`, { timeoutMs: 15000 })]);
      if (parado) return;
      const datos = { lab: valor(lab), panorama: valor(pan), eventos: valor(ev), desde, fallos: { lab: lab.status === "rejected" } };
      // Solo se repinta si algo cambia: repintar cada 5 s rehace enlaces y botones, y quien navega con
      // teclado o lector de pantalla perdería el foco (WCAG 2.4.3).
      const nueva = JSON.stringify([datos, store.get().global, store.get().mock]);
      if (nueva !== firma) {
        firma = nueva;
        pintar(datos);
      }
      temporizador = setTimeout(leer, CADA_MS);
    }

    const dejarDeEscuchar = store.subscribe((_s, changed) => {
      if ("window" in changed || "global" in changed) {
        clearTimeout(temporizador);
        leer();
      }
    });

    leer();

    return {
      unmount() {
        parado = true;
        clearTimeout(temporizador);
        dejarDeEscuchar();
      },
    };
  },
};
