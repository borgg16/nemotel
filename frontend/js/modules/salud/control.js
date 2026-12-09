// Control del laboratorio desde Salud: arrancar, parar y reiniciar el core, el gNB, el UE o todo junto.
//
// Cómo encaja:
//   - La API (/api/laboratorio) NO tiene privilegios. Al pulsar un botón abre, en el equipo del laboratorio,
//     una terminal que ejecuta scripts/lab.sh y pide la contraseña de sudo. Sin la contraseña no se hace nada,
//     y la contraseña nunca pasa por la página ni por la API: quien solo tiene la página no puede actuar.
//   - Aquí solo se enseña el estado, se piden las acciones (tras una confirmación que explica las consecuencias)
//     y se sigue el progreso: «esperando la contraseña», cada paso y el resultado.
//   - Si la API no existe (404), el panel se oculta.
//
// El panel se construye una vez y se actualiza en su sitio: no se redibuja cada segundo, así no se pierde
// el foco del teclado.

import { h, clear } from "../../core/dom.js";
import { icon } from "../../core/icons.js";
import { ApiError, getJSON, postAccion } from "../../core/api.js";
import { badge } from "../../core/status.js";
import { panelHead } from "../../shared/panel.js";

const API = "/api/laboratorio";
const SONDEO_REPOSO_MS = 5000; // leer el estado ejecuta órdenes (pgrep, docker, ss): no cada segundo
const SONDEO_OCUPADO_MS = 1000; // mientras hay una acción en curso se sigue su progreso

const sin = (control, clave) => control[clave] === null || control[clave] === undefined;
/** «Ya está parado» → «ya está parado»; solo la primera letra, para no estropear siglas como gNB. */
const enMinuscula = (texto) => (texto ? texto[0].toLowerCase() + texto.slice(1) : texto);
const plural = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`;
const desconexion = (ues) => (ues > 0 ? ` Se desconectarán los ${plural(ues, "UE conectado", "UEs conectados")}.` : "");

const motivoPieza = (c, clave, nombre) => (sin(c, clave) ? `No se pudo comprobar ${nombre}` : null);
const parcial = (c) => [c.core, c.gnb, c.ue].some((v) => v === true) && [c.core, c.gnb, c.ue].some((v) => v === false);

/**
 * Las piezas y lo que se puede hacer con cada una. `motivo(control)` devuelve por qué NO se puede la acción
 * ahora (o null si se puede); `consecuencias` es el texto del diálogo de confirmación.
 */
export const PIEZAS = [
  {
    id: "todo",
    titulo: "Toda la arquitectura",
    detalle: "core, gNB y UE en el orden correcto",
    estado: (c) => (parcial(c) ? "parcial" : [c.core, c.gnb, c.ue].every((v) => v === true) ? true : [c.core, c.gnb, c.ue].every((v) => v === false) ? false : null),
    acciones: [
      {
        id: "iniciar_todo",
        label: "Iniciar todo",
        motivo: (c) => (c.core && c.gnb && c.ue ? "Ya está todo en marcha" : null),
        consecuencias: () => "Se iniciarán, en este orden, lo que no esté ya en marcha: el core, el gNB y el UE. Puede tardar un par de minutos.",
      },
      {
        id: "parar_todo",
        label: "Parar todo",
        peligro: true,
        motivo: (c) => (c.core === false && c.gnb === false && c.ue === false ? "Ya está todo parado" : null),
        consecuencias: (c, ues) => `Se pararán, en este orden, el UE, el gNB y el core.${desconexion(ues)}`,
      },
      {
        id: "reiniciar_todo",
        label: "Reiniciar todo",
        peligro: true,
        motivo: () => null,
        consecuencias: (c, ues) => `Se parará todo (UE, gNB y core) y se volverá a arrancar en el orden correcto. Puede tardar un par de minutos.${desconexion(ues)}`,
      },
    ],
  },
  {
    id: "core",
    titulo: "Core",
    detalle: "Open5GS en Docker",
    estado: (c) => c.core,
    acciones: [
      {
        id: "iniciar_core",
        label: "Iniciar",
        motivo: (c) => motivoPieza(c, "core", "el core") ?? (c.core ? "Ya está en marcha" : null),
      },
      {
        id: "parar_core",
        label: "Parar",
        peligro: true,
        motivo: (c) => motivoPieza(c, "core", "el core") ?? (!c.core ? "Ya está parado" : null),
        consecuencias: (c, ues) =>
          `Se detendrá el core${c.gnb ? " y, antes, el gNB" : ""}${c.ue ? " y el UE" : ""}, que no pueden funcionar sin él.${desconexion(ues)} ` +
          "Para volver a arrancar hay que iniciar el core, el gNB y el UE por ese orden (o usar «Iniciar todo»).",
      },
      {
        id: "reiniciar_core",
        label: "Reiniciar",
        peligro: true,
        motivo: (c) => motivoPieza(c, "core", "el core") ?? (!c.core ? "El core está parado: inícialo" : null),
        consecuencias: (c, ues) =>
          `El core se parará y volverá a arrancar.${c.gnb || c.ue ? " Antes se pararán el gNB y el UE, y después se volverán a lanzar los que estaban en marcha." : ""}${desconexion(ues)} Puede tardar un par de minutos.`,
      },
    ],
  },
  {
    id: "gnb",
    titulo: "gNB",
    detalle: "OCUDU con radio virtual ZeroMQ",
    estado: (c) => c.gnb,
    extra: (c) => (c.gnb === true ? { texto: "AMF", valor: c.n2, si: "Conectado", no: "Sin conexión" } : null),
    acciones: [
      {
        id: "iniciar_gnb",
        label: "Iniciar",
        motivo: (c) => motivoPieza(c, "gnb", "el gNB") ?? (c.gnb ? "Ya está en marcha" : c.core !== true ? "Necesita el core en marcha" : null),
      },
      {
        id: "parar_gnb",
        label: "Parar",
        peligro: true,
        motivo: (c) => motivoPieza(c, "gnb", "el gNB") ?? (!c.gnb ? "Ya está parado" : null),
        consecuencias: (c, ues) => `Se parará el gNB${c.ue ? " y también el UE" : ""}.${desconexion(ues)}`,
      },
      {
        id: "reiniciar_gnb",
        label: "Reiniciar",
        peligro: true,
        motivo: (c) => motivoPieza(c, "gnb", "el gNB") ?? (!c.gnb ? "El gNB está parado: inícialo" : null),
        consecuencias: (c, ues) =>
          `El gNB se parará y volverá a arrancar (puede tardar hasta 90 s).${c.ue ? " El UE se volverá a lanzar." : ""}${desconexion(ues)}`,
      },
    ],
  },
  {
    id: "ue",
    titulo: "UE",
    detalle: "srsUE",
    estado: (c) => c.ue,
    acciones: [
      {
        id: "iniciar_ue",
        label: "Iniciar",
        motivo: (c) => motivoPieza(c, "ue", "el UE") ?? (c.ue ? "Ya está en marcha" : c.core !== true ? "Necesita el core en marcha" : null),
        // Con ZMQ el UE solo se registra contra un gNB recién arrancado: el script lo reinicia si ya tuvo un UE
        consecuencias: (c, ues) =>
          c.gnb
            ? `Con la radio ZeroMQ el UE solo se engancha a un gNB recién arrancado: si el gNB ya había tenido un UE conectado, se reiniciará antes.${desconexion(ues)}`
            : null,
      },
      {
        id: "parar_ue",
        label: "Parar",
        peligro: true,
        motivo: (c) => motivoPieza(c, "ue", "el UE") ?? (!c.ue ? "Ya está parado" : null),
        consecuencias: () => "Se parará el UE (srsue) y dejará de estar conectado a la red.",
      },
      {
        id: "reiniciar_ue",
        label: "Reiniciar",
        peligro: true,
        motivo: (c) => (c.core !== true ? "Necesita el core en marcha" : null),
        consecuencias: (c, ues) =>
          `Se reiniciará el UE. Con la radio ZeroMQ eso reinicia también el gNB si hace falta.${desconexion(ues)}`,
      },
    ],
  },
];

/** Qué piezas deja paradas cada acción de parar (parar el core para también el gNB y el UE, etc.). */
const DEJA_PARADO = {
  parar_core: ["core", "gnb", "ue"],
  parar_gnb: ["gnb", "ue"],
  parar_ue: ["ue"],
  parar_todo: ["core", "gnb", "ue"],
};

/** ¿La última acción de la app dejó parada esta pieza? Sirve para decir «parado desde la app», no «caído». */
export function paradaPorElOperador(control, pieza) {
  if (pieza.id === "todo") return false;
  return control.progreso === "ok" && control[pieza.id] === false && (DEJA_PARADO[control.accion] ?? []).includes(pieza.id);
}

const NOMBRE_ARTICULO = { core: "el core", gnb: "el gNB", ue: "el UE", todo: "toda la arquitectura" };

/**
 * Crea el panel. `getUes()` devuelve cuántos UEs hay conectados (para explicar las consecuencias).
 * Devuelve { el, start(), stop() }.
 */
export function createControl({ toast, getUes = () => 0 }) {
  let control = null;
  let temporizador = null;
  let parado = false;
  let esperaba = false; // hay una acción que se está siguiendo, para avisar cuando termine
  let disponible = true;
  let error = null;
  const botones = new Map(); // id de acción → { boton, accion, pieza }
  const filas = new Map(); // id de pieza → { insignia, nota, motivos }

  // --- Diálogo de confirmación ---------------------------------------------------------------
  const dTitulo = h("h2", { id: "ctl-dialogo-titulo" });
  const dTexto = h("p", { id: "ctl-dialogo-texto" });
  const dClave = h("p", { class: "ctl__clave" }, icon("terminal", { size: 16 }), h("span", {}, "Se abrirá una terminal en el equipo del laboratorio y te pedirá tu contraseña de sudo."));
  const dConfirmar = h("button", { type: "button", class: "btn btn--peligro" });
  const dCancelar = h("button", { type: "button", class: "btn", autofocus: true }, "Cancelar");
  const dialogo = h(
    "dialog",
    { class: "ctl__dialogo", "aria-labelledby": "ctl-dialogo-titulo", "aria-describedby": "ctl-dialogo-texto" },
    dTitulo,
    dTexto,
    dClave,
    h("div", { class: "ctl__dialogo-botones" }, dCancelar, dConfirmar),
  );
  let alConfirmar = null;
  dCancelar.addEventListener("click", () => dialogo.close());
  dConfirmar.addEventListener("click", () => {
    const accion = alConfirmar;
    dialogo.close();
    accion?.();
  });
  dialogo.addEventListener("close", () => {
    alConfirmar = null;
  });

  function pedirConfirmacion(pieza, accion) {
    dTitulo.textContent = `¿${accion.label}${pieza.id === "todo" ? "" : ` ${NOMBRE_ARTICULO[pieza.id]}`}?`;
    dTexto.textContent = accion.consecuencias?.(control, getUes()) ?? "";
    dConfirmar.textContent = accion.label;
    dConfirmar.classList.toggle("btn--peligro", !!accion.peligro);
    alConfirmar = () => ejecutar(pieza, accion);
    dialogo.showModal();
    dCancelar.focus();
  }

  // --- Acciones ------------------------------------------------------------------------------
  async function ejecutar(pieza, accion) {
    try {
      const r = await postAccion(`${API}/acciones/${encodeURIComponent(accion.id)}`);
      toast(r.mensaje);
      esperaba = true; // la ejecuta el script de la terminal: se sigue hasta que termine
      progreso.textContent = "Esperando la contraseña de sudo en la terminal del equipo…";
      progreso.hidden = false;
    } catch (e) {
      toast(`No se pudo ${enMinuscula(accion.label)}${pieza.id === "todo" ? "" : ` ${pieza.titulo}`}: ${e instanceof ApiError && e.detail ? e.detail : e.message}`);
    }
    leer(); // enseña ya el estado «ocupado» y acelera el sondeo
  }

  function pulsar(pieza, accion) {
    if (!control || !control.habilitado) {
      toast(control?.motivo ?? "El control del laboratorio no está disponible");
      return;
    }
    if (control.ocupado) {
      toast("Hay otra acción en curso: espera a que termine");
      return;
    }
    const motivo = accion.motivo(control);
    if (motivo) {
      toast(`${accion.label}${pieza.id === "todo" ? "" : ` ${pieza.titulo}`}: ${enMinuscula(motivo)}`);
      return;
    }
    if (accion.peligro || accion.consecuencias?.(control, getUes())) pedirConfirmacion(pieza, accion);
    else ejecutar(pieza, accion);
  }

  // --- Estructura del panel ------------------------------------------------------------------
  const aviso = h("div", { class: "ctl__aviso" });
  const progreso = h("p", { class: "ctl__progreso mono", role: "status", "aria-live": "polite" });
  progreso.hidden = true;

  const listaFilas = PIEZAS.map((pieza) => {
    const insignia = h("span", { class: "ctl__estado" });
    const nota = h("span", { class: "ctl__nota" });
    const motivos = h("p", { class: "ctl__motivos" });
    filas.set(pieza.id, { insignia, nota, motivos });
    const grupo = h(
      "div",
      { class: "ctl__botones", role: "group", "aria-label": `Acciones: ${pieza.titulo}` },
      pieza.acciones.map((accion) => {
        const boton = h(
          "button",
          { type: "button", class: "btn", "aria-disabled": "true", onClick: () => pulsar(pieza, accion) },
          accion.label,
        );
        botones.set(accion.id, { boton, accion, pieza });
        return boton;
      }),
    );
    return h(
      "div",
      { class: `ctl__fila${pieza.id === "todo" ? " ctl__fila--todo" : ""}` },
      h(
        "div",
        { class: "ctl__nombre" },
        h("h3", { class: "ctl__titulo" }, pieza.titulo),
        h("span", { class: "ctl__detalle muted" }, pieza.detalle),
        insignia,
        nota,
      ),
      grupo,
      motivos,
    );
  });

  const el = h(
    "section",
    { class: "panel ctl", "aria-labelledby": "ctl-titulo" },
    panelHead({
      id: "ctl-titulo",
      title: "Control del laboratorio",
      subtitle: "Arrancar, parar y reiniciar · pide tu contraseña de sudo en una terminal del equipo",
      iconName: "terminal",
    }),
    aviso,
    h("div", { class: "ctl__filas" }, listaFilas),
    progreso,
    dialogo,
  );
  el.hidden = true; // hasta saber si este despliegue tiene control

  // --- Pintar ----------------------------------------------------------------------------------
  function avisoNota(texto, nombreIcono = "info") {
    return h("p", { class: "ctl__nota-aviso" }, icon(nombreIcono, { size: 16 }), h("span", {}, texto));
  }

  function insigniaDe(pieza) {
    const valor = pieza.estado(control);
    if (valor === true) return badge("ok", { label: "En marcha", compact: true });
    if (valor === false) return badge("critical", { label: "Parado", compact: true });
    if (valor === "parcial") return badge("warning", { label: "Parcial", compact: true });
    return badge("nodata", { label: "Sin datos", compact: true });
  }

  function textoProgreso() {
    if (!control?.progreso) return "";
    const quien = control.usuario ? ` (${control.usuario})` : "";
    if (control.progreso === "esperando_clave") return "Esperando la contraseña de sudo en la terminal del equipo…";
    if (control.progreso === "en_curso") return `En curso${quien} · ${control.mensaje ?? "…"}`;
    return `Última acción${quien} · ${control.accion?.replaceAll("_", " ") ?? ""} · ${control.mensaje ?? ""}`;
  }

  function pintar() {
    el.hidden = !disponible;
    clear(aviso);
    if (error) aviso.append(avisoNota(`No se pudo leer el estado del control: ${error}`, "slash-circle"));
    else if (control && !control.habilitado) {
      aviso.append(avisoNota(control.motivo ?? "El control del laboratorio no está disponible.", "slash-circle"));
    }

    const activo = !!control && control.habilitado && !control.ocupado;
    for (const pieza of PIEZAS) {
      const fila = filas.get(pieza.id);
      clear(fila.insignia);
      clear(fila.nota);
      clear(fila.motivos);
      if (!control) continue;
      fila.insignia.append(insigniaDe(pieza));
      const extra = pieza.extra?.(control);
      if (extra && extra.valor !== undefined && extra.valor !== null) fila.nota.append(`${extra.texto}: ${extra.valor ? extra.si : extra.no}`);
      if (paradaPorElOperador(control, pieza)) fila.nota.append("Parado desde la app");

      const razones = [];
      for (const accion of pieza.acciones) {
        const motivo = accion.motivo(control);
        const { boton } = botones.get(accion.id);
        boton.setAttribute("aria-disabled", String(!activo || !!motivo));
        boton.classList.toggle("btn--peligro-suave", !!accion.peligro && activo && !motivo);
        boton.title = !control.habilitado ? (control.motivo ?? "") : (motivo ?? "");
        if (control.habilitado && motivo && !control.ocupado) razones.push(`${accion.label}: ${enMinuscula(motivo)}`);
      }
      if (razones.length) fila.motivos.append(razones.join(" · "));
    }

    progreso.textContent = textoProgreso();
    progreso.hidden = !progreso.textContent;
  }

  // --- Leer el estado --------------------------------------------------------------------------
  async function leer() {
    if (parado) return;
    try {
      const nuevo = await getJSON(`${API}/estado`);
      error = null;
      disponible = true;
      const terminada = esperaba && !nuevo.ocupado;
      control = nuevo;
      if (nuevo.ocupado) esperaba = true;
      if (terminada) {
        esperaba = false;
        toast(nuevo.progreso === "error" ? `Falló: ${nuevo.mensaje ?? "sin detalle"}` : nuevo.mensaje || "Acción terminada");
      }
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) disponible = false; // este despliegue no tiene la API de control
      else error = e.message;
    }
    pintar();
    programar();
  }

  function programar() {
    clearTimeout(temporizador);
    if (parado || !disponible) return;
    temporizador = setTimeout(leer, control?.ocupado ? SONDEO_OCUPADO_MS : SONDEO_REPOSO_MS);
  }

  return {
    el,
    start() {
      parado = false;
      leer();
    },
    stop() {
      parado = true;
      clearTimeout(temporizador);
      if (dialogo.open) dialogo.close();
    },
  };
}
