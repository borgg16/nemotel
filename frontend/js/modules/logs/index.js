// Módulo Logs: los registros y las capturas del laboratorio en una sola pantalla.
//
// Cómo encaja todo:
//   1. mount() pide las fuentes (registros, capturas, resumen de cada UE) y los filtros rápidos.
//   2. Dos vistas: «Registros» (registros.js) y «Capturas» (capturas.js). Las dos comparten el filtro rápido:
//      un clic en «Registro del UE» filtra las líneas del gNB, del core y del UE y, en la captura, aplica el
//      filtro de Wireshark del mismo procedimiento.
//   3. La pausa es la de la cabecera (Espacio): detiene las dos vistas.
//   4. «/» lleva al buscador de la vista activa.
//
// Solo lectura: la API no cambia nada en el laboratorio. La API es /api/logs/...

import { clear, h } from "../../core/dom.js";
import { icon } from "../../core/icons.js";
import { pageHead } from "../../shared/panel.js";
import { stateMessage } from "../../shared/state-message.js";
import { subpestanas } from "../../shared/subpestanas.js";
import { vistaCapturas } from "./capturas.js";
import { iconoLocal, logsApi } from "./comun.js";
import { vistaRegistros } from "./registros.js";
import { vistaSesiones } from "./sesiones.js";

const GRUPOS = [
  { id: "diagnostico", label: "Diagnóstico" },
  { id: "procedimiento", label: "Procedimientos" },
  { id: "radio", label: "Radio" },
];
const FUENTES_CADA = 10000;

export default {
  id: "logs",
  title: "Logs",
  styles: ["css/logs.css"],

  mount(container, { store, toast, params, sub: vistaInicial }) {
    const estado = { filtro: null, fuentes: null, filtros: [], vista: "registros" };
    const cleanups = [];

    // --- Vistas -----------------------------------------------------------------------------------
    // Al saltar a la captura desde un botón, el foco va al título «Paquetes»: si se quedara en el botón (ya
    // oculto) el teclado y el lector de pantalla se perderían
    const irACaptura = (ue) => { capturas.verCapturaDe(ue); location.hash = "logs/capturas"; capturas.enfocarTitulo(); };
    const registros = vistaRegistros({ estado, store, toast, alVerCaptura: irACaptura, alVerUE: irACaptura });
    const capturas = vistaCapturas({ estado, toast });
    const sesiones = vistaSesiones({ toast });
    estado.quitarFiltroRapido = () => elegirFiltro(null, { silencioso: true });

    // --- Cabecera ---------------------------------------------------------------------------------
    const VISTAS = ["registros", "capturas", "sesiones"];
    const chipFuente = h("span", { class: "chip", hidden: true }, "Datos de ejemplo");
    // La pausa es la de la cabecera (botón «Pausar vista» o Espacio); aquí solo se recuerda que está activa.
    const estadoPausa = h("span", { class: "chip chip--info", hidden: !store.get().paused }, icon("pause", { size: 12 }), "En pausa · Espacio para seguir");

    const cabecera = pageHead({
      id: "lg-titulo",
      title: "Logs",
      description: "Registros y capturas del gNB, el core y los UEs, en solo lectura.",
      right: [chipFuente, estadoPausa],
    });

    // --- Filtros rápidos ----------------------------------------------------------------------------
    // Los 15 filtros no se enseñan siempre: viven en un menú plegable y fuera queda solo el filtro activo
    const filtrosEl = h("div", { class: "lg-rapidos__grupos" });
    const descripcion = h("p", { class: "lg-rapidos__desc", "aria-live": "polite" });
    const menu = h("details", { class: "lg-rapidos__menu" },
      h("summary", { class: "btn" }, iconoLocal("filter", { size: 14 }), "Filtros rápidos"),
      h("div", { class: "lg-rapidos__panel" },
        h("p", { class: "muted lg-rapidos__ayuda" }, "Un clic filtra los registros y la captura a la vez."),
        filtrosEl));
    const rapidos = h(
      "section",
      { class: "lg-rapidos", "aria-label": "Filtros rápidos" },
      h("div", { class: "lg-rapidos__cab" }, menu, descripcion),
    );

    // Los botones se crean una vez y luego solo se cambia aria-pressed y si se ven: al pulsar uno, el foco
    // sigue en él (repintarlos lo mandaría al principio de la página)
    const botones = new Map();
    const grupos = new Map();
    function pintarFiltros() {
      if (!botones.size && estado.filtros.length) {
        clear(filtrosEl);
        for (const g of GRUPOS) {
          const deGrupo = estado.filtros.filter((f) => f.grupo === g.id);
          if (!deGrupo.length) continue;
          const el = h("div", { class: "lg-rapidos__grupo", role: "group", "aria-label": g.label },
            h("span", { class: "lg-rapidos__label mono" }, g.label),
            deGrupo.map((f) => {
              const b = h("button", { type: "button", class: "lg-rapido", "aria-pressed": "false", title: f.descripcion,
                onClick: () => elegirFiltro(estado.filtro?.id === f.id ? null : f) }, f.nombre);
              botones.set(f.id, { b, f });
              return b;
            }));
          grupos.set(g.id, el);
          filtrosEl.append(el);
        }
      }
      for (const { b, f } of botones.values()) {
        b.setAttribute("aria-pressed", String(estado.filtro?.id === f.id));
        b.hidden = !aplica(f);
      }
      for (const [id, el] of grupos) el.hidden = !estado.filtros.some((f) => f.grupo === id && aplica(f));
      pintarDescripcion();
    }

    // Cada vista enseña solo los filtros que tienen una cara para ella
    const aplica = (f) => (estado.vista === "registros" ? Boolean(f.logs) : Boolean(f.wireshark));

    function pintarDescripcion() {
      clear(descripcion);
      const f = estado.filtro;
      if (!f) {
        descripcion.append(h("span", { class: "muted" }, "Sin filtro rápido: se ve todo lo que dejan los filtros de abajo."));
        return;
      }
      descripcion.append(...[
        h("span", { class: "chip chip--info" }, f.nombre),
        h("span", {}, f.descripcion),
        f.wireshark && h("span", { class: "lg-rapidos__ws" }, h("span", { class: "label-caps" }, "Wireshark"), h("code", {}, f.wireshark)),
        h("button", { type: "button", class: "btn btn--link", onClick: () => elegirFiltro(null) }, "Quitar filtro"),
      ].filter(Boolean)); // un filtro sin equivalente en Wireshark no debe escribir «undefined»
    }

    function elegirFiltro(f, { silencioso = false } = {}) {
      estado.filtro = f;
      menu.open = false; // elegido el filtro, el menú se pliega y queda a la vista solo el activo
      pintarFiltros();
      if (!silencioso) registros.filtroCambiado();
      capturas.filtroCambiado();
    }

    // --- Vistas y cambio entre ellas (subpestañas #logs/<vista>) ------------------------------------
    const sub = subpestanas({
      modulo: "logs",
      etiqueta: "Qué mirar",
      vistas: [
        { id: "registros", titulo: "Registros", icono: "terminal", contenido: [registros.el] },
        { id: "capturas", titulo: "Capturas · Wireshark", icono: "network", contenido: [capturas.el] },
        { id: "sesiones", titulo: "Sesiones guardadas", icono: "clock", contenido: [sesiones.el] },
      ],
      alMostrar: alCambiarVista,
    });

    function alCambiarVista(id) {
      estado.vista = id;
      rapidos.hidden = id === "sesiones"; // los filtros rápidos no se aplican a las sesiones guardadas
      // un filtro que solo vale para la otra vista se quita
      if (estado.filtro && !aplica(estado.filtro)) elegirFiltro(null);
      else pintarFiltros();
      capturas.mostrar(id === "capturas");
      sesiones.mostrar(id === "sesiones");
    }

    const raiz = h("div", { class: "lg" }, cabecera, sub.nav, rapidos, ...sub.paneles);
    container.append(raiz);
    // #logs/sesiones o, como antes, #logs?vista=sesiones
    sub.mostrar(vistaInicial ?? (VISTAS.includes(params?.get("vista")) ? params.get("vista") : null));

    // --- Datos comunes ------------------------------------------------------------------------------
    async function cargarFuentes() {
      try {
        estado.fuentes = await logsApi.fuentes();
        chipFuente.hidden = estado.fuentes.source !== "mock";
        registros.fuentesCambiadas();
        capturas.fuentesCambiadas();
      } catch (error) {
        if (!estado.fuentes) toast(`No se pudieron leer las fuentes de logs: ${error.detail || error.message}`);
      }
    }

    (async () => {
      try {
        estado.filtros = (await logsApi.filtros()).filtros;
      } catch (error) {
        filtrosEl.replaceChildren(stateMessage({ icon: "x-circle", title: "No se pudieron cargar los filtros rápidos", detail: `${error.detail || error.message}. Se reintenta al volver a la pestaña.`, compact: true }));
      }
      pintarFiltros();
      await cargarFuentes();
      // Restaura filtros desde la URL (#logs/registros?fuente=…&nivel=…&capa=…&q=… o #logs/capturas?captura=…&ws=…&paq=…)
      if (params && ["fuente", "nivel", "capa", "q"].some((k) => params.has(k))) {
        registros.ir({ fuente: params.get("fuente"), nivel: params.get("nivel"), capa: params.get("capa"), q: params.get("q") });
      }
      if (params && ["captura", "ws", "paq"].some((k) => params.has(k))) {
        capturas.ir?.({ captura: params.get("captura"), ws: params.get("ws"), paq: params.get("paq") });
      }
      registros.iniciar();
      registros.pausar(store.get().paused);
      capturas.pausar(store.get().paused);
    })();

    const timerFuentes = setInterval(() => { if (!store.get().paused) cargarFuentes(); }, FUENTES_CADA);
    cleanups.push(() => clearInterval(timerFuentes));

    cleanups.push(store.subscribe((s, changed) => {
      if ("paused" in changed) {
        estadoPausa.hidden = !s.paused;
        registros.pausar(s.paused);
        capturas.pausar(s.paused);
      }
      if ("window" in changed) registros.filtroCambiado();
    }));

    // «/» enfoca el buscador de la vista activa (si no se está escribiendo ya)
    const alTeclear = (e) => {
      if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey) return;
      const t = e.target;
      if (t instanceof HTMLElement && (t.isContentEditable || ["INPUT", "SELECT", "TEXTAREA"].includes(t.tagName))) return;
      e.preventDefault();
      ({ registros, capturas, sesiones })[estado.vista].enfocarBusqueda();
    };
    window.addEventListener("keydown", alTeclear);
    cleanups.push(() => window.removeEventListener("keydown", alTeclear));

    return {
      irA(vista, nuevos) {
        sub.mostrar(vista);
        // Una evidencia abierta con la pestaña ya montada: se aplica su fuente y su búsqueda
        if (nuevos?.has("fuente") || nuevos?.has("q")) {
          sub.mostrar("registros");
          registros.ir({ fuente: nuevos.get("fuente"), q: nuevos.get("q") });
        }
      },
      unmount() {
        registros.destruir();
        capturas.destruir();
        sesiones.destruir();
        cleanups.forEach((fn) => fn());
      },
    };
  },
};
