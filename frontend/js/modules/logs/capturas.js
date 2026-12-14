// Vista «Capturas»: los PCAP del gNB y de cada UE decodificados con tshark, con los ajustes de Wireshark de
// la instalación (DLT de usuario, MAC-NR por UDP). Se elige la captura, se aplica un filtro rápido o uno
// escrito a mano y se abre el árbol de protocolos de un paquete, como en el panel central de Wireshark.
//
// Las capturas cambian poco (NGAP y NAS solo se escriben al parar), así que no se piden en bucle: al cambiar
// algo, con «Actualizar» y cada 15 s si la vista está visible y no en pausa.

import { clear, h } from "../../core/dom.js";
import { icon } from "../../core/icons.js";
import { badge } from "../../core/status.js";
import { actualizarParametrosHash } from "../../core/url-state.js";
import { stateMessage } from "../../shared/state-message.js";
import { bytes, copiar, entero, fechaLarga, hora, iconoLocal, logsApi } from "./comun.js";

const REFRESCO = 15000;

const tipoCaptura = (id) => id.split(".").pop(); // gnb.mac → mac, ue.ue1.nas → nas

export function vistaCapturas({ estado, toast }) {
  const local = { captura: null, manual: "", datos: null, seleccion: null, pidiendo: 0, pausado: false, visible: false, timer: null };

  const selCaptura = h("select", { class: "select", id: "lg-captura", onChange: () => elegir(selCaptura.value) });
  const filtroInput = h("input", {
    type: "text",
    id: "lg-wireshark",
    class: "lg-input mono",
    placeholder: "Filtro de Wireshark, p. ej. nas-5gs.mm.message_type == 0x41",
    autocomplete: "off",
    spellcheck: "false",
  });
  filtroInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") aplicarManual();
  });
  const errorFiltro = h("p", { class: "lg-error", id: "lg-wireshark-error", role: "alert", hidden: true });
  filtroInput.setAttribute("aria-describedby", "lg-wireshark-error");

  const info = h("div", { class: "lg-capinfo" });
  const resumen = h("p", { class: "lg-resumen mono", "aria-live": "polite" });
  const tabla = h("div", { class: "table-wrap lg-tablawrap" });
  const arbol = h("aside", { class: "panel lg-detalle", "aria-labelledby": "lg-arbol-titulo" });
  const ordenBtn = h("button", {
    type: "button",
    class: "btn",
    disabled: true,
    onClick: () => {
      if (!local.datos?.orden_wireshark) return;
      const vacia = local.datos.captura?.tamano_bytes === 0;
      copiar(local.datos.orden_wireshark, toast, vacia ? "Orden copiada (aviso: captura vacía)" : "Orden de Wireshark copiada");
    },
  }, iconoLocal("copy", { size: 14 }), "Copiar orden de Wireshark");

  const el = h(
    "div",
    { class: "lg-capturas" },
    h(
      "div",
      { class: "lg-barra" },
      h("div", { class: "lg-selectores" },
        h("label", { class: "label-caps", for: "lg-captura" }, "Captura"),
        selCaptura,
        h("button", { type: "button", class: "btn", onClick: () => cargar(), title: "Volver a leer la captura" }, iconoLocal("refresh", { size: 14 }), "Actualizar"),
        ordenBtn),
      h("div", { class: "lg-buscador" },
        iconoLocal("filter"),
        h("label", { class: "sr-only", for: "lg-wireshark" }, "Filtro de visualización de Wireshark"),
        filtroInput,
        h("button", { type: "button", class: "btn", onClick: aplicarManual }, "Aplicar"),
        h("button", { type: "button", class: "btn", onClick: limpiarManual, title: "Quitar el filtro escrito a mano" }, "Limpiar")),
      errorFiltro,
    ),
    h(
      "div",
      { class: "lg-cuerpo" },
      h("section", { class: "panel lg-eventos", "aria-labelledby": "lg-paquetes-titulo" },
        h("header", { class: "lg-cab" }, h("h2", { id: "lg-paquetes-titulo", class: "panel__title", tabindex: "-1" }, "Paquetes"), resumen),
        info,
        tabla),
      h("div", { class: "lg-lateral" }, arbol),
    ),
  );

  function filtroAplicable() {
    const f = estado.filtro;
    if (!f?.wireshark) return null;
    const tipo = local.captura && tipoCaptura(local.captura);
    if (f.capturas && tipo && !f.capturas.includes(tipo)) return null;
    return f;
  }

  function parametros() {
    const p = { captura: local.captura, limite: 1000 };
    if (local.manual) p.wireshark = local.manual;
    else if (filtroAplicable()) p.filtro = estado.filtro.id;
    return p;
  }

  // Escribe en la región «polite» solo si el texto cambia: así el lector de pantalla no repite lo mismo cada 15 s
  function decir(texto) {
    if (resumen.textContent !== texto) resumen.textContent = texto;
  }

  // `fondo`: el refresco automático no anuncia «Decodificando…» (solo lo pedido por la persona)
  async function cargar({ fondo = false } = {}) {
    if (!local.captura) return;
    const turno = ++local.pidiendo;
    if (!fondo) decir("Decodificando con tshark…");
    try {
      const datos = await logsApi.paquetes(parametros());
      if (turno !== local.pidiendo) return; // llegó otra petición más nueva
      errorFiltro.hidden = true;
      filtroInput.removeAttribute("aria-invalid");
      pintar(datos);
    } catch (error) {
      if (turno !== local.pidiendo) return;
      if (error.status === 422 && local.manual) {
        errorFiltro.textContent = `${error.detail}. Corrige el filtro: es la misma sintaxis que la barra de Wireshark.`;
        errorFiltro.hidden = false;
        filtroInput.setAttribute("aria-invalid", "true");
        decir("Filtro no válido");
        return;
      }
      decir("No se pudo leer la captura");
      tabla.dataset.key = "";
      clear(tabla);
      tabla.append(stateMessage({
        icon: "x-circle",
        title: "No se pudo decodificar la captura",
        detail: `${error.detail || error.message}.`,
        action: { label: "Reintentar", onClick: () => cargar() },
        compact: true,
      }));
    } finally {
      programar();
    }
  }

  function programar() {
    clearTimeout(local.timer);
    if (local.visible && !local.pausado) local.timer = setTimeout(() => cargar({ fondo: true }), REFRESCO);
  }

  /** Los datos de la captura (protocolos, tamaño, hora, filtro) y los avisos que la acompañan. */
  function pintarInfo(datos) {
    const c = datos.captura;
    clear(info);
    // filter(Boolean): Element.append escribiría «null» si falta la hora o el filtro
    info.append(...[
      h("span", { class: "chip" }, c.protocolos ?? "—"),
      h("span", { class: "chip" }, bytes(c.tamano_bytes)),
      c.modificado && h("span", { class: "chip", title: fechaLarga(c.modificado) }, `Escrita ${hora(c.modificado)}`),
      datos.filtro_wireshark && h("code", { class: "lg-filtrows", title: "Filtro de visualización aplicado" }, datos.filtro_wireshark),
    ].filter(Boolean));
    if (estado.filtro?.wireshark && !local.manual && !filtroAplicable()) {
      info.append(h("p", { class: "lg-nota" }, icon("info", { size: 14 }),
        `El filtro «${estado.filtro.nombre}» no se aplica a una captura ${tipoCaptura(local.captura).toUpperCase()}: se muestran todos los paquetes.`));
    }
    if (datos.aviso && datos.paquetes.length) info.append(h("p", { class: "lg-nota" }, icon("alert-triangle", { size: 14 }), datos.aviso));
  }

  /** Lo que identifica lo pintado: si no cambia, no se repinta (un repintado cada 15 s haría perder el foco y la posición). */
  function claveDe(datos) {
    const c = datos.captura;
    return [c.id, c.estado, c.tamano_bytes, c.modificado, datos.filtro_wireshark, datos.truncado, ...datos.paquetes.map((p) => p.numero)].join("|");
  }

  function tablaPaquetes(paquetes) {
    return h(
      "table",
      { class: "data lg-paquetes", "aria-labelledby": "lg-paquetes-titulo" },
      h("thead", {}, h("tr", {},
        ["Nº", "Hora", "Dir.", "RNTI", "Protocolo", "Información"].map((t) => h("th", { scope: "col" }, t)))),
      h("tbody", {}, paquetes.map((p) => filaPaquete(p))),
    );
  }

  function pintarPaquetes(datos) {
    const enfocado = tabla.contains(document.activeElement) ? document.activeElement.closest("tr")?.dataset.n : null;
    clear(tabla);
    if (!datos.paquetes.length) {
      tabla.append(vacio(datos));
      if (!local.seleccion) pintarArbolVacio();
      return;
    }
    tabla.append(tablaPaquetes(datos.paquetes));
    const sigueSeleccionado = local.seleccion && datos.paquetes.some((p) => p.numero === local.seleccion);
    if (sigueSeleccionado) marcar();
    else abrir(datos.paquetes[0].numero);
    if (enfocado) tabla.querySelector(`tr[data-n="${enfocado}"] button`)?.focus();
  }

  function pintar(datos) {
    local.datos = datos;
    ordenBtn.disabled = !datos.orden_wireshark;
    ordenBtn.title = datos.orden_wireshark ?? "La captura no está disponible";
    pintarInfo(datos);
    const n = entero(datos.paquetes.length);
    decir(datos.truncado ? `Primeros ${n} paquetes (hay más: concreta el filtro)` : `${n} paquetes`);
    const clave = claveDe(datos);
    if (tabla.dataset.key === clave) return;
    tabla.dataset.key = clave;
    pintarPaquetes(datos);
  }

  function vacio(datos) {
    const c = datos.captura;
    if (!c.disponible) {
      return stateMessage({ icon: c.estado === "na" ? "minus-circle" : "slash-circle",
        title: c.estado === "na" ? "Captura desactivada" : "La captura no existe todavía",
        detail: `${c.detalle ?? ""}. ${c.estado === "na" ? "Actívala en la sección pcap de la configuración y vuelve a arrancar." : "Arranca el laboratorio desde Salud para que se cree."}`,
        compact: true });
    }
    if (c.tamano_bytes === 0) {
      return stateMessage({ icon: "clock", title: "La captura está vacía", detail: `${c.detalle}. Los paquetes aparecen al parar el programa (desde Salud o con Ctrl+C en su terminal).`, compact: true });
    }
    return stateMessage({ icon: "info", title: "Ningún paquete cumple el filtro",
      detail: `${datos.aviso ? `${datos.aviso}. ` : ""}La captura tiene paquetes, pero ninguno coincide con «${datos.filtro_wireshark}». Prueba otro filtro rápido o quítalo.`, compact: true });
  }

  function filaPaquete(p) {
    // La fila entera responde al clic; para el teclado y el lector de pantalla, el control es el botón del Nº
    // (una fila con tabindex no es un control y su nombre no se anuncia bien). ↑/↓ pasan de un paquete a otro.
    const boton = h("button", {
      type: "button", class: "lg-pnum", "aria-label": `Paquete ${p.numero}: ${p.protocolo}, ${p.info}`,
      onKeydown: (e) => {
        const ir = e.key === "ArrowDown" ? tr.nextElementSibling : e.key === "ArrowUp" ? tr.previousElementSibling : null;
        if (ir) { e.preventDefault(); ir.querySelector("button")?.focus(); }
      },
    }, String(p.numero));
    const tr = h(
      "tr",
      { class: `lg-pfila${p.aviso ? ` lg-pfila--${p.aviso}` : ""}`, "data-n": p.numero, onClick: () => abrir(p.numero) },
      h("td", { class: "num" }, boton),
      h("td", { class: "num", title: fechaLarga(p.ts) }, hora(p.ts)),
      h("td", {}, p.direccion ? h("span", { class: `lg-dir lg-dir--${p.direccion}`, title: p.direccion === "UL" ? "Subida: del UE al gNB" : "Bajada: del gNB al UE" }, p.direccion) : "—"),
      h("td", { class: "mono" }, p.rnti ?? "—"),
      h("td", { class: "mono lg-proto" }, p.protocolo, p.aviso && h("span", { class: "sr-only" }, p.aviso === "serious" ? " (malformado)" : " (aviso experto)")),
      h("td", { class: "mono lg-info" }, p.aviso && icon(p.aviso === "serious" ? "alert-octagon" : "alert-triangle", { size: 12 }), p.info),
    );
    return tr;
  }

  function marcar() {
    tabla.querySelectorAll("tr[data-n]").forEach((tr) => {
      const boton = tr.querySelector("button");
      if (Number(tr.dataset.n) === local.seleccion) { tr.classList.add("lg-pfila--sel"); boton?.setAttribute("aria-current", "true"); }
      else { tr.classList.remove("lg-pfila--sel"); boton?.removeAttribute("aria-current"); }
    });
  }

  // El foco se queda en la tabla: así se puede seguir con ↑/↓ y el árbol se lee cuando se quiera
  async function abrir(numero) {
    local.seleccion = numero;
    marcar();
    clear(arbol);
    arbol.append(h("header", { class: "lg-detalle__cab" }, h("h3", { id: "lg-arbol-titulo", class: "lg-detalle__titulo", tabindex: "-1" }, `Paquete ${numero}`),
      h("p", { class: "panel__sub mono" }, "Decodificando…")));
    if (local.visible) actualizarParametrosHash({ captura: local.captura, ws: local.manual || null, paq: numero });
    try {
      const d = await logsApi.paquete(local.captura, numero);
      if (local.seleccion !== numero) return;
      const p = local.datos?.paquetes.find((x) => x.numero === numero);
      clear(arbol);
      arbol.append(
        h("header", { class: "lg-detalle__cab" },
          h("div", { class: "lg-detalle__chips" },
            p?.direccion && h("span", { class: `lg-dir lg-dir--${p.direccion}` }, p.direccion),
            p && h("span", { class: "chip" }, p.protocolo),
            p?.aviso && badge(p.aviso, { compact: true, label: p.aviso === "serious" ? "Malformado" : "Aviso experto" })),
          h("h3", { id: "lg-arbol-titulo", class: "lg-detalle__titulo", tabindex: "-1" }, p ? `${numero} · ${p.info}` : `Paquete ${numero}`),
          h("p", { class: "panel__sub mono" }, p ? `${fechaLarga(p.ts)} · ${p.longitud ?? "?"} bytes` : "")),
        h("div", { class: "lg-detalle__traza" },
          h("div", { class: "lg-detalle__trazacab" },
            h("span", { class: "label-caps" }, "Árbol de protocolos (tshark -V)"),
            h("button", { type: "button", class: "btn", onClick: () => copiar(d.texto, toast, "Árbol copiado") }, iconoLocal("copy", { size: 14 }), "Copiar")),
          h("pre", { class: "lg-pre lg-pre--alto", tabindex: "0", role: "region", "aria-label": `Árbol de protocolos del paquete ${numero}` }, d.texto)),
      );
    } catch (error) {
      if (local.seleccion !== numero) return;
      clear(arbol);
      arbol.append(stateMessage({ icon: "x-circle", title: `No se pudo abrir el paquete ${numero}`, detail: `${error.detail || error.message}.`, compact: true }));
    }
  }

  function pintarArbolVacio() {
    clear(arbol);
    arbol.append(stateMessage({ icon: "info", title: "Elige un paquete", detail: "Su árbol de protocolos aparecerá aquí, como en el panel central de Wireshark.", compact: true }));
  }

  function aplicarManual() {
    local.manual = filtroInput.value.trim();
    local.seleccion = null;
    if (local.visible) actualizarParametrosHash({ captura: local.captura, ws: local.manual || null, paq: null });
    cargar();
  }

  function limpiarManual() {
    filtroInput.value = "";
    errorFiltro.hidden = true;
    filtroInput.removeAttribute("aria-invalid");
    if (local.manual) {
      local.manual = "";
      local.seleccion = null;
      if (local.visible) actualizarParametrosHash({ captura: local.captura, ws: null, paq: null });
      cargar();
    }
  }

  function elegir(id) {
    local.captura = id;
    local.seleccion = null;
    selCaptura.value = id;
    if (local.visible) actualizarParametrosHash({ captura: id, ws: local.manual || null, paq: null });
    cargar();
  }

  function pintarCapturas() {
    const caps = estado.fuentes?.capturas ?? [];
    const clave = caps.map((c) => `${c.id}:${c.estado}:${c.tamano_bytes}`).join("|");
    if (selCaptura.dataset.key === clave) return;
    selCaptura.dataset.key = clave;
    selCaptura.replaceChildren(...caps.map((c) => h("option", { value: c.id },
      `${c.nombre}${c.estado === "na" ? " · desactivada" : !c.disponible ? " · no existe" : c.tamano_bytes === 0 ? " · vacía" : ` · ${bytes(c.tamano_bytes)}`}`)));
    if (!local.captura || !caps.some((c) => c.id === local.captura)) {
      // por defecto, la primera con paquetes
      local.captura = (caps.find((c) => c.disponible && c.tamano_bytes > 0) ?? caps[0])?.id ?? null;
    }
    selCaptura.value = local.captura ?? "";
    if (!caps.length) {
      tabla.dataset.key = "";
      clear(tabla);
      tabla.append(stateMessage({ icon: "info", title: "No hay capturas configuradas", detail: "Activa mac_enable o ngap_enable en el gNB, o la sección pcap del UE.", compact: true }));
    }
  }

  return {
    el,
    mostrar(v) {
      local.visible = v;
      if (v) cargar();
      else clearTimeout(local.timer);
    },
    pausar(p) { local.pausado = p; if (!p && local.visible) cargar(); else clearTimeout(local.timer); },
    filtroCambiado() { local.seleccion = null; if (local.visible) cargar(); },
    fuentesCambiadas() { pintarCapturas(); },
    verCapturaDe(ue) {
      const caps = estado.fuentes?.capturas ?? [];
      const id = (ue && caps.find((c) => c.ue === ue && c.disponible && c.tamano_bytes > 0)?.id)
        ?? (ue && caps.find((c) => c.ue === ue)?.id) ?? local.captura;
      if (id) { local.captura = id; selCaptura.value = id; local.seleccion = null; }
    },
    enfocarBusqueda() { filtroInput.focus(); filtroInput.select(); },
    enfocarTitulo() { el.querySelector("#lg-paquetes-titulo")?.focus(); },
    ir({ captura, ws, paq }) {
      if (captura) { local.captura = captura; selCaptura.value = captura; }
      if (ws != null) { local.manual = ws; filtroInput.value = ws; }
      if (paq && Number.isFinite(Number(paq))) local.seleccion = Number(paq);
      if (local.visible) cargar();
    },
    destruir() { clearTimeout(local.timer); local.visible = false; },
  };
}
