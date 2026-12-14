// Control del laboratorio desde Salud: arrancar, parar y reiniciar el core, el gNB, los UEs o todo junto.
//
// Cómo encaja:
//   - La API (/api/laboratorio) NO tiene privilegios. Al pulsar un botón abre, en el equipo del laboratorio,
//     una terminal que ejecuta scripts/lab.sh y pide la contraseña de sudo. Sin la contraseña no se hace nada,
//     y la contraseña nunca pasa por la página ni por la API: quien solo tiene la página no puede actuar.
//   - Aquí solo se enseña el estado, se piden las acciones (tras una confirmación que explica las consecuencias)
//     y se sigue el progreso: «esperando la contraseña», cada paso y el resultado.
//   - Si la API no existe (404), el panel se oculta.
//   - Varios UEs (varios srsue, uno por configuración): hay una fila por UE y un grupo «Todos los UEs». Las
//     acciones de un UE llevan `?ue=<id>`, así que parar uno no toca a los demás. Las filas de los UEs se
//     rehacen solo cuando cambia la lista de UEs.
//
// El panel se construye una vez y se actualiza en su sitio: no se redibuja cada segundo, así no se pierde
// el foco del teclado.

import { h, clear } from "../../core/dom.js";
import { icon } from "../../core/icons.js";
import { ApiError, getJSON, postAccion } from "../../core/api.js";
import { badge } from "../../core/status.js";
import { panelHead } from "../../shared/panel.js";
import { vistaSecuencia } from "./secuencia.js";

const API = "/api/laboratorio";
const SONDEO_REPOSO_MS = 5000; // leer el estado ejecuta órdenes (pgrep, docker, ss): no cada segundo
const SONDEO_OCUPADO_MS = 1000; // mientras hay una acción en curso se sigue su progreso

const sin = (control, clave) => control[clave] === null || control[clave] === undefined;
/** «Ya está parado» → «ya está parado»; solo la primera letra, para no estropear siglas como gNB. */
const enMinuscula = (texto) => (texto ? texto[0].toLowerCase() + texto.slice(1) : texto);
const plural = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`;
const desconexion = (ues) => (ues > 0 ? ` Se desconectarán los ${plural(ues, "UE conectado", "UEs conectados")}.` : "");

const motivoPieza = (c, clave, nombre) => (sin(c, clave) ? `No se pudo comprobar ${nombre}` : null);
const lista = (c) => c.ues ?? [];
/** ¿Están todos los UEs en marcha? (sin ninguno configurado, se mira el estado general `ue`) */
const todosUes = (c) => (lista(c).length ? lista(c).every((u) => u.en_marcha === true) : c.ue === true);
const ningunUe = (c) => (lista(c).length ? lista(c).every((u) => u.en_marcha === false) : c.ue === false);
const losUes = (c) => (lista(c).length > 1 ? "los UEs" : "el UE");
/** Estado de un conjunto: true (todo en marcha), false (todo parado), "parcial" o null (sin datos) */
const conjunto = (valores) =>
  valores.every((v) => v === true) ? true : valores.every((v) => v === false) ? false : valores.some((v) => v === null || v === undefined) ? null : "parcial";

/**
 * Las piezas y lo que se puede hacer con cada una. `motivo(control)` devuelve por qué NO se puede la acción
 * ahora (o null si se puede); `consecuencias` es el texto del diálogo de confirmación.
 */
export const PIEZAS = [
  {
    id: "todo",
    titulo: "Toda la arquitectura",
    detalle: "core, gNB y UE en el orden correcto",
    estado: (c) => conjunto([c.core, c.gnb, todosUes(c) ? true : ningunUe(c) ? false : "parcial"]),
    acciones: [
      {
        id: "iniciar_todo",
        label: "Iniciar todo",
        motivo: (c) => (c.core && c.gnb && todosUes(c) ? "Ya está todo en marcha" : null),
        consecuencias: () => "Se iniciarán, en este orden, lo que no esté ya en marcha: el core, el gNB y el UE. Puede tardar un par de minutos.",
      },
      {
        id: "parar_todo",
        label: "Parar todo",
        peligro: true,
        motivo: (c) => (c.core === false && c.gnb === false && ningunUe(c) ? "Ya está todo parado" : null),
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
          `Se detendrá el core${c.gnb ? " y, antes, el gNB" : ""}${c.ue ? ` y ${losUes(c)}` : ""}, que no pueden funcionar sin él.${desconexion(ues)} ` +
          "Para volver a arrancar hay que iniciar el core, el gNB y el UE por ese orden (o usar «Iniciar todo»).",
      },
      {
        id: "reiniciar_core",
        label: "Reiniciar",
        peligro: true,
        motivo: (c) => motivoPieza(c, "core", "el core") ?? (!c.core ? "El core está parado: inícialo" : null),
        consecuencias: (c, ues) =>
          `El core se parará y volverá a arrancar.${c.gnb || c.ue ? ` Antes se pararán el gNB y ${losUes(c)}, y después se volverán a lanzar los que estaban en marcha.` : ""}${desconexion(ues)} Puede tardar un par de minutos.`,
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
        consecuencias: (c, ues) => `Se parará el gNB${c.ue ? ` y también ${losUes(c)}` : ""}.${desconexion(ues)}`,
      },
      {
        id: "reiniciar_gnb",
        label: "Reiniciar",
        peligro: true,
        motivo: (c) => motivoPieza(c, "gnb", "el gNB") ?? (!c.gnb ? "El gNB está parado: inícialo" : null),
        consecuencias: (c, ues) =>
          `El gNB se parará y volverá a arrancar (puede tardar hasta 90 s).${c.ue ? ` ${lista(c).length > 1 ? "Los UEs que estaban en marcha se volverán a lanzar." : "El UE se volverá a lanzar."}` : ""}${desconexion(ues)}`,
      },
    ],
  },
];

const sinUe = (c, id) => lista(c).find((u) => u.id === id)?.en_marcha;

/**
 * La pieza de un UE. Con un solo UE se llama «UE» y no hace falta indicar cuál; con varios, cada uno es «UE <id>»
 * y sus acciones llevan `?ue=<id>`, así que parar uno no toca a los demás.
 */
export function piezaUe(ue, varios) {
  const nombre = varios ? `UE ${ue.id}` : "UE";
  const param = varios ? ue.id : null;
  return {
    id: `ue:${ue.id}`,
    tipo: "ue",
    ue: ue.id,
    titulo: nombre,
    detalle: ue.imsi ? `srsUE · IMSI ${ue.imsi}` : "srsUE",
    estado: (c) => sinUe(c, ue.id) ?? null,
    acciones: [
      {
        id: "iniciar_ue",
        label: "Iniciar",
        ue: param,
        motivo: (c) => (sinUe(c, ue.id) == null ? `No se pudo comprobar ${nombre}` : sinUe(c, ue.id) ? "Ya está en marcha" : c.core !== true ? "Necesita el core en marcha" : null),
        // Con ZMQ el UE solo se registra contra un gNB recién arrancado: el script lo reinicia si ya tuvo un UE
        consecuencias: (c, ues) => {
          if (!c.gnb) return null;
          const otros = lista(c).filter((u) => u.id !== ue.id && u.en_marcha).length;
          return otros
            ? "Hay otros UEs en marcha: el gNB NO se reiniciará (los desconectaría). Con la radio ZeroMQ, que este UE llegue a registrarse depende de cómo estén conectados los UEs al gNB."
            : `Con la radio ZeroMQ el UE solo se engancha a un gNB recién arrancado: si el gNB ya había tenido un UE conectado, se reiniciará antes.${desconexion(ues)}`;
        },
      },
      {
        id: "parar_ue",
        label: "Parar",
        peligro: true,
        ue: param,
        motivo: (c) => (sinUe(c, ue.id) == null ? `No se pudo comprobar ${nombre}` : !sinUe(c, ue.id) ? "Ya está parado" : null),
        consecuencias: () => `Se parará ${varios ? `solo el ${nombre}` : "el UE"} (srsue) y dejará de estar conectado a la red.${varios ? " Los demás UEs no se tocan." : ""}`,
      },
      {
        id: "reiniciar_ue",
        label: "Reiniciar",
        peligro: true,
        ue: param,
        motivo: (c) => (c.core !== true ? "Necesita el core en marcha" : null),
        consecuencias: (c, ues) => {
          const otros = lista(c).filter((u) => u.id !== ue.id && u.en_marcha).length;
          return otros
            ? `Se reiniciará solo el ${nombre}. El gNB no se reinicia porque hay otros UEs en marcha.`
            : `Se reiniciará el UE. Con la radio ZeroMQ eso reinicia también el gNB si hace falta.${desconexion(ues)}`;
        },
      },
    ],
  };
}

/** El grupo «Todos los UEs»: solo cuando hay más de uno. */
export const PIEZA_TODOS_LOS_UES = {
  id: "ues",
  tipo: "ues",
  titulo: "Todos los UEs",
  detalle: "las configuraciones de srsue, una detrás de otra",
  estado: (c) => conjunto(lista(c).map((u) => u.en_marcha)),
  acciones: [
    {
      id: "iniciar_ues",
      label: "Iniciar todos",
      motivo: (c) => (todosUes(c) ? "Ya están todos en marcha" : c.core !== true ? "Necesita el core en marcha" : null),
      consecuencias: (c) =>
        c.gnb
          ? "Se lanzarán, uno detrás de otro, los UEs que no estén en marcha. Si ninguno lo estaba, se reiniciará antes el gNB si ya había tenido un UE."
          : "Se iniciará el gNB y se lanzarán, uno detrás de otro, todos los UEs.",
    },
    {
      id: "parar_ues",
      label: "Parar todos",
      peligro: true,
      motivo: (c) => (ningunUe(c) ? "No hay ningún UE en marcha" : null),
      consecuencias: (c, ues) => `Se pararán todos los UEs. El core y el gNB siguen en marcha.${desconexion(ues)}`,
    },
  ],
};

/** Qué acciones dejan parada cada pieza (parar el core para también el gNB y los UEs, etc.). */
const DEJAN_PARADO = {
  core: ["parar_core", "parar_todo"],
  gnb: ["parar_gnb", "parar_core", "parar_todo"],
  ue: ["parar_gnb", "parar_core", "parar_todo", "parar_ues"],
};

/** ¿La última acción de la app dejó parada esta pieza? Sirve para decir «parado desde la app», no «caído». */
export function paradaPorElOperador(control, pieza) {
  if (control.progreso !== "ok" || pieza.estado(control) !== false) return false;
  if (pieza.id === "core" || pieza.id === "gnb") return DEJAN_PARADO[pieza.id].includes(control.accion);
  if (pieza.tipo !== "ue") return false;
  return DEJAN_PARADO.ue.includes(control.accion) || (control.accion === "parar_ue" && (!control.accion_ue || control.accion_ue === pieza.ue));
}

const NOMBRE_ARTICULO = { core: "el core", gnb: "el gNB", todo: "toda la arquitectura", ues: "todos los UEs" };
const articulo = (pieza) => NOMBRE_ARTICULO[pieza.id] ?? (pieza.tipo === "ue" ? `el ${pieza.titulo}` : pieza.titulo);

/**
 * Crea el panel. `getUes()` devuelve cuántos UEs hay conectados al gNB (para explicar las consecuencias).
 * Devuelve { el, start(), stop() }.
 */
export function createControl({ toast, getUes = () => 0, alCambiarDisponible = () => {} }) {
  let control = null;
  let temporizador = null;
  let parado = false;
  let esperaba = false; // hay una acción que se está siguiendo, para avisar cuando termine
  let disponible = true;
  let error = null;
  let firmaUes = null; // los UEs para los que están hechas las filas
  const botones = new Map(); // «pieza/acción» → { boton, accion, pieza }
  const filas = new Map(); // id de pieza → { insignia, nota, motivos }

  // --- Diálogo de confirmación ---------------------------------------------------------------
  const dTitulo = h("h2", { id: "ctl-dialogo-titulo" }, "Confirmar acción");
  const dTexto = h("p", { id: "ctl-dialogo-texto" });
  const dClave = h("p", { class: "ctl__clave" }, icon("terminal", { size: 16 }), h("span", {}, "Se abrirá una terminal en el equipo del laboratorio y te pedirá tu contraseña de sudo."));
  const dConfirmar = h("button", { type: "button", class: "btn btn--peligro" }, "Confirmar");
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
    dTitulo.textContent = `¿${accion.label}${pieza.id === "todo" || pieza.id === "ues" ? "" : ` ${articulo(pieza)}`}?`;
    dTexto.textContent = accion.consecuencias?.(control, getUes()) ?? "";
    dConfirmar.textContent = accion.label;
    dConfirmar.classList.toggle("btn--peligro", !!accion.peligro);
    alConfirmar = () => ejecutar(pieza, accion);
    dialogo.showModal();
    dCancelar.focus();
  }

  // --- Acciones ------------------------------------------------------------------------------
  const nombreAccion = (pieza, accion) => `${enMinuscula(accion.label)}${pieza.id === "todo" || pieza.id === "ues" ? "" : ` ${pieza.titulo}`}`;

  async function ejecutar(pieza, accion) {
    try {
      const consulta = accion.ue ? `?ue=${encodeURIComponent(accion.ue)}` : "";
      const r = await postAccion(`${API}/acciones/${encodeURIComponent(accion.id)}${consulta}`);
      toast(r.mensaje);
      esperaba = true; // la ejecuta el script de la terminal: se sigue hasta que termine
      progreso.textContent = "Esperando la contraseña de sudo en la terminal del equipo…";
    } catch (e) {
      toast(`No se pudo ${nombreAccion(pieza, accion)}: ${e instanceof ApiError && e.detail ? e.detail : e.message}`);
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
      toast(`${accion.label}${pieza.id === "todo" || pieza.id === "ues" ? "" : ` ${pieza.titulo}`}: ${enMinuscula(motivo)}`);
      return;
    }
    if (accion.peligro || accion.consecuencias?.(control, getUes())) pedirConfirmacion(pieza, accion);
    else ejecutar(pieza, accion);
  }

  // --- Estructura del panel ------------------------------------------------------------------
  const aviso = h("div", { class: "ctl__aviso" });
  const progreso = h("p", { class: "ctl__progreso mono", role: "status", "aria-live": "polite" });
  // La región viva está siempre en el DOM (vacía no ocupa sitio: .ctl__progreso:empty); una región que
  // aparece a la vez que su texto no siempre se anuncia (WCAG 4.1.3)
  const secuencia = vistaSecuencia(); // T24: la acción en curso o la última, paso a paso

  /** La fila de una pieza: nombre, estado, botones y los motivos de los deshabilitados. */
  function crearFila(pieza) {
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
        botones.set(`${pieza.id}/${accion.id}`, { boton, accion, pieza });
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
  }

  const filasFijas = h("div", { class: "ctl__fijas" }, PIEZAS.map(crearFila));
  const filasUes = h("div", { class: "ctl__ues" });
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
    h("div", { class: "ctl__filas" }, filasFijas, filasUes),
    progreso,
    secuencia.el,
    dialogo,
  );
  el.hidden = true; // hasta saber si este despliegue tiene control

  /** Rehace las filas de los UEs, pero solo cuando cambia la lista (así no se pierde el foco). */
  function sincronizarUes() {
    const ues = lista(control);
    const firma = ues.map((u) => u.id).join(",");
    if (firma === firmaUes) return;
    for (const clave of [...botones.keys()]) if (clave.startsWith("ue:") || clave.startsWith("ues/")) botones.delete(clave);
    for (const clave of [...filas.keys()]) if (clave.startsWith("ue:") || clave === "ues") filas.delete(clave);
    firmaUes = firma;
    const varios = ues.length > 1;
    const piezas = [...(varios ? [PIEZA_TODOS_LOS_UES] : []), ...ues.map((u) => piezaUe(u, varios))];
    filasUes.replaceChildren(...piezas.map(crearFila));
    filasUes.classList.toggle("ctl__ues--varios", varios);
  }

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
    return `Última acción${quien} · ${control.accion?.replaceAll("_", " ") ?? ""}${control.accion_ue ? ` ${control.accion_ue}` : ""} · ${control.mensaje ?? ""}`;
  }

  /** El aviso de arriba: error al leer el estado o motivo por el que el control no está disponible. */
  function pintarAviso() {
    clear(aviso);
    if (error) aviso.append(avisoNota(`No se pudo leer el estado del control: ${error}`, "slash-circle"));
    else if (control && !control.habilitado) {
      aviso.append(avisoNota(control.motivo ?? "El control del laboratorio no está disponible.", "slash-circle"));
    }
  }

  /** Las filas que hay que pintar: las fijas, «todos los UEs» si hay varios y una por UE. */
  function piezasVisibles() {
    if (!control) return PIEZAS;
    const ues = lista(control);
    const varios = ues.length > 1;
    return [...PIEZAS, ...(varios ? [PIEZA_TODOS_LOS_UES] : []), ...ues.map((u) => piezaUe(u, varios))];
  }

  function textoNota(pieza) {
    const extra = pieza.extra?.(control);
    return extra && extra.valor !== undefined && extra.valor !== null ? `${extra.texto}: ${extra.valor ? extra.si : extra.no}` : "";
  }

  /** Activa o desactiva un botón y devuelve por qué no se puede usar (para la línea de motivos), si procede. */
  function pintarBoton(pieza, accion, activo) {
    const motivo = accion.motivo(control);
    const { boton } = botones.get(`${pieza.id}/${accion.id}`);
    boton.setAttribute("aria-disabled", String(!activo || !!motivo));
    boton.classList.toggle("btn--peligro-suave", !!accion.peligro && activo && !motivo);
    boton.title = !control.habilitado ? (control.motivo ?? "") : (motivo ?? "");
    const explicar = control.habilitado && motivo && !control.ocupado;
    return explicar ? `${accion.label}: ${enMinuscula(motivo)}` : null;
  }

  function pintarFila(pieza, activo) {
    const fila = filas.get(pieza.id);
    if (!fila) return;
    clear(fila.insignia);
    clear(fila.nota);
    clear(fila.motivos);
    if (!control) return;
    fila.insignia.append(insigniaDe(pieza));
    const nota = textoNota(pieza);
    if (nota) fila.nota.append(nota);
    if (paradaPorElOperador(control, pieza)) fila.nota.append("Parado desde la app");
    const razones = pieza.acciones.map((accion) => pintarBoton(pieza, accion, activo)).filter(Boolean);
    if (razones.length) fila.motivos.append(razones.join(" · "));
  }

  function pintar() {
    if (el.hidden === disponible) alCambiarDisponible(disponible);
    el.hidden = !disponible;
    pintarAviso();
    if (control) sincronizarUes();
    const activo = !!control && control.habilitado && !control.ocupado;
    for (const pieza of piezasVisibles()) pintarFila(pieza, activo);
    progreso.textContent = textoProgreso();
    secuencia.pintar(control?.secuencia ?? null);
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
