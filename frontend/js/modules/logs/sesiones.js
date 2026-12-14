// Vista «Sesiones guardadas» de Logs: los logs que scripts/lab.sh archiva al parar el gNB o el laboratorio
// (Logs/old/<fecha_hora>/). Se elige una sesión y un fichero, y se leen sus líneas con su número, todas, las
// que contienen un texto o solo los errores y avisos. Solo lectura.

import { clear, h } from "../../core/dom.js";
import { icon } from "../../core/icons.js";
import { stateMessage } from "../../shared/state-message.js";
import { bytes, copiar, entero, fechaLarga, iconoLocal, logsApi } from "./comun.js";

export function vistaSesiones({ toast }) {
  const local = { sesiones: [], sesion: null, fichero: null, q: "", problemas: false, cargada: false };

  const lista = h("ul", { class: "lg-ses__lista", "aria-label": "Sesiones guardadas" });
  const selFichero = h("select", { class: "select", "aria-label": "Fichero de la sesión" });
  const buscador = h("input", { class: "input mono", type: "search", placeholder: "Buscar en el fichero…", "aria-label": "Buscar en el fichero" });
  const casilla = h("input", { type: "checkbox", id: "lg-ses-problemas" });
  const btnCopiar = h("button", {
    type: "button",
    class: "btn",
    disabled: true,
    onClick: () => local.ultimoTexto && copiar(local.ultimoTexto, toast, "Líneas copiadas"),
  }, iconoLocal("copy", { size: 14 }), "Copiar visibles");
  const enlaceDescarga = h("a", { class: "btn", href: "#", download: "", hidden: true }, icon("arrow-right", { size: 14 }), "Descargar");
  const resumen = h("p", { class: "muted mono", "aria-live": "polite" });
  const lineas = h("pre", { class: "lg-ses__lineas mono", tabindex: "0", "aria-label": "Líneas del fichero" });
  const carpeta = h("p", { class: "panel__sub mono" });

  let espera = 0;
  buscador.addEventListener("input", () => {
    clearTimeout(espera);
    espera = setTimeout(() => { local.q = buscador.value.trim(); leerFichero(); }, 300);
  });
  casilla.addEventListener("change", () => { local.problemas = casilla.checked; leerFichero(); });
  selFichero.addEventListener("change", () => { local.fichero = selFichero.value; leerFichero(); });

  const el = h(
    "section",
    { class: "panel lg-ses", "aria-labelledby": "lg-ses-titulo" },
    h("header", { class: "panel__head" },
      h("div", {}, h("h2", { id: "lg-ses-titulo", class: "panel__title" }, "Sesiones guardadas"), carpeta)),
    h("div", { class: "lg-ses__cuerpo" },
      h("nav", { class: "lg-ses__nav" }, lista),
      h("div", { class: "lg-ses__visor" },
        h("div", { class: "lg-ses__barra" }, selFichero, buscador,
          h("label", { class: "lg-casilla", for: "lg-ses-problemas" }, casilla, h("span", {}, "Solo errores y avisos")),
          btnCopiar, enlaceDescarga),
        resumen,
        lineas)),
  );

  function pintarLista() {
    clear(lista);
    if (!local.sesiones.length) {
      lista.append(h("li", {}, stateMessage({
        icon: "info", compact: true, title: "No hay sesiones guardadas",
        detail: "Se guardan al parar el gNB o todo el laboratorio desde NEMOTEL (scripts/lab.sh).",
      })));
      return;
    }
    for (const s of local.sesiones) {
      const actual = s.id === local.sesion;
      lista.append(h("li", {}, h("button", {
        type: "button", class: "lg-ses__item", "aria-current": actual ? "true" : null,
        onClick: () => elegirSesion(s.id),
      },
      h("span", { class: "mono" }, fechaLarga(s.fin)),
      h("span", { class: "muted mono" }, `${s.ficheros.length} ficheros`),
      s.problemas ? h("span", { class: "chip chip--warning", title: "Total de avisos y errores en los registros de la sesión" }, icon("alert-triangle", { size: 12 }), `${entero(s.problemas)} avisos`) : null)));
    }
  }

  function elegirSesion(id) {
    local.sesion = id;
    const s = local.sesiones.find((x) => x.id === id);
    const logs = (s?.ficheros ?? []).filter((f) => f.nombre.includes(".log"));
    const todos = s?.ficheros ?? [];
    selFichero.replaceChildren(...todos.map((f) => h("option", { value: f.nombre }, `${f.nombre} · ${bytes(f.bytes)}`)));
    local.fichero = (logs.find((f) => f.nombre.startsWith("ue")) ?? logs[0] ?? todos[0])?.nombre ?? null;
    if (local.fichero) selFichero.value = local.fichero;
    pintarLista();
    leerFichero();
  }

  async function leerFichero() {
    if (!local.sesion || !local.fichero) {
      clear(lineas);
      resumen.textContent = "";
      local.ultimoTexto = "";
      btnCopiar.disabled = true;
      enlaceDescarga.hidden = true;
      return;
    }
    resumen.textContent = "Leyendo…";
    enlaceDescarga.href = logsApi.urlDescargaSesion(local.sesion, local.fichero);
    enlaceDescarga.download = `${local.sesion}_${local.fichero}`;
    enlaceDescarga.hidden = false;
    try {
      const datos = await logsApi.lineasSesion(local.sesion, local.fichero, { buscar: local.q, problemas: local.problemas, limite: 2000 });
      local.ultimoTexto = datos.lineas.map((l) => `${l.n}: ${l.texto}`).join("\n");
      btnCopiar.disabled = datos.lineas.length === 0;
      clear(lineas).append(...datos.lineas.map((l) =>
        h("span", { class: "ev__linea" }, h("span", { class: "ev__n", "aria-hidden": "true" }, String(l.n)), l.texto, "\n")));
      resumen.textContent = datos.total > datos.lineas.length
        ? `${entero(datos.total)} líneas en este fichero cumplen el filtro: se ven las últimas ${entero(datos.lineas.length)}`
        : `${entero(datos.total)} líneas en este fichero`;
    } catch (error) {
      clear(lineas);
      local.ultimoTexto = "";
      btnCopiar.disabled = true;
      resumen.textContent = `No se pudo leer: ${error.detail || error.message}`;
    }
  }

  async function cargar() {
    try {
      const datos = await logsApi.sesiones();
      local.sesiones = datos.sesiones;
      const etiquetaCarpeta = datos.carpeta ? datos.carpeta.split("/").slice(-2).join("/") : "Logs/old";
      carpeta.textContent = datos.existe ? etiquetaCarpeta : `${etiquetaCarpeta} (todavía no existe)`;
      if (!local.sesion && local.sesiones.length) elegirSesion(local.sesiones[0].id);
      else pintarLista();
    } catch (error) {
      toast(`No se pudieron leer las sesiones guardadas: ${error.detail || error.message}`);
    }
  }

  return {
    el,
    mostrar(visible) { if (visible) cargar(); },
    enfocarBusqueda() { buscador.focus(); buscador.select(); },
    destruir() { clearTimeout(espera); },
  };
}
