// Paneles del laboratorio de Seguridad UE: control (la secuencia del portal de Edison),
// simulador de ataques e historial (registros del UE y auditoría de acciones).
//
// Los paneles con formularios se construyen una vez y solo se actualizan en cada refresco,
// para no perder el foco ni lo escrito. Todo lo que ejecuta algo pasa por postAccion().

import { CONFIG } from "../../config.js";
import { clear, h } from "../../core/dom.js";
import { fmt, withUnit } from "../../core/format.js";
import { icon } from "../../core/icons.js";
import { badge } from "../../core/status.js";
import { panelHead } from "../../shared/panel.js";
import { stateMessage } from "../../shared/state-message.js";

/**
 * POST a una ruta con efecto real (control, simulador, acciones sobre un UE).
 * El backend exige la cabecera X-Nemotel: una web ajena no puede enviarla sin permiso (CORS),
 * así que ninguna otra página abierta en el navegador puede pedir estas acciones.
 */
export async function postAccion(path) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 15000);
  try {
    const response = await fetch(CONFIG.apiBase + path, {
      method: "POST",
      headers: { Accept: "application/json", "X-Nemotel": "1" },
      signal: controller.signal,
    });
    let body = null;
    try {
      body = await response.json();
    } catch {
      // la respuesta no era JSON
    }
    if (!response.ok) {
      const detail = body?.detail;
      const texto = Array.isArray(detail) ? detail.map((d) => d.msg).join("; ") : detail;
      throw new Error(texto ? String(texto) : `HTTP ${response.status}`);
    }
    return body;
  } catch (error) {
    if (error?.name === "AbortError") throw new Error("La API no respondió a tiempo");
    if (error instanceof TypeError) throw new Error("No se puede contactar con la API");
    throw error;
  } finally {
    clearTimeout(timer);
  }
}

/**
 * Botón que pide una segunda pulsación para lo que corta el servicio (parar, bloquear…).
 * El estado de la confirmación vive en `confirmacion`, así sobrevive a los repintados.
 */
export function confirmar(confirmacion, clave, accion) {
  const ahora = Date.now();
  if (confirmacion.clave === clave && confirmacion.hasta > ahora) {
    confirmacion.clave = null;
    accion();
    return true;
  }
  confirmacion.clave = clave;
  confirmacion.hasta = ahora + 5000;
  return false;
}

export const esperaConfirmacion = (confirmacion, clave) => confirmacion.clave === clave && confirmacion.hasta > Date.now();

function nota(texto, iconName = "info") {
  return h("p", { class: "su-note" }, icon(iconName, { size: 16 }), h("span", {}, texto));
}

// --- Control del laboratorio -------------------------------------------------------------------

const PIEZAS = [
  {
    titulo: "Core",
    acciones: [
      { id: "iniciar_core", label: "Iniciar" },
      { id: "parar_core", label: "Parar", confirmar: true },
    ],
  },
  {
    titulo: "gNB",
    acciones: [
      { id: "iniciar_gnb", label: "Iniciar" },
      { id: "parar_gnb", label: "Parar", confirmar: true },
      { id: "reiniciar_gnb", label: "Reiniciar", confirmar: true },
    ],
  },
  {
    titulo: "UE",
    acciones: [
      { id: "iniciar_ue", label: "Iniciar" },
      { id: "parar_ue", label: "Parar", confirmar: true },
      { id: "reiniciar_ue", label: "Reiniciar" },
    ],
  },
  { titulo: "Red", acciones: [{ id: "preparar_red", label: "Preparar red" }] },
];

function estadoPieza(valor, { si = "En marcha", no = "Parado" } = {}) {
  if (valor === true) return badge("ok", { label: si, compact: true });
  if (valor === false) return badge("critical", { label: no, compact: true });
  return badge("nodata", { label: "Sin datos", compact: true });
}

/** Panel de control. Devuelve { panel, update(control) }. */
export function panelControl({ api, toast, refrescar }) {
  const confirmacion = { clave: null, hasta: 0 };
  const estado = h("dl", { class: "su-lab__estado" });
  const mensaje = h("p", { class: "su-lab__msg mono", role: "status" });
  const aviso = h("div");
  const botones = new Map();
  let control = null;

  async function ejecutar(accion) {
    try {
      const r = await postAccion(`${api}/control/${encodeURIComponent(accion.id)}`);
      toast(r.mensaje);
    } catch (error) {
      toast(`No se pudo ${accion.label.toLowerCase()}: ${error.message}`);
    } finally {
      refrescar();
    }
  }

  function pulsar(pieza, accion) {
    if (!control?.habilitado || control.ocupado) {
      toast(control?.ocupado ? "Hay otra acción en curso; espera a que termine" : control?.motivo ?? "Control desactivado");
      return;
    }
    if (accion.confirmar && !confirmar(confirmacion, accion.id, () => ejecutar(accion))) {
      update(control);
      toast(`Pulsa otra vez «${accion.label}» (${pieza.titulo}) para confirmar`);
      setTimeout(() => update(control), 5100);
      return;
    }
    if (!accion.confirmar) ejecutar(accion);
  }

  const grupos = PIEZAS.map((pieza) =>
    h(
      "div",
      { class: "su-lab__grupo", role: "group", "aria-label": pieza.titulo },
      h("span", { class: "label-caps muted su-lab__pieza" }, pieza.titulo),
      pieza.acciones.map((accion) => {
        const boton = h(
          "button",
          { type: "button", class: "btn", "aria-disabled": "true", onClick: () => pulsar(pieza, accion) },
          accion.label,
        );
        botones.set(accion.id, { boton, accion, pieza });
        return boton;
      }),
    ),
  );

  const panel = h(
    "section",
    { class: "panel", "aria-labelledby": "su-lab-titulo" },
    panelHead({
      id: "su-lab-titulo",
      title: "Laboratorio",
      subtitle: "Core, gNB y UE · con ZMQ, iniciar el UE reinicia el gNB si hace falta",
      iconName: "terminal",
    }),
    aviso,
    estado,
    h("div", { class: "su-lab__botones" }, grupos),
    mensaje,
  );

  function update(nuevo) {
    control = nuevo;
    const activo = control.habilitado && !control.ocupado;
    for (const { boton, accion } of botones.values()) {
      boton.setAttribute("aria-disabled", String(!activo));
      boton.title = control.habilitado ? (control.ocupado ? "Hay otra acción en curso" : "") : control.motivo ?? "";
      const espera = esperaConfirmacion(confirmacion, accion.id);
      boton.textContent = espera ? `¿${accion.label}? Pulsa otra vez` : accion.label;
      boton.classList.toggle("btn--active", espera);
    }

    clear(aviso);
    if (!control.habilitado) {
      aviso.append(nota(control.motivo ?? "Control desactivado.", "slash-circle"));
    }

    clear(estado);
    const hayDatos = [control.core, control.gnb, control.n2, control.ue].some((v) => v !== null);
    if (hayDatos) {
      estado.append(
        h("div", {}, h("dt", { class: "label-caps muted" }, "Core"), h("dd", {}, estadoPieza(control.core))),
        h("div", {}, h("dt", { class: "label-caps muted" }, "gNB"), h("dd", {}, estadoPieza(control.gnb))),
        h(
          "div",
          {},
          h("dt", { class: "label-caps muted" }, "N2 (gNB–AMF)"),
          h("dd", {}, estadoPieza(control.n2, { si: "Conectado", no: "Sin conexión" })),
        ),
        h(
          "div",
          {},
          h("dt", { class: "label-caps muted" }, "UE"),
          h("dd", {}, estadoPieza(control.ue), control.ue_ip && h("span", { class: "mono su-lab__ip" }, control.ue_ip)),
        ),
      );
    }
    estado.hidden = !hayDatos;

    const texto = control.accion_en_curso ? control.mensaje : control.mensaje ?? "";
    mensaje.textContent = texto ? `${control.accion_en_curso ? "En curso · " : "Última acción · "}${texto}` : "";
    mensaje.hidden = !texto;
  }

  return { panel, update };
}

// --- Simulador de ataques ------------------------------------------------------------------------

/** Panel del simulador. Devuelve { panel, update(control) }. */
export function panelSimulador({ api, toast, refrescar }) {
  const form = { direccion: "subida", protocolo: "udp", mbps: 20, segundos: 60 };
  let control = null;

  function seg(nombre, opciones, campo) {
    const botones = opciones.map(([id, label]) =>
      h(
        "button",
        {
          type: "button",
          "aria-pressed": String(form[campo] === id),
          onClick: () => {
            form[campo] = id;
            botones.forEach((b, i) => b.setAttribute("aria-pressed", String(opciones[i][0] === id)));
            pintarFormulario();
          },
        },
        label,
      ),
    );
    return h("div", { class: "seg", role: "group", "aria-label": nombre }, botones);
  }

  function numero(id, campo, min, max) {
    return h("input", {
      id,
      class: "select su-sim__num mono",
      type: "number",
      min,
      max,
      step: 1,
      value: form[campo],
      onChange: (event) => {
        const valor = Math.round(Number(event.target.value));
        form[campo] = Number.isFinite(valor) ? Math.min(max, Math.max(min, valor)) : form[campo];
        event.target.value = form[campo];
      },
    });
  }

  const caudal = numero("su-sim-mbps", "mbps", 1, 100);
  const duracion = numero("su-sim-segundos", "segundos", 5, 300);
  const iniciar = h(
    "button",
    { type: "button", class: "btn", "aria-disabled": "true", onClick: () => lanzar() },
    icon("play", { size: 14 }),
    "Iniciar simulación",
  );
  const parar = h(
    "button",
    { type: "button", class: "btn", "aria-disabled": "true", onClick: () => detener() },
    icon("pause", { size: 14 }),
    "Parar",
  );
  const estado = h("p", { class: "su-lab__msg mono", role: "status" });
  const aviso = h("div");

  function pintarFormulario() {
    caudal.disabled = form.protocolo === "tcp"; // TCP se adapta a lo que dé la celda
  }

  async function lanzar() {
    if (!control?.habilitado || control.simulador_activo) {
      toast(control?.simulador_activo ? "Ya hay una simulación en curso" : control?.motivo ?? "Control desactivado");
      return;
    }
    const q = new URLSearchParams({
      direccion: form.direccion,
      protocolo: form.protocolo,
      mbps: String(form.mbps),
      segundos: String(form.segundos),
    });
    try {
      toast((await postAccion(`${api}/simulador?${q}`)).mensaje);
    } catch (error) {
      toast(`No se pudo iniciar la simulación: ${error.message}`);
    } finally {
      refrescar();
    }
  }

  async function detener() {
    if (!control?.habilitado) {
      toast(control?.motivo ?? "Control desactivado");
      return;
    }
    try {
      toast((await postAccion(`${api}/simulador/parar`)).mensaje);
    } catch (error) {
      toast(`No se pudo parar la simulación: ${error.message}`);
    } finally {
      refrescar();
    }
  }

  const panel = h(
    "section",
    { class: "panel", "aria-labelledby": "su-sim-titulo" },
    panelHead({
      id: "su-sim-titulo",
      title: "Simulador de ataques",
      subtitle: "Tráfico iperf3 entre el UE y el equipo",
      iconName: "alert-triangle",
    }),
    aviso,
    h(
      "div",
      { class: "su-sim__campos" },
      h("div", { class: "su-sim__campo" }, h("span", { class: "label-caps muted" }, "Dirección"), seg("Dirección", [["subida", "Subida"], ["bajada", "Bajada"]], "direccion")),
      h("div", { class: "su-sim__campo" }, h("span", { class: "label-caps muted" }, "Protocolo"), seg("Protocolo", [["udp", "UDP"], ["tcp", "TCP"]], "protocolo")),
      h("label", { class: "su-sim__campo", for: "su-sim-mbps" }, h("span", { class: "label-caps muted" }, "Caudal (Mb/s)"), caudal),
      h("label", { class: "su-sim__campo", for: "su-sim-segundos" }, h("span", { class: "label-caps muted" }, "Duración (s)"), duracion),
    ),
    h("div", { class: "su-lab__botones" }, iniciar, parar),
    nota(
      "Ataque de prueba: UDP de subida a 20 Mb/s. Antes, deja el UE conectado un par de minutos para que tenga " +
        "historial: la regla «exceso de subida» lo marca en segundos y lo mantiene mientras el ataque no pase a ser " +
        "lo habitual (más tiempo cuanto más historial). Para repetir la prueba, reinicia el UE: empieza sin historial.",
    ),
    estado,
  );

  function update(nuevo) {
    control = nuevo;
    iniciar.setAttribute("aria-disabled", String(!control.habilitado || control.simulador_activo));
    parar.setAttribute("aria-disabled", String(!control.habilitado));
    iniciar.title = parar.title = control.habilitado ? "" : control.motivo ?? "";
    clear(aviso);
    if (!control.habilitado) aviso.append(nota(control.motivo ?? "Control desactivado.", "slash-circle"));
    estado.textContent = control.simulador_mensaje ?? "";
    estado.hidden = !control.simulador_mensaje;
    pintarFormulario();
  }

  return { panel, update };
}

// --- Historial ---------------------------------------------------------------------------------------

const TIPO = { estado: "Clasificación", accion: "Acción", simulador: "Simulador", control: "Control" };
const RESULTADO = {
  ok: () => badge("ok", { label: "Correcto", compact: true }),
  error: () => badge("critical", { label: "Error", compact: true }),
  info: () => badge("na", { label: "Información", compact: true }),
};

function hora(ts) {
  const fecha = new Date(ts);
  const dia = fecha.toLocaleDateString("es-ES", { day: "2-digit", month: "2-digit" });
  return `${dia} ${fecha.toLocaleTimeString("es-ES", { hour12: false })}`;
}

const segundos = (s) => withUnit(fmt(s), "s");

function tablaRegistros(registros) {
  if (registros.length === 0) {
    return stateMessage({
      icon: "info",
      title: "Sin registros todavía",
      detail: "Cada intento de registro del UE (leído de ue.log) aparecerá aquí con sus fases.",
      compact: true,
    });
  }
  return h(
    "div",
    { class: "table-wrap su-hist__tabla" },
    h(
      "table",
      { class: "data", "aria-label": "Intentos de registro del UE" },
      h(
        "thead",
        {},
        h(
          "tr",
          {},
          h("th", { scope: "col" }, "Inicio"),
          h("th", { scope: "col" }, "Resultado"),
          h("th", { scope: "col", class: "num-col" }, "Duración"),
          h("th", { scope: "col" }, "Fases"),
          h("th", { scope: "col" }, "UE"),
        ),
      ),
      h(
        "tbody",
        {},
        registros.map((r) =>
          h(
            "tr",
            {},
            h("td", { class: "mono" }, hora(r.inicio)),
            h(
              "td",
              {},
              r.ok ? badge("ok", { label: "Registrado", compact: true }) : badge("critical", { label: "Fallido", compact: true }),
              !r.ok && r.causa && h("div", { class: "cell-sub" }, r.causa),
            ),
            h("td", { class: "num-col mono num" }, segundos(r.duracion_s)),
            h("td", { class: "cell-sub" }, r.fases.map((f) => `${f.nombre} ${segundos(f.segundos)}`).join(" · ")),
            h(
              "td",
              {},
              h("div", { class: "mono" }, [r.rnti, r.ip].filter(Boolean).join(" · ") || "—"),
              r.imsi && h("div", { class: "cell-sub" }, `IMSI ${r.imsi}`),
            ),
          ),
        ),
      ),
    ),
  );
}

function tablaEventos(eventos) {
  if (eventos.length === 0) {
    return stateMessage({
      icon: "info",
      title: "Sin eventos todavía",
      detail: "Aquí quedan los cambios de clasificación de los UEs y cada acción ejecutada, con su resultado.",
      compact: true,
    });
  }
  return h(
    "div",
    { class: "table-wrap su-hist__tabla" },
    h(
      "table",
      { class: "data", "aria-label": "Eventos y acciones" },
      h(
        "thead",
        {},
        h(
          "tr",
          {},
          h("th", { scope: "col" }, "Hora"),
          h("th", { scope: "col" }, "Tipo"),
          h("th", { scope: "col" }, "UE"),
          h("th", { scope: "col" }, "Detalle"),
          h("th", { scope: "col" }, "Resultado"),
        ),
      ),
      h(
        "tbody",
        {},
        eventos.map((e) =>
          h(
            "tr",
            {},
            h("td", { class: "mono" }, hora(e.ts)),
            h("td", {}, TIPO[e.tipo] ?? e.tipo),
            h("td", { class: "mono" }, e.ue ?? "—"),
            h("td", { class: "su-hist__detalle" }, e.detalle),
            h("td", {}, (RESULTADO[e.resultado] ?? RESULTADO.info)()),
          ),
        ),
      ),
    ),
  );
}

/** Panel del historial. Devuelve { panel, update(historial, source) }; solo repinta si cambia. */
export function panelHistorial() {
  const cuerpo = h("div", { class: "su-hist" });
  const panel = h(
    "section",
    { class: "panel", "aria-labelledby": "su-hist-titulo" },
    panelHead({
      id: "su-hist-titulo",
      title: "Historial",
      subtitle: "Registros del UE y registro de auditoría · lo más reciente primero",
      iconName: "clock",
    }),
    cuerpo,
  );
  let anterior = "";

  function update(historial, source) {
    const firma = JSON.stringify([historial, source]);
    if (firma === anterior) return;
    anterior = firma;
    clear(cuerpo);
    if (!historial.disponible) {
      cuerpo.append(
        stateMessage({
          icon: "x-circle",
          title: "El historial no está disponible",
          detail: historial.motivo ?? "No se pudo abrir la base de datos.",
          compact: true,
        }),
      );
      return;
    }
    if (source === "mock") {
      cuerpo.append(nota("Datos de ejemplo: este historial vive en memoria y se pierde al reiniciar el backend."));
    }
    cuerpo.append(
      h("div", { class: "su-hist__bloque" }, h("h3", { class: "su-hist__titulo" }, "Intentos de registro"), tablaRegistros(historial.registros)),
      h("div", { class: "su-hist__bloque" }, h("h3", { class: "su-hist__titulo" }, "Eventos y acciones"), tablaEventos(historial.eventos)),
    );
  }

  return { panel, update };
}
