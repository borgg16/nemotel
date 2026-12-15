// Paneles de laboratorio de Seguridad UE: estado del laboratorio (solo lectura), simulador de ataques,
// historial (registros del UE y auditoría de acciones, con sus evidencias) y configuración.
//
// Arrancar y parar el laboratorio es del módulo Laboratorio (Salud → «Control del laboratorio»), y las
// sesiones guardadas se leen en la pestaña Logs. Aquí solo queda lo propio de la seguridad del UE.
//
// Los paneles con formularios se construyen una vez y solo se actualizan en cada refresco,
// para no perder el foco ni lo escrito. Todo lo que ejecuta algo pasa por postAccion().

import { getJSON, postAccion as postAccionApi } from "../../core/api.js";
import { clear, h } from "../../core/dom.js";
import { fmt, withUnit } from "../../core/format.js";
import { icon } from "../../core/icons.js";
import { badge } from "../../core/status.js";
import { store } from "../../core/store.js";
import { botonEvidencias } from "../../shared/evidencia.js";
import { panelHead } from "../../shared/panel.js";
import { stateMessage } from "../../shared/state-message.js";
import { locale } from "../../core/i18n.js";

/**
 * POST a una ruta con efecto real (simulador, acciones sobre un UE): core/api.js añade la cabecera X-Nemotel
 * y el token de acciones. El error lleva el motivo que da la API, tal cual.
 */
export async function postAccion(path) {
  try {
    return await postAccionApi(path);
  } catch (error) {
    throw new Error(error.detail || error.message);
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

// --- Estado del laboratorio (solo lectura) -------------------------------------------------------------

function estadoPieza(valor, { si = "En marcha", no = "Parado" } = {}) {
  if (valor === true) return badge("ok", { label: si, compact: true });
  if (valor === false) return badge("critical", { label: no, compact: true });
  return badge("nodata", { label: "Sin datos", compact: true });
}

/** Qué está en marcha y si se pueden ejecutar acciones. Arrancar y parar: Salud → Control del laboratorio. */
export function panelEstadoLab() {
  const estado = h("dl", { class: "su-lab__estado" });
  const mensaje = h("p", { class: "su-lab__msg mono", role: "status" });
  const aviso = h("div");
  const panel = h(
    "section",
    { class: "panel", "aria-labelledby": "su-lab-titulo" },
    panelHead({
      id: "su-lab-titulo",
      title: "Laboratorio",
      subtitle: "Solo lectura · arrancar y parar: Salud → Control del laboratorio",
      iconName: "terminal",
      right: h("a", { class: "btn", href: "#salud/laboratorio" }, icon("arrow-right", { size: 14 }), "Ir al control"),
    }),
    aviso,
    estado,
    mensaje,
  );

  function update(control) {
    clear(aviso);
    if (!control.habilitado) aviso.append(nota(control.motivo ?? "Las acciones sobre el UE están desactivadas.", "slash-circle"));
    else if (control.terminal) aviso.append(nota("Limitar, bloquear o liberar un UE abre una terminal en el equipo para escribir la contraseña de sudo.", "terminal"));
    clear(estado);
    const hayDatos = [control.core, control.gnb, control.n2, control.ue].some((v) => v !== null && v !== undefined);
    if (hayDatos) {
      estado.append(
        h("div", {}, h("dt", { class: "label-caps muted" }, "Core"), h("dd", {}, estadoPieza(control.core))),
        h("div", {}, h("dt", { class: "label-caps muted" }, "gNB"), h("dd", {}, estadoPieza(control.gnb))),
        h("div", {}, h("dt", { class: "label-caps muted" }, "N2 (gNB–AMF)"),
          h("dd", {}, estadoPieza(control.n2, { si: "Conectado", no: "Sin conexión" }))),
        h("div", {}, h("dt", { class: "label-caps muted" }, "UE"),
          h("dd", {}, estadoPieza(control.ue), control.ue_ip && h("span", { class: "mono su-lab__ip" }, control.ue_ip),
            control.limitado && badge("warning", { label: "Subida limitada", compact: true }))),
      );
    }
    estado.hidden = !hayDatos;
    const texto = control.mensaje ?? "";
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
    if (!control?.simulador_habilitado || control.simulador_activo) {
      toast(control?.simulador_activo ? "Ya hay una simulación en curso" : control?.simulador_motivo ?? "Control desactivado");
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
    if (!control?.simulador_habilitado || !control.simulador_activo) {
      toast(control?.simulador_habilitado ? "No hay ninguna simulación en curso" : control?.simulador_motivo ?? "Control desactivado");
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
    const puede = control.simulador_habilitado;
    iniciar.setAttribute("aria-disabled", String(!puede || control.simulador_activo));
    parar.setAttribute("aria-disabled", String(!puede || !control.simulador_activo));
    iniciar.title = parar.title = puede ? "" : control.simulador_motivo ?? "";
    clear(aviso);
    if (!puede) {
      aviso.append(nota(
        store.get().mock
          ? "Simulador inactivo con datos de ejemplo: solo funciona con el laboratorio real."
          : control.simulador_motivo ?? "Control desactivado",
        "slash-circle",
      ));
    } else if (control.simulador_terminal) {
      aviso.append(nota("Al iniciar se abre una terminal en el equipo para escribir la contraseña de sudo; después empieza la simulación.", "terminal"));
    }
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
  const dia = fecha.toLocaleDateString(locale(), { day: "2-digit", month: "2-digit" });
  return `${dia} ${fecha.toLocaleTimeString(locale(), { hour12: false })}`;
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
          h("th", { scope: "col" }, h("span", { class: "sr-only" }, "Evidencias")),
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
            h("td", {}, botonEvidencias(r.evidencias, { titulo: `Intento de registro de ${hora(r.inicio)}` })),
          ),
        ),
      ),
    ),
  );
}

const ORIGEN_EVENTO = {
  estado: "Motor de reglas",
  accion: "Operador / Política",
  simulador: "Simulador",
  control: "Operador",
};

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
          h("th", { scope: "col" }, "Origen"),
          h("th", { scope: "col" }, "UE"),
          h("th", { scope: "col" }, "Detalle"),
          h("th", { scope: "col" }, "Resultado"),
          h("th", { scope: "col" }, h("span", { class: "sr-only" }, "Evidencias")),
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
            h("td", { class: "cell-sub" }, ORIGEN_EVENTO[e.tipo] ?? "Sistema"),
            h("td", { class: "mono" }, e.ue ?? "—"),
            h("td", { class: "su-hist__detalle" }, e.detalle),
            h("td", {}, (RESULTADO[e.resultado] ?? RESULTADO.info)()),
            h("td", {}, botonEvidencias(e.evidencias, { titulo: `${TIPO[e.tipo] ?? e.tipo} · ${hora(e.ts)}` })),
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
