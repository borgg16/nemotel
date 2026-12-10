// Paneles del laboratorio de Seguridad UE: control (la secuencia del portal de Edison),
// simulador de ataques, historial (registros del UE y auditoría de acciones) y sesiones
// guardadas por lab.sh (sus logs, para analizarlos).
//
// Los paneles con formularios se construyen una vez y solo se actualizan en cada refresco,
// para no perder el foco ni lo escrito. Todo lo que ejecuta algo pasa por postAccion().

import { CONFIG } from "../../config.js";
import { getJSON } from "../../core/api.js";
import { clear, h } from "../../core/dom.js";
import { fmt, fmt1, withUnit } from "../../core/format.js";
import { icon } from "../../core/icons.js";
import { badge } from "../../core/status.js";
import { panelHead } from "../../shared/panel.js";
import { cabecerasAccion } from "../../shared/token.js";
import { stateMessage } from "../../shared/state-message.js";

/**
 * POST a una ruta con efecto real (control, simulador, acciones sobre un UE).
 * El backend exige la cabecera X-Nemotel (una web ajena no puede enviarla sin permiso, por CORS)
 * y el token de acciones (otro programa del equipo no lo conoce): ver shared/token.js.
 */
export async function postAccion(path) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 15000);
  try {
    const response = await fetch(CONFIG.apiBase + path, {
      method: "POST",
      headers: cabecerasAccion({ Accept: "application/json" }),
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
    titulo: "Todo",
    acciones: [
      { id: "levantar_todo", label: "Levantar todo" },
      { id: "detener_todo", label: "Detener todo", confirmar: true },
      { id: "detener_todo_y_core", label: "Detener todo y el core", confirmar: true },
    ],
  },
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
      subtitle: "Todo de una vez o pieza a pieza · con ZMQ, iniciar el UE reinicia el gNB si hace falta",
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

// --- Sesiones guardadas por lab.sh ----------------------------------------------------------------

function tamano(bytes) {
  if (bytes >= 1e6) return withUnit(fmt1(bytes / 1e6), "MB");
  if (bytes >= 1e3) return withUnit(fmt1(bytes / 1e3), "kB");
  return withUnit(fmt(bytes), "B");
}

/** Panel de sesiones guardadas, con un visor de sus ficheros. Devuelve { panel, cargar() }:
 *  no se refresca solo (las sesiones solo cambian al parar el laboratorio). */
export function panelSesiones({ api, toast }) {
  const lista = h("div");
  const visor = h("div", { class: "su-ses__visor", hidden: true });
  const actual = { sesion: null, fichero: null, fin: null, buscar: "", problemas: false };

  const titulo = h("h3", { class: "su-hist__titulo" });
  const buscar = h("input", {
    class: "select su-ses__buscar",
    type: "search",
    placeholder: "Buscar en el fichero (Intro)",
    "aria-label": "Buscar en el fichero",
    onChange: (event) => {
      actual.buscar = event.target.value;
      verFichero();
    },
  });
  const soloProblemas = h(
    "button",
    {
      type: "button",
      class: "btn",
      "aria-pressed": "false",
      onClick: () => {
        actual.problemas = !actual.problemas;
        soloProblemas.setAttribute("aria-pressed", String(actual.problemas));
        soloProblemas.classList.toggle("btn--active", actual.problemas);
        verFichero();
      },
    },
    "Solo errores y avisos",
  );
  const cuenta = h("p", { class: "cell-sub su-ses__cuenta", role: "status" });
  const texto = h("pre", { class: "su-ses__texto mono", tabindex: "0", "aria-label": "Contenido del fichero" });
  visor.append(titulo, h("div", { class: "su-ses__controles" }, buscar, soloProblemas), cuenta, texto);

  async function verFichero() {
    if (!actual.sesion) return;
    const q = new URLSearchParams({ buscar: actual.buscar, problemas: String(actual.problemas), limite: "1000" });
    const ruta = `${api}/sesiones/${encodeURIComponent(actual.sesion)}/${encodeURIComponent(actual.fichero)}?${q}`;
    titulo.textContent = `${actual.fichero.replace(/\.gz$/, "")} · sesión que terminó el ${hora(actual.fin)}`;
    visor.hidden = false;
    try {
      const r = await getJSON(ruta);
      texto.textContent = r.lineas.join("\n") || "(ninguna línea cumple el filtro)";
      cuenta.textContent =
        r.total > r.lineas.length
          ? `Últimas ${fmt(r.lineas.length)} de ${fmt(r.total)} líneas`
          : `${fmt(r.total)} líneas`;
      texto.scrollTop = texto.scrollHeight;
    } catch (error) {
      texto.textContent = "";
      cuenta.textContent = `No se pudo leer el fichero: ${error.message}`;
    }
  }

  function abrir(sesion, fichero, fin) {
    Object.assign(actual, { sesion, fichero, fin });
    verFichero();
  }

  function pintar(datos) {
    clear(lista);
    if (datos.sesiones.length === 0) {
      lista.append(
        stateMessage({
          icon: "info",
          title: "Aún no hay sesiones guardadas",
          detail: `lab.sh guarda los logs de cada sesión en ${datos.carpeta} al parar el laboratorio (./lab.sh stop).`,
          compact: true,
        }),
      );
      return;
    }
    lista.append(
      h(
        "div",
        { class: "table-wrap su-hist__tabla" },
        h(
          "table",
          { class: "data", "aria-label": "Sesiones guardadas" },
          h(
            "thead",
            {},
            h(
              "tr",
              {},
              h("th", { scope: "col" }, "Fin de la sesión"),
              h("th", { scope: "col", class: "num-col" }, "Registros"),
              h("th", { scope: "col" }, "Errores y avisos"),
              h("th", { scope: "col" }, "Ficheros"),
            ),
          ),
          h(
            "tbody",
            {},
            datos.sesiones.map((s) =>
              h(
                "tr",
                {},
                h("td", { class: "mono" }, hora(s.fin)),
                h(
                  "td",
                  { class: "num-col mono num" },
                  fmt(s.registros),
                  s.fallos > 0 && h("div", { class: "cell-sub" }, s.fallos === 1 ? "1 fallido" : `${fmt(s.fallos)} fallidos`),
                ),
                h(
                  "td",
                  {},
                  s.problemas > 0
                    ? badge("warning", { label: `${fmt(s.problemas)} líneas`, compact: true })
                    : badge("ok", { label: "Ninguno", compact: true }),
                ),
                h(
                  "td",
                  {},
                  h(
                    "div",
                    { class: "su-ses__ficheros" },
                    s.ficheros.map((f) =>
                      h(
                        "button",
                        { type: "button", class: "btn", title: tamano(f.bytes), onClick: () => abrir(s.id, f.nombre, s.fin) },
                        f.nombre.replace(/\.gz$/, ""),
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }

  async function cargar() {
    try {
      pintar(await getJSON(`${api}/sesiones`));
    } catch (error) {
      clear(lista);
      lista.append(
        stateMessage({ icon: "x-circle", title: "No se pudieron cargar las sesiones", detail: error.message, compact: true }),
      );
    }
  }

  const actualizar = h(
    "button",
    {
      type: "button",
      class: "btn",
      onClick: async () => {
        await cargar();
        toast("Sesiones actualizadas");
      },
    },
    "Actualizar",
  );

  const panel = h(
    "section",
    { class: "panel", "aria-labelledby": "su-ses-titulo" },
    panelHead({
      id: "su-ses-titulo",
      title: "Sesiones guardadas",
      subtitle: "Los logs de cada sesión del laboratorio (lab.sh) · sus registros también pasan al historial",
      iconName: "table",
      right: actualizar,
    }),
    lista,
    visor,
  );

  return { panel, cargar };
}

// --- Configuración del laboratorio (nemotel.env y lo que se encuentra solo) ------------------------

/** Panel con cada ruta, ejecutable y nombre que usa el laboratorio, de dónde sale y, si falta,
 *  dónde se ha buscado y qué variable poner en nemotel.env. Devuelve { panel, cargar() }. */
export function panelConfiguracion({ api, toast }) {
  const resumen = h("p", { class: "su-conf__resumen", role: "status" });
  const tabla = h("div");
  const detalles = h(
    "details",
    { class: "su-conf" },
    h("summary", { class: "su-conf__summary" }, "Ver todos los ajustes"),
    tabla,
  );

  function pintar(datos) {
    clear(resumen);
    const env = datos.fichero_env
      ? `nemotel.env: ${datos.fichero_env}`
      : "Sin nemotel.env: valores por defecto y lo que se ha encontrado en la carpeta personal.";
    if (datos.faltan > 0) {
      resumen.append(
        badge("critical", { label: datos.faltan === 1 ? "Falta 1 ajuste" : `Faltan ${fmt(datos.faltan)} ajustes`, compact: true }),
        h("span", { class: "mono muted" }, env),
      );
      detalles.open = true; // si falta algo, se ve sin tener que abrirlo
    } else {
      resumen.append(badge("ok", { label: "Todo encontrado", compact: true }), h("span", { class: "mono muted" }, env));
    }
    clear(tabla);
    tabla.append(
      h(
        "div",
        { class: "table-wrap" },
        h(
          "table",
          { class: "data", "aria-label": "Ajustes del laboratorio" },
          h(
            "thead",
            {},
            h(
              "tr",
              {},
              h("th", { scope: "col" }, "Ajuste"),
              h("th", { scope: "col" }, "Valor"),
              h("th", { scope: "col" }, "Estado"),
              h("th", { scope: "col" }, "Variable"),
            ),
          ),
          h(
            "tbody",
            {},
            datos.ajustes.map((a) =>
              h(
                "tr",
                {},
                h("td", {}, a.titulo),
                h("td", {}, h("div", { class: "mono su-conf__valor" }, a.valor), a.mensaje && h("div", { class: "cell-sub" }, a.mensaje)),
                h(
                  "td",
                  {},
                  a.estado === "na"
                    ? h("span", { class: "muted" }, "—")
                    : badge(a.estado, { label: { ok: "Encontrado", warning: "Aún no existe", critical: "No encontrado" }[a.estado], compact: true }),
                ),
                h("td", {}, a.variable ? h("code", { class: "mono" }, a.variable) : "—", h("div", { class: "cell-sub" }, a.origen)),
              ),
            ),
          ),
        ),
      ),
    );
  }

  async function cargar() {
    try {
      pintar(await getJSON(`${api}/configuracion`));
    } catch (error) {
      clear(resumen);
      resumen.append(badge("nodata", { label: "Sin datos", compact: true }), h("span", {}, `No se pudo leer la configuración: ${error.message}`));
    }
  }

  const comprobar = h(
    "button",
    {
      type: "button",
      class: "btn",
      onClick: async () => {
        await cargar();
        toast("Configuración comprobada de nuevo");
      },
    },
    "Volver a comprobar",
  );

  const panel = h(
    "section",
    { class: "panel", "aria-labelledby": "su-conf-titulo" },
    panelHead({
      id: "su-conf-titulo",
      title: "Configuración del laboratorio",
      subtitle: "Rutas, ejecutables y nombres · nemotel.env o búsqueda en los sitios habituales",
      iconName: "sliders",
      right: comprobar,
    }),
    resumen,
    detalles,
  );

  return { panel, cargar };
}

// --- Secuencia de arranque con tiempos (T24) ------------------------------------------------------

const ACCION_LAB = {
  iniciar_ue: "Iniciar UE",
  reiniciar_ue: "Reiniciar UE",
  iniciar_gnb: "Iniciar gNB",
  reiniciar_gnb: "Reiniciar gNB",
  levantar_todo: "Levantar todo",
};

// Estado de un paso → insignia (siempre con icono y texto, nunca solo color)
const PASO = {
  ok: ["ok", "Hecho"],
  aviso: ["warning", "Aviso"],
  error: ["critical", "Error"],
  en_curso: ["na", "En curso"],
  pendiente: ["nodata", "Pendiente"],
  omitido: ["na", "No hacía falta"],
};

const RESULTADO_SEC = {
  ok: ["ok", "Correcta"],
  error: ["critical", "Fallida"],
  en_curso: ["na", "En curso"],
};

const seg1 = (s) => withUnit(s < 1 ? fmt(s) : fmt1(s), "s"); // 0,04 s; 4,9 s

function insignia(tabla, estado) {
  const [st, label] = tabla[estado] ?? ["nodata", estado];
  return badge(st, { label, compact: true });
}

/** Panel de la secuencia de arranque: lista de pasos con su tiempo y el total, en vivo mientras
 *  se ejecuta y conservada hasta el siguiente intento. Devuelve { panel, update(control) }. */
export function panelSecuencia({ api }) {
  const resumen = h("div", { class: "su-seq__resumen", role: "status" });
  const lista = h("ol", { class: "su-seq__lista" });
  const anteriores = h("div", { class: "su-seq__anteriores" });
  let firma = "";
  let ultimaCargada = "";

  function pintarPaso(paso, total, numero) {
    const ancho = total > 0 && paso.duracion_s ? Math.max(1, Math.round((paso.duracion_s / total) * 100)) : 0;
    return h(
      "li",
      { class: `su-seq__paso su-seq__paso--${paso.estado}` },
      h("span", { class: "su-seq__num mono", "aria-hidden": "true" }, String(numero)),
      h(
        "div",
        { class: "su-seq__cuerpo" },
        h(
          "div",
          { class: "su-seq__linea" },
          h("span", { class: "su-seq__nombre" }, paso.nombre),
          insignia(PASO, paso.estado),
          h(
            "span",
            { class: "su-seq__tiempos mono num" },
            paso.duracion_s != null ? seg1(paso.duracion_s) : "—",
            paso.desde_inicio_s != null && h("span", { class: "muted" }, ` · +${fmt1(paso.desde_inicio_s)} s`),
          ),
        ),
        ancho > 0 && h("div", { class: "su-seq__barra", "aria-hidden": "true" }, h("span", { style: `width: ${ancho}%` })),
        paso.detalle && h("div", { class: "cell-sub" }, paso.detalle),
      ),
    );
  }

  function pintarAnteriores(datos) {
    clear(anteriores);
    const previas = datos.disponible ? datos.secuencias.slice(1) : [];
    if (previas.length === 0) return;
    const correctas = previas.filter((s) => s.estado === "ok");
    const media = correctas.length ? correctas.reduce((a, s) => a + s.total_s, 0) / correctas.length : null;
    anteriores.append(
      h(
        "h3",
        { class: "su-hist__titulo" },
        "Arranques anteriores",
        media != null && h("span", { class: "muted mono" }, ` · media de los correctos ${seg1(media)}`),
      ),
      h(
        "div",
        { class: "table-wrap" },
        h(
          "table",
          { class: "data", "aria-label": "Arranques anteriores" },
          h(
            "thead",
            {},
            h(
              "tr",
              {},
              h("th", { scope: "col" }, "Inicio"),
              h("th", { scope: "col" }, "Acción"),
              h("th", { scope: "col" }, "Resultado"),
              h("th", { scope: "col", class: "num-col" }, "Total"),
            ),
          ),
          h(
            "tbody",
            {},
            previas.map((s) =>
              h(
                "tr",
                {},
                h("td", { class: "mono" }, hora(s.inicio)),
                h("td", {}, ACCION_LAB[s.accion] ?? s.accion),
                h("td", {}, insignia(RESULTADO_SEC, s.estado), s.estado === "error" && s.mensaje && h("div", { class: "cell-sub" }, s.mensaje)),
                h("td", { class: "num-col mono num" }, seg1(s.total_s)),
              ),
            ),
          ),
        ),
      ),
    );
  }

  async function cargarAnteriores() {
    try {
      pintarAnteriores(await getJSON(`${api}/secuencias?limite=6`));
    } catch {
      clear(anteriores); // es un extra: si falla, se queda la secuencia actual
    }
  }

  function update(control) {
    const sec = control.secuencia;
    const nueva = JSON.stringify(sec);
    if (nueva === firma) return;
    firma = nueva;
    clear(resumen);
    clear(lista);
    if (!sec) {
      resumen.append(
        stateMessage({
          icon: "clock",
          title: "Aún no hay ninguna secuencia",
          detail: "Al iniciar o reiniciar el gNB o el UE desde «Laboratorio», aquí aparece cada paso con su tiempo y el total.",
          compact: true,
        }),
      );
      return;
    }
    resumen.append(
      insignia(RESULTADO_SEC, sec.estado),
      h("span", { class: "su-seq__total mono num" }, `Total ${seg1(sec.total_s)}`),
      h("span", { class: "mono muted" }, `${ACCION_LAB[sec.accion] ?? sec.accion} · ${hora(sec.inicio)}`),
      sec.estado === "error" && sec.mensaje && h("span", { class: "su-seq__error" }, sec.mensaje),
    );
    sec.pasos.forEach((paso, i) => lista.append(pintarPaso(paso, sec.total_s, i + 1)));
    // La lista de anteriores solo cambia cuando termina una secuencia
    const clave = `${sec.inicio}|${sec.estado}`;
    if (sec.estado !== "en_curso" && clave !== ultimaCargada) {
      ultimaCargada = clave;
      cargarAnteriores();
    }
  }

  const panel = h(
    "section",
    { class: "panel", "aria-labelledby": "su-seq-titulo" },
    panelHead({
      id: "su-seq-titulo",
      title: "Secuencia de arranque",
      subtitle: "gNB → gNB started → N2 → UE → IP → túnel · cada paso con su tiempo · se conserva hasta el siguiente intento",
      iconName: "clock",
    }),
    resumen,
    lista,
    anteriores,
  );

  return { panel, update };
}
