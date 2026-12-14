// Vista «Registros»: eventos del gNB, del core, de los UEs y del control, con niveles, búsqueda y detalle.
//
// El backend lee, interpreta, filtra y agrupa: aquí solo se eligen los parámetros y se pinta.
// Se pide cada 3 s (6 s si se enseña el ruido de PHY, que es mucho más pesado) salvo en pausa.

import { clear, h, poner } from "../../core/dom.js";
import { icon } from "../../core/icons.js";
import { badge } from "../../core/status.js";
import { Stream } from "../../core/stream.js";
import { actualizarParametrosHash, desdeSegunVentana } from "../../core/url-state.js";
import { stateMessage } from "../../shared/state-message.js";
import {
  BLOQUE, NIVELES, bytes, copiar, entero, etiquetaFuente, fechaLarga, hora, iconoLocal, insigniaNivel, logsApi,
} from "./comun.js";

const INTERVALO = 3000;
const INTERVALO_RUIDO = 6000;

export function vistaRegistros({ estado, store, toast, alVerCaptura, alVerUE }) {
  // estado compartido con index.js: { filtro (objeto rápido o null), fuentes (respuesta /fuentes) }
  const local = {
    nivel: null, // nivel mínimo elegido en los botones
    fuente: "", // "" = todas (sin consolas)
    capa: "",
    q: "",
    agrupar: true,
    ocultarRuido: true,
    datos: null,
    seleccion: null, // evento elegido (se conserva aunque desaparezca de la lista)
  };

  // --- Barra de herramientas -------------------------------------------------------------------
  const contadores = {};
  const botonesNivel = [
    botonNivel(null, "Todos", null),
    ...NIVELES.filter((n) => n.id !== "debug").map((n) => botonNivel(n.id, n.label, n.icon)),
  ];

  function botonNivel(id, label, iconName) {
    const cuenta = h("span", { class: "lg-cuenta num" }, "—");
    contadores[id ?? "todos"] = cuenta;
    const b = h(
      "button",
      {
        type: "button",
        class: `lg-chipnivel${id ? ` lg-chipnivel--${id}` : ""}`,
        "aria-pressed": String(id === local.nivel),
        title: id ? `Mostrar ${label.toLowerCase()} o más grave` : "Mostrar todos los niveles",
        onClick: () => {
          local.nivel = id;
          botonesNivel.forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
          refrescar();
        },
      },
      iconName ? icon(iconName, { size: 14 }) : h("span", { class: "lg-punto", "aria-hidden": "true" }),
      h("span", {}, label),
      cuenta,
    );
    return b;
  }

  const selFuente = h("select", { class: "select", id: "lg-fuente", onChange: () => { local.fuente = selFuente.value; refrescar(); } });
  const selCapa = h("select", { class: "select", id: "lg-capa", onChange: () => { local.capa = selCapa.value; refrescar(); } });
  const buscador = h("input", {
    type: "search",
    id: "lg-buscar",
    class: "lg-input",
    placeholder: "Buscar en los registros: NGAP, imsi-001…, PDU, rnti=0x4601",
    autocomplete: "off",
    spellcheck: "false",
  });
  let espera = null;
  buscador.addEventListener("input", () => {
    clearTimeout(espera);
    espera = setTimeout(() => { local.q = buscador.value.trim(); refrescar(); }, 300);
  });

  const casilla = (id, texto, ayuda, clave) => {
    const input = h("input", { type: "checkbox", id, checked: local[clave] });
    input.addEventListener("change", () => {
      local[clave] = input.checked;
      if (clave === "ocultarRuido") stream.setInterval(local.ocultarRuido ? INTERVALO : INTERVALO_RUIDO);
      refrescar();
    });
    return h("label", { class: "lg-casilla", for: id, title: ayuda }, input, h("span", {}, texto));
  };

  const barra = h(
    "div",
    { class: "lg-barra" },
    h("div", { class: "lg-niveles", role: "group", "aria-label": "Nivel mínimo" }, botonesNivel),
    h(
      "div",
      { class: "lg-selectores" },
      h("label", { class: "label-caps", for: "lg-fuente" }, "Fuente"),
      selFuente,
      h("label", { class: "label-caps", for: "lg-capa" }, "Capa"),
      selCapa,
      casilla("lg-agrupar", "Agrupar repetidos", "Une las líneas iguales salvo números (rnti, slots, tiempos) y cuenta cuántas veces salen", "agrupar"),
      casilla("lg-ruido", "Ocultar ruido de radio", "Aparta las capas que escriben una línea por slot: PHY, planificador (SCHED) y MAC", "ocultarRuido"),
    ),
    h(
      "div",
      { class: "lg-buscador" },
      iconoLocal("search"),
      h("label", { class: "sr-only", for: "lg-buscar" }, "Buscar en los registros"),
      buscador,
    ),
  );

  // --- Lista y detalle ----------------------------------------------------------------------------
  const resumen = h("p", { class: "lg-resumen mono", "aria-live": "polite" }, "Cargando registros…");
  const lista = h("ol", { class: "lg-lista", "aria-label": "Eventos, del más reciente al más antiguo" });
  const pie = h("div", { class: "lg-lecturas mono" });
  const detalle = h("aside", { class: "panel lg-detalle", "aria-labelledby": "lg-detalle-titulo" });
  const panelUEs = h("section", { class: "panel lg-ues", "aria-labelledby": "lg-ues-titulo" });

  const columna = h(
    "section",
    { class: "panel lg-eventos", "aria-labelledby": "lg-eventos-titulo" },
    h(
      "header",
      { class: "lg-cab" },
      h("h2", { id: "lg-eventos-titulo", class: "panel__title" }, "Eventos"),
      resumen,
    ),
    lista,
    pie,
  );

  const el = h(
    "div",
    { class: "lg-registros" },
    barra,
    h("div", { class: "lg-cuerpo" }, columna, h("div", { class: "lg-lateral" }, detalle, panelUEs)),
  );

  // --- Datos --------------------------------------------------------------------------------------
  function parametros() {
    const p = { limite: 300, agrupar: local.agrupar, ocultar_ruido: local.ocultarRuido };
    if (estado.filtro?.logs) p.filtro = estado.filtro.id;
    if (local.fuente) p.fuentes = local.fuente;
    if (local.nivel) p.nivel = local.nivel;
    if (local.capa) p.capas = local.capa;
    if (local.q) p.q = local.q;
    const desde = desdeSegunVentana(store?.get?.().window);
    if (desde) p.desde = desde;
    return p;
  }

  function sincronizarUrl() {
    if (estado.vista !== "registros") return;
    actualizarParametrosHash({
      fuente: local.fuente || null,
      nivel: local.nivel || null,
      capa: local.capa || null,
      q: local.q || null,
    });
  }

  const stream = new Stream(() => logsApi.eventos(parametros()), { intervalMs: INTERVALO });
  stream.addEventListener("data", (e) => pintar(e.detail));
  stream.addEventListener("error", (e) => pintarError(e.detail));

  // La región «polite» solo se toca si el texto cambia: el refresco cada 3 s no repite el mismo anuncio
  function decir(texto) {
    if (resumen.textContent !== texto) resumen.textContent = texto;
  }

  // Solo al cambiar algo la persona: el refresco automático no anuncia «Actualizando…»
  function refrescar() {
    sincronizarUrl();
    decir("Actualizando…");
    lista.dataset.key = "";
    stream.refreshNow();
  }

  function nombres() {
    return Object.fromEntries((estado.fuentes?.registros ?? []).map((f) => [f.id, f.nombre]));
  }

  // Opciones de fuente: todas, por bloque (los ids se juntan con comas) y una a una
  function pintarFuentes() {
    const regs = estado.fuentes?.registros ?? [];
    const clave = regs.map((f) => f.id).join("|");
    if (selFuente.dataset.key === clave) return;
    selFuente.dataset.key = clave;
    const porBloque = (b) => regs.filter((f) => f.bloque === b && f.tipo !== "consola").map((f) => f.id).join(",");
    const opciones = [h("option", { value: "" }, "Todas (sin consolas)")];
    for (const b of ["gnb", "core", "ue"]) {
      const ids = porBloque(b);
      if (ids && ids.includes(",")) opciones.push(h("option", { value: ids }, `Todo ${BLOQUE[b]}`));
    }
    const grupo = h("optgroup", { label: "Una fuente" }, regs.map((f) => h("option", { value: f.id, disabled: !f.disponible && f.tipo !== "contenedor" }, f.nombre)));
    selFuente.replaceChildren(...opciones, grupo);
    selFuente.value = local.fuente;
  }

  function pintarCapas(capas) {
    const clave = capas.join("|");
    if (selCapa.dataset.key === clave) return;
    selCapa.dataset.key = clave;
    const actuales = local.capa && !capas.includes(local.capa) ? [local.capa, ...capas] : capas;
    selCapa.replaceChildren(h("option", { value: "" }, "Todas"), ...[...actuales].sort().map((c) => h("option", { value: c }, c)));
    selCapa.value = local.capa;
  }

  function pintarContadores(recuento) {
    const total = Object.values(recuento).reduce((a, b) => a + b, 0) - (recuento.debug ?? 0);
    contadores.todos.textContent = entero(total);
    for (const n of ["critical", "serious", "warning", "info"]) contadores[n].textContent = entero(recuento[n] ?? 0);
  }

  /** El resumen que lee el lector de pantalla: cuántos eventos o grupos y con qué filtro/ventana. */
  function textoResumen(datos) {
    const filtro = estado.filtro?.logs ? ` · filtro «${estado.filtro.nombre}»` : "";
    const w = store?.get?.().window;
    const etiquetaW = { "15m": "últimos 15 min", "1h": "última 1 h", "24h": "últimas 24 h" }[w];
    const ambito = etiquetaW ? ` · ${etiquetaW}` : "";
    const agrup = local.agrupar ? " grupos" : " eventos";
    return datos.truncado
      ? `${entero(datos.eventos.length)} de ${entero(datos.coincidencias)}${agrup}${filtro}${ambito} · los más recientes`
      : `${entero(datos.coincidencias)}${agrup}${filtro}${ambito}`;
  }

  /** Sin cambios, no se repinta: el foco, la posición del scroll y el lector de pantalla no se alteran. */
  function claveDe(eventos) {
    const filtrando = Boolean(local.nivel || local.q || local.capa || estado.filtro);
    return eventos.map((e) => `${e.id}:${e.repeticiones}`).join("|") || `vacio:${filtrando}`;
  }

  function pintarEventos(eventos) {
    const enfocado = document.activeElement?.closest?.(".lg-fila")?.dataset.id;
    clear(lista);
    if (eventos.length === 0) lista.append(h("li", { class: "lg-vacio" }, vacio()));
    else {
      const n = nombres();
      lista.append(...eventos.map((ev) => fila(ev, n)));
    }
    if (enfocado) lista.querySelector(`[data-id="${CSS.escape(enfocado)}"]`)?.focus();
  }

  function pintar(datos) {
    local.datos = datos;
    pintarContadores(datos.recuento);
    pintarCapas(datos.capas);
    decir(textoResumen(datos));
    pintarLecturas(datos.lecturas);
    const clave = claveDe(datos.eventos);
    if (lista.dataset.key === clave) return;
    lista.dataset.key = clave;
    pintarEventos(datos.eventos);
    if (!local.seleccion && datos.eventos.length) seleccionar(datos.eventos[0]);
  }

  function vacio() {
    const hayFiltros = local.nivel || local.q || local.capa || estado.filtro;
    return stateMessage({
      icon: "info",
      title: hayFiltros ? "Ningún evento cumple estos filtros" : "No hay eventos en lo leído",
      detail: hayFiltros
        ? "Los registros se han leído, pero ninguna línea coincide. Quita el filtro rápido, baja el nivel o cambia la búsqueda."
        : "Las fuentes están vacías o sin datos (mira el estado de cada una debajo). Arranca el laboratorio desde Salud para que escriban.",
      action: hayFiltros ? { label: "Quitar filtros", onClick: quitarFiltros } : null,
      compact: true,
    });
  }

  function quitarFiltros() {
    local.nivel = null;
    local.q = "";
    local.capa = "";
    buscador.value = "";
    selCapa.value = "";
    botonesNivel.forEach((x, i) => x.setAttribute("aria-pressed", String(i === 0)));
    estado.quitarFiltroRapido?.();
    refrescar();
  }

  function fila(ev, n) {
    const elegido = local.seleccion && claveEvento(local.seleccion) === claveEvento(ev);
    return h(
      "li",
      {},
      h(
        "button",
        {
          type: "button",
          class: `lg-fila lg-fila--${ev.nivel}`,
          "data-id": ev.id,
          "aria-current": elegido ? "true" : null,
          onClick: () => seleccionar(ev),
        },
        h("time", { class: "lg-hora num", datetime: ev.ts ?? null, title: fechaLarga(ev.ts) }, hora(ev.ts)),
        insigniaNivel(ev.nivel),
        etiquetaFuente(ev, n),
        h("span", { class: "lg-capa mono" }, ev.capa ?? ""),
        h("span", { class: "lg-msg mono" }, ev.mensaje),
        ev.repeticiones > 1
          ? h("span", { class: "lg-rep num", title: `Se repite ${entero(ev.repeticiones)} veces en lo leído` }, `×${entero(ev.repeticiones)}`)
          : h("span", { class: "lg-rep lg-rep--uno", "aria-hidden": "true" }),
      ),
    );
  }

  const claveEvento = (ev) => `${ev.fuente}|${ev.nivel}|${ev.capa}|${ev.mensaje}`;

  // El foco se queda en la lista (para seguir con Tab); el detalle está al lado y se lee cuando se quiera
  function seleccionar(ev) {
    local.seleccion = ev;
    lista.querySelectorAll(".lg-fila").forEach((b) => {
      const mismo = local.datos?.eventos.find((x) => x.id === b.dataset.id);
      if (mismo && claveEvento(mismo) === claveEvento(ev)) b.setAttribute("aria-current", "true");
      else b.removeAttribute("aria-current");
    });
    pintarDetalle(ev);
  }

  function pintarDetalle(ev) {
    const n = nombres();
    const origen = n[ev.fuente] ?? ev.fuente;
    const veces = ev.repeticiones > 1
      ? `${entero(ev.repeticiones)} veces · primera ${hora(ev.primera)} · última ${hora(ev.ts)} (hora local)`
      : `${fechaLarga(ev.ts)} (hora local)`;
    const evidenciaCompleta = `${origen} | ${veces}\n${ev.crudo}`;
    poner(
      detalle,
      h(
        "header",
        { class: "lg-detalle__cab" },
        h("div", { class: "lg-detalle__chips" }, insigniaNivel(ev.nivel), etiquetaFuente(ev, n), ev.capa && h("span", { class: "chip" }, ev.capa)),
        h("h3", { id: "lg-detalle-titulo", class: "lg-detalle__titulo", tabindex: "-1" }, ev.mensaje),
        h("p", { class: "panel__sub mono" }, `${origen} · ${veces}`),
      ),
      h(
        "div",
        { class: "lg-detalle__traza" },
        h("div", { class: "lg-detalle__trazacab" },
          h("span", { class: "label-caps" }, "Línea original (UTC en log)"),
          h("div", { class: "lg-acciones" },
            h("button", { type: "button", class: "btn", onClick: () => copiar(ev.crudo, toast, "Línea copiada") }, iconoLocal("copy", { size: 14 }), "Copiar"),
            ev.repeticiones > 1 && h("button", { type: "button", class: "btn", onClick: () => copiar(evidenciaCompleta, toast, "Evidencia copiada") }, iconoLocal("copy", { size: 14 }), "Copiar evidencia"))),
        h("pre", { class: "lg-pre", tabindex: "0", role: "region", "aria-label": "Línea original del registro" }, ev.crudo),
      ),
      pistas(ev),
    );
  }

  // Atajos útiles desde un evento: buscar su rnti/imsi, ver la captura del mismo procedimiento
  function pistas(ev) {
    const acciones = [];
    const rnti = ev.crudo.match(/rnti=(0x[0-9a-f]{4})/i)?.[1];
    const imsi = ev.crudo.match(/imsi-?(\d{10,15})/i)?.[1] ?? ev.crudo.match(/IMSI=(\d{10,15})/)?.[1];
    if (imsi) acciones.push(h("button", { type: "button", class: "btn", onClick: () => buscar(imsi) }, iconoLocal("search", { size: 14 }), `Todo lo del IMSI ${imsi}`));
    if (rnti) acciones.push(h("button", { type: "button", class: "btn", onClick: () => buscar(`rnti=${rnti}`) }, iconoLocal("search", { size: 14 }), `Todo lo del RNTI ${rnti}`));
    if (estado.filtro?.wireshark) {
      acciones.push(h("button", { type: "button", class: "btn", onClick: () => alVerCaptura(ev.bloque === "ue" ? ev.fuente.split(".")[1] : null) },
        icon("network", { size: 14 }), `Ver «${estado.filtro.nombre}» en la captura`));
    }
    if (!acciones.length) return null;
    return h("div", { class: "lg-detalle__acciones" }, h("span", { class: "label-caps" }, "Seguir el rastro"), h("div", { class: "lg-acciones" }, acciones));
  }

  function buscar(texto) {
    buscador.value = texto;
    local.q = texto;
    refrescar();
  }

  function pintarLecturas(lecturas) {
    const n = nombres();
    clear(pie);
    pie.append(
      ...lecturas.map((l) => {
        const texto = l.estado === "ok"
          ? `${n[l.fuente] ?? l.fuente}: ${bytes(l.leidos_bytes)}${l.desde ? ` desde ${hora(l.desde)}` : ""}`
          : `${n[l.fuente] ?? l.fuente}: ${l.detalle ?? "sin datos"}`;
        return h("span", { class: `lg-lectura lg-lectura--${l.estado}`, title: l.detalle ?? "" },
          h("span", { class: "lg-led", "aria-hidden": "true" }), texto);
      }),
    );
  }

  function pintarError(error) {
    const esValidacion = error?.status === 422 || error?.status === 404;
    decir(esValidacion ? `Consulta no válida: ${error.detail || error.message}` : "Sin conexión con la API");
    if (local.datos && !esValidacion) return;
    lista.dataset.key = "";
    clear(lista);
    lista.append(h("li", { class: "lg-vacio" }, stateMessage({
      icon: esValidacion ? "alert-triangle" : "x-circle",
      title: esValidacion ? "No se pudo aplicar el filtro" : "No se pudieron leer los registros",
      detail: esValidacion
        ? `${error.detail || error.message}. Revisa los filtros o la búsqueda.`
        : `${error.detail || error.message}. Comprueba que el backend está en marcha; se reintenta solo.`,
      action: esValidacion ? { label: "Quitar filtros", onClick: quitarFiltros } : null,
      compact: true,
    })));
  }

  // --- Resumen de los UEs -------------------------------------------------------------------------
  const HITO = {
    ok: ["check-circle", "hecho"], warning: ["alert-triangle", "aviso"], serious: ["x-circle", "fallo"],
    critical: ["alert-octagon", "fallo crítico"],
  };

  function pintarUEs() {
    const ues = estado.fuentes?.ues ?? [];
    // Se repinta solo si algo cambia (cada 10 s llegan las fuentes): un botón con el foco no desaparece
    const clave = JSON.stringify(ues);
    if (panelUEs.dataset.key === clave) return;
    panelUEs.dataset.key = clave;
    clear(panelUEs);
    panelUEs.append(
      h("header", { class: "lg-cab" },
        h("h2", { id: "lg-ues-titulo", class: "panel__title" }, "UEs según su consola"),
        h("p", { class: "panel__sub mono" }, "Pasos de conexión que imprime cada srsue")),
    );
    if (!ues.length) {
      panelUEs.append(stateMessage({
        icon: "info",
        title: "No hay UEs configurados",
        detail: "No se encontró ninguna configuración ue_zmq*.conf con un netns en [gw]. Cada configuración es un UE.",
        compact: true,
      }));
      return;
    }
    panelUEs.append(
      ...ues.map((ue) => h(
        "article",
        { class: "lg-ue" },
        h("div", { class: "lg-ue__cab" },
          h("h3", { class: "lg-ue__nombre" }, `UE ${ue.id}`),
          badge(ue.estado, { compact: true, label: ue.estado === "ok" ? "Conectado" : undefined })),
        h("p", { class: "lg-ue__resumen" }, ue.resumen),
        h("p", { class: "mono muted lg-ue__datos" }, [ue.imsi && `IMSI ${ue.imsi}`, ue.ip && `IP ${ue.ip}`].filter(Boolean).join(" · ") || "—"),
        ue.hitos.length > 0 && h("ol", { class: "lg-hitos" }, ue.hitos.map((x) => {
          const [nombreIcono, texto] = HITO[x.estado] ?? ["info", x.estado];
          return h("li", { class: `lg-hito lg-hito--${x.estado}` }, icon(nombreIcono, { size: 12 }), h("span", { class: "sr-only" }, `${texto}: `), h("span", {}, x.texto));
        })),
        h("div", { class: "lg-acciones" },
          h("button", { type: "button", class: "btn", onClick: () => verUE(ue.id) }, icon("terminal", { size: 14 }), "Ver su registro"),
          h("button", { type: "button", class: "btn", onClick: () => alVerUE(ue.id) }, icon("network", { size: 14 }), "Ver su captura")),
      )),
    );
  }

  function verUE(id) {
    const ids = (estado.fuentes?.registros ?? []).filter((f) => f.ue === id).map((f) => f.id).join(",");
    local.fuente = ids;
    if (![...selFuente.options].some((o) => o.value === ids)) selFuente.append(h("option", { value: ids }, `UE ${id} · registro y consola`));
    selFuente.value = ids;
    refrescar();
  }

  return {
    el,
    iniciar() { stream.start(); },
    pausar(p) { stream.setPaused(p); },
    filtroCambiado() { local.seleccion = null; refrescar(); },
    fuentesCambiadas() { pintarFuentes(); pintarUEs(); },
    enfocarBusqueda() { buscador.focus(); buscador.select(); },
    // Llega desde un enlace (#logs?fuente=…&nivel=…&capa=…&q=…), por ejemplo al recargar o desde una evidencia
    ir({ fuente, nivel, capa, q }) {
      if (fuente) {
        const esLogUe = (f) => {
          if (f.bloque !== "ue") return false;
          return f.tipo === "log";
        };
        const primerUe = (estado.fuentes?.registros ?? []).find(esLogUe)?.id;
        const normalizada = fuente === "ue" && primerUe ? primerUe : fuente;
        local.fuente = normalizada;
        if (![...selFuente.options].some((o) => o.value === normalizada)) {
          selFuente.append(h("option", { value: normalizada }, nombres()[normalizada] ?? normalizada));
        }
        selFuente.value = normalizada;
      }
      if (nivel) {
        local.nivel = nivel;
        const idx = ["critical", "serious", "warning", "info"].indexOf(nivel);
        botonesNivel.forEach((x, i) => x.setAttribute("aria-pressed", String(i === (idx >= 0 ? idx + 1 : 0))));
      }
      if (capa) { local.capa = capa; selCapa.value = capa; }
      if (q != null) { buscador.value = q; local.q = q; }
      local.seleccion = null;
      refrescar();
    },
    destruir() { stream.stop(); clearTimeout(espera); },
  };
}
