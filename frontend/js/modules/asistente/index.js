// Pantalla del Asistente: chat con un modelo local (Ollama) que consulta Salud y Seguridad UE
// y propone acciones que el operador aprueba o rechaza.
//
//   1. mount() comprueba GET /api/asistente/estado (dependencias, Ollama, modelo). Si no está
//      disponible, lo explica y vuelve a comprobarlo cada 15 s; el chat queda desactivado.
//   2. Cada mensaje abre un POST /chat en streaming: el texto llega a trozos, las consultas a
//      herramientas se ven como líneas y una acción llega como tarjeta (propuesta.js).
//   3. Aprobar o rechazar es otro POST en streaming: primero llega el resultado y después la
//      explicación del modelo.
//   4. El hilo de la conversación se recuerda en sessionStorage para recuperarlo al volver a la
//      pestaña (el backend lo guarda en memoria: se pierde si se reinicia).
//
// El texto del modelo se pinta siempre como texto (h(), textContent), nunca como HTML: puede
// repetir cadenas de los logs del UE.

import { clear, h } from "../../core/dom.js";
import { utc } from "../../core/format.js";
import { icon } from "../../core/icons.js";
import { pageHead, panelHead } from "../../shared/panel.js";
import { stateMessage } from "../../shared/state-message.js";
import { subpestanas } from "../../shared/subpestanas.js";
import { asistenteApi } from "./api.js";
import { marcarDesactualizada, mismoEstado, tarjetaEstado } from "./estado.js";
import { saludApi } from "../../core/api.js";
import { markdown } from "./markdown.js";
import { insigniaEstado, insigniaVerificacion, tarjetaPropuesta } from "./propuesta.js";

const CLAVE_HILO = "nemotel.asistente.hilo";
const REINTENTO_MS = 15000; // sin ningún nivel disponible
const REFRESCO_MS = 60000; // con alguno: para ver si vuelve un nivel superior

// Niveles del continuo Edge-Cloud (backend: continuum.py), del más potente al básico
const NIVELES = { cloud: "Cloud", fog: "Fog", edge: "Edge" };

// Precarga del modelo de Edge local (backend: continuum.mantener_precargado)
const PRECARGA = {
  lista: "modelo precargado en memoria",
  cargando: "cargando el modelo…",
  error: "no se pudo precargar el modelo",
  pendiente: "precarga pendiente",
};

// Las «avanzadas» solo aparecen cuando responde un nivel de perfil avanzado (Cloud, Fog…)
const SUGERENCIAS = [
  { texto: "¿Cómo está el sistema?" },
  { texto: "¿Hay algún UE sospechoso?" },
  { texto: "¿Qué está en marcha en el laboratorio?" },
  { texto: "¿Hay errores en los logs?" },
  { texto: "Simula un ataque UDP de subida a 30 Mb/s durante 30 s" },
  { texto: "Genera el informe del turno (últimas 8 horas)", avanzada: true },
];

const ETIQUETAS = {
  salud: "Salud de la red",
  informe_turno: "Informe de turno",
  diagnosticar_logs: "Logs del laboratorio",
  panorama_seguridad: "Panorama de seguridad",
  detalle_ue: "Ficha de seguridad del UE",
  reglas_seguridad: "Reglas de seguridad",
  historial_seguridad: "Historial de seguridad",
  estado_laboratorio: "Estado del laboratorio",
  controlar_laboratorio: "Propuesta de control del laboratorio",
  simular_trafico: "Propuesta de simulación",
  parar_simulacion: "Propuesta de parar la simulación",
  actuar_sobre_ue: "Propuesta de acción sobre un UE",
  configuracion_laboratorio: "Configuración del laboratorio",
  cambiar_configuracion: "Propuesta de cambio de configuración",
  plan_de_acciones: "Propuesta de plan",
};

function leerHilo() {
  try {
    return sessionStorage.getItem(CLAVE_HILO);
  } catch {
    return null;
  }
}

function guardarHilo(id) {
  try {
    if (id) sessionStorage.setItem(CLAVE_HILO, id);
    else sessionStorage.removeItem(CLAVE_HILO);
  } catch {
    // sin almacenamiento: el hilo solo dura mientras la pestaña esté abierta
  }
}

export default {
  styles: ["css/asistente.css"],

  mount(container, { toast, sub: vistaInicial }) {
    let hiloId = leerHilo();
    let disponible = false;
    let ocupado = false;
    let pendienteId = null;
    let abortar = new AbortController();
    let reintento = null;
    const tarjetas = new Map();

    // --- Esqueleto ---------------------------------------------------------------------------

    const subtitulo = h("span", {}, "Comprobando disponibilidad…");
    // Indicador del continuo: un chip por nivel configurado (activo, disponible o no disponible)
    const continuo = h("div", { class: "as-continuo", role: "group", "aria-label": "Continuo Edge-Cloud" });
    let niveles = []; // último estado de los niveles (GET /estado)
    let nivelActivo = null;
    let perfilActivo = null; // basico | avanzado: qué funciones ofrece el nivel activo
    let extremos = { superior: null, inferior: null }; // primer y último nivel configurados
    const nueva = h(
      "button",
      { class: "btn", type: "button", onClick: () => nuevaConversacion() },
      icon("arrow-right", { size: 14 }),
      "Nueva conversación",
    );
    const aviso = h("div", { class: "as-aviso" });
    const log = h("div", { class: "as-log", role: "log", "aria-live": "polite", "aria-label": "Conversación" });
    const pensando = h("p", { class: "as-pensando", hidden: true }, icon("clock", { size: 14 }), "Pensando…");
    const entrada = h("textarea", {
      class: "as-entrada",
      rows: 2,
      maxlength: 4000,
      placeholder: "Pregunta por el estado de la red o pide una acción…",
      "aria-label": "Mensaje para el asistente",
    });
    const enviar = h(
      "button",
      { class: "btn as-btn--primario", type: "submit" },
      icon("arrow-right", { size: 14 }),
      "Enviar",
    );
    const notaDesactivado = h("p", { class: "muted as-desactivado", hidden: true },
      "Chat desactivado hasta que haya un modelo configurado en el servidor.");
    const formulario = h("form", { class: "as-form" }, entrada, enviar);
    const sugerencias = h(
      "div",
      { class: "as-sugerencias" },
      SUGERENCIAS.map(({ texto, avanzada }) =>
        h(
          "button",
          {
            class: `chip as-sugerencia${avanzada ? " as-sugerencia--avanzada" : ""}`,
            type: "button",
            hidden: avanzada,
            title: avanzada ? "Función avanzada: disponible con un nivel de perfil avanzado (Cloud, Fog…)" : null,
            onClick: () => {
              entrada.value = texto;
              entrada.focus();
            },
          },
          texto,
        ),
      ),
    );
    const listaAuditoria = h("div", { class: "as-aud" });

    // Dos subpestañas (#asistente/<vista>): la conversación a todo el ancho y, aparte, la auditoría
    const sub = subpestanas({
      modulo: "asistente",
      etiqueta: "Secciones del Asistente",
      vistas: [
        { id: "conversacion", titulo: "Conversación", icono: "terminal", contenido: [] },
        { id: "auditoria", titulo: "Auditoría", icono: "shield", contenido: [] },
      ],
      // al montar, la auditoría ya se carga abajo; aquí solo se refresca al volver a ella
      alMostrar: (vista, anterior) => { if (vista === "auditoria" && anterior) cargarAuditoria(); },
    });
    const [panelConversacion, panelAuditoria] = sub.paneles;

    container.append(
      h(
        "div",
        { class: "as" },
        pageHead({ id: "as-pagina", title: "Asistente", description: "Pregunta por la red en lenguaje natural. Puede proponer acciones, pero solo se ejecutan si tú las apruebas." }),
        sub.nav,
        panelConversacion,
        panelAuditoria,
      ),
    );
    panelConversacion.append(
        h(
          "section",
          { class: "panel as-chat", "aria-labelledby": "as-titulo" },
          panelHead({ id: "as-titulo", title: "Conversación", subtitle: subtitulo, iconName: "terminal", right: nueva }),
          continuo,
          aviso,
          log,
          pensando,
          sugerencias,
          notaDesactivado,
          formulario,
        ),
    );
    panelAuditoria.append(
        h(
          "section",
          { class: "panel", "aria-labelledby": "as-aud-titulo" },
          panelHead({
            id: "as-aud-titulo",
            title: "Registro de auditoría",
            subtitle: "Propuestas del asistente y su resultado",
            iconName: "shield",
          }),
          listaAuditoria,
        ),
    );
    sub.mostrar(vistaInicial);

    // --- Controles -----------------------------------------------------------------------------

    function refrescarControles() {
      const bloqueado = !disponible || ocupado || pendienteId !== null;
      entrada.disabled = enviar.disabled = bloqueado;
      for (const b of sugerencias.querySelectorAll("button")) b.disabled = bloqueado;
      nueva.disabled = ocupado;
      pensando.hidden = !ocupado;
      notaDesactivado.hidden = disponible;
      entrada.placeholder = !disponible
        ? "Asistente no disponible en este servidor…"
        : pendienteId !== null
          ? "Aprueba o rechaza la acción propuesta para seguir…"
          : "Pregunta por el estado de la red o pide una acción…";
    }

    function bajar() {
      log.scrollTop = log.scrollHeight;
    }

    // --- Mensajes --------------------------------------------------------------------------------

    // Mensaje del operador: texto tal cual. Mensaje del asistente: Markdown (markdown.js), que se
    // vuelve a dibujar a medida que llega el streaming, como mucho una vez por fotograma.
    function pintarContinuo() {
      clear(continuo);
      continuo.hidden = niveles.length < 2; // solo Edge: no hay nada que elegir
      for (const n of niveles) {
        const activo = n.nombre === nivelActivo;
        const clase = activo ? "activo" : n.disponible ? "disponible" : "caido";
        const papel = [
          n.nombre === extremos.superior ? "nivel superior" : null,
          n.nombre === extremos.inferior ? "nivel inferior" : null,
          n.perfil === "avanzado" ? "perfil avanzado" : "perfil básico",
        ].filter(Boolean);
        continuo.append(
          h(
            "span",
            {
              class: `as-nivel as-nivel--${clase}`,
              title:
                (n.disponible ? `${n.etiqueta}: ${n.modelo} en ${n.url}` : `${n.etiqueta}: ${n.motivo ?? "no disponible"}`) +
                (papel.length ? ` (${papel.join(", ")})` : "") +
                (PRECARGA[n.precarga] ? ` · ${PRECARGA[n.precarga]}` : ""),
            },
            icon(activo ? "check-circle" : n.disponible ? "network" : "slash-circle", { size: 12 }),
            n.etiqueta,
            // El estado no puede ir solo en la clase y el icono: el lector de pantalla lo lee aquí
            h("span", { class: "sr-only" },
              activo ? ": en uso" : n.disponible ? ": disponible" : `: no disponible (${n.motivo ?? "sin motivo"})`),
          ),
        );
      }
    }

    function usarNivel(nombre, modelo, perfil) {
      nivelActivo = nombre;
      if (perfil) perfilActivo = perfil;
      if (nombre) subtitulo.textContent = `${NIVELES[nombre] ?? nombre}${modelo ? ` · ${modelo}` : ""}`;
      // Las funciones avanzadas solo se ofrecen si el nivel activo puede hacerlas
      for (const b of sugerencias.querySelectorAll(".as-sugerencia--avanzada")) b.hidden = perfilActivo !== "avanzado";
      pintarContinuo();
    }

    const quien = (nivel) => (nivel ? `Asistente · ${NIVELES[nivel] ?? nivel}` : "Asistente");

    function burbuja(rol, texto = "", nivel = null) {
      const esAsistente = rol === "asistente";
      const etiqueta = h("span", { class: "as-msg__quien" }, esAsistente ? quien(nivel) : "Tú");
      const cuerpo = esAsistente
        ? h("div", { class: "as-msg__texto as-md", lang: "es" }, markdown(texto))
        : h("p", { class: "as-msg__texto" }, texto);
      log.append(
        h(
          "div",
          { class: `as-msg as-msg--${rol}` },
          etiqueta,
          cuerpo,
        ),
      );
      bajar();

      let crudo = texto;
      let pendiente = false;
      return {
        // Qué nivel del continuo ha dado la respuesta (llega con el evento «nivel»)
        etiquetar(nivelRespuesta) {
          etiqueta.textContent = quien(nivelRespuesta);
        },
        anadir(trozo) {
          crudo += trozo;
          // Mientras llega el texto, el lector espera a que termine en lugar de releerlo a trozos
          cuerpo.setAttribute("aria-busy", "true");
          if (pendiente) return;
          pendiente = true;
          requestAnimationFrame(() => {
            pendiente = false;
            cuerpo.replaceChildren(markdown(crudo));
            bajar();
          });
        },
      };
    }

    function lineaHerramienta(nombre, args) {
      const argumentos = Object.entries(args ?? {})
        .map(([k, v]) => `${k}=${v}`)
        .join(" ");
      log.append(
        h(
          "p",
          { class: "as-tool" },
          icon("terminal", { size: 12 }),
          h("span", {}, ETIQUETAS[nombre] ?? nombre),
          h("span", { class: "mono" }, `${nombre}${argumentos ? ` · ${argumentos}` : ""}`),
        ),
      );
      bajar();
    }

    function lineaError(texto) {
      log.append(h("p", { class: "as-msg as-msg--error", role: "alert" }, icon("alert-triangle", { size: 14 }), texto));
      bajar();
    }

    function anadirTarjeta(propuesta) {
      const tarjeta = tarjetaPropuesta(propuesta, {
        onAprobar: () => decidir("aprobar", propuesta),
        onRechazar: () => decidir("rechazar", propuesta),
        onRevertir: async (actual) => {
          try {
            const revertida = await asistenteApi.revertir(actual.id);
            tarjeta.actualizar({ ...actual, ...revertida });
            toast(`${actual.titulo}: revertido`);
            cargarAuditoria();
          } catch (error) {
            toast(`No se pudo revertir: ${error.message}`);
          }
        },
      });
      tarjetas.set(propuesta.id, tarjeta);
      if (propuesta.estado === "propuesta") pendienteId = propuesta.id;
      log.append(tarjeta.el);
      bajar();
    }

    // --- Streaming -------------------------------------------------------------------------------

    async function procesar(eventos) {
      let actual = null; // burbuja del asistente que se está escribiendo
      let nivelEnCurso = null; // nivel del continuo que está respondiendo (para rotular las burbujas)
      for await (const ev of eventos) {
        switch (ev.tipo) {
          case "hilo":
          case "fin":
            hiloId = ev.hilo_id;
            guardarHilo(hiloId);
            break;
          case "texto":
            actual ??= burbuja("asistente", "", nivelEnCurso);
            actual.anadir(ev.texto);
            break;
          case "herramienta":
            actual = null;
            lineaHerramienta(ev.nombre, ev.args);
            break;
          case "propuesta":
            actual = null;
            anadirTarjeta(ev.propuesta);
            break;
          case "plan":
            // Un plan en ejecución: el estado de cada paso según avanza
            tarjetas.get(ev.propuesta.id)?.actualizar(ev.propuesta);
            break;
          case "verificacion":
            // Comprobación del efecto de la acción aprobada: «comprobando…» y después el resultado
            tarjetas.get(ev.propuesta.id)?.actualizar(ev.propuesta);
            if (ev.propuesta.verificacion !== "verificando") {
              toast(`${ev.propuesta.titulo}: ${insigniaVerificacion(ev.propuesta.verificacion)?.textContent ?? ""}`);
              cargarAuditoria();
            }
            break;
          case "resultado":
            tarjetas.get(ev.propuesta.id)?.actualizar(ev.propuesta);
            if (pendienteId === ev.propuesta.id) pendienteId = null;
            toast(`${ev.propuesta.titulo}: ${insigniaEstado(ev.propuesta.estado).textContent}`);
            cargarAuditoria();
            break;
          case "nivel":
            // El nivel del continuo que ha respondido (puede cambiar en mitad de la conversación)
            nivelEnCurso = ev.nivel;
            actual?.etiquetar(ev.nivel);
            if (nivelActivo && ev.nivel !== nivelActivo) comprobarEstado(); // la cabecera: qué nivel ha caído o ha vuelto
            usarNivel(ev.nivel, ev.modelo, ev.perfil);
            break;
          case "estado":
            // Tarjeta con el estado de Salud, antes de la respuesta del modelo
            actual = null;
            log.append(tarjetaEstado(ev.estado));
            bajar();
            break;
          case "aviso":
            actual = null;
            log.append(h("p", { class: "as-tool" }, icon("info", { size: 12 }), ev.detalle));
            bajar();
            break;
          case "error":
            actual = null;
            lineaError(ev.detalle);
            break;
        }
      }
    }

    async function correr(peticion) {
      const teniaFoco = document.activeElement === entrada;
      ocupado = true;
      refrescarControles();
      try {
        await procesar(peticion({ signal: abortar.signal }));
      } catch (error) {
        if (error?.name !== "AbortError") lineaError(error.message || String(error));
      } finally {
        ocupado = false;
        for (const b of log.querySelectorAll('[aria-busy="true"]')) b.removeAttribute("aria-busy");
        refrescarControles();
        // Deshabilitar la entrada al enviar le quita el foco: se le devuelve al terminar
        if (teniaFoco && !entrada.disabled) entrada.focus();
      }
    }

    function decidir(accion, propuesta) {
      return correr((opciones) => asistenteApi[accion](hiloId, propuesta.id, opciones));
    }

    formulario.addEventListener("submit", (evento) => {
      evento.preventDefault();
      const texto = entrada.value.trim();
      if (!texto || entrada.disabled) return;
      entrada.value = "";
      burbuja("usuario", texto);
      correr((opciones) => asistenteApi.chat(texto, hiloId, opciones));
    });

    entrada.addEventListener("keydown", (evento) => {
      if (evento.key === "Enter" && !evento.shiftKey && !evento.isComposing) {
        evento.preventDefault();
        formulario.requestSubmit();
      }
    });

    function bienvenida() {
      log.append(
        h(
          "div",
          { class: "as-msg as-msg--asistente" },
          h("span", { class: "as-msg__quien" }, "Asistente"),
          h(
            "p",
            { class: "as-msg__texto" },
            "Puedo consultar la salud de la red, la seguridad de los UEs, los logs y la configuración del " +
              "laboratorio, y proponer acciones sobre él. Ninguna acción se ejecuta sin tu aprobación.",
          ),
        ),
      );
    }

    function nuevaConversacion() {
      abortar.abort();
      abortar = new AbortController();
      hiloId = null;
      pendienteId = null;
      guardarHilo(null);
      tarjetas.clear();
      clear(log);
      bienvenida();
      refrescarControles();
      entrada.focus();
    }

    // La tarjeta de estado sigue valiendo mientras el sistema no cambie; si ha cambiado, se avisa.
    async function comprobarVigencia({ el, resumen }) {
      try {
        const overview = await saludApi.overview();
        if (!mismoEstado(resumen, overview)) marcarDesactualizada(el, overview);
      } catch {
        // sin datos de Salud ahora mismo: la tarjeta se queda como estaba
      }
    }

    async function recuperarHilo() {
      if (!hiloId) {
        bienvenida();
        return;
      }
      try {
        const hilo = await asistenteApi.hilo(hiloId);
        if (hilo.mensajes.length === 0 && !hilo.pendiente) throw new Error("hilo vacío");
        let ultima = null; // la última tarjeta de estado, para comprobar si sigue vigente
        for (const m of hilo.mensajes) {
          if (m.rol !== "herramienta") {
            burbuja(m.rol, m.texto, m.nivel);
          } else if (m.propuesta) {
            anadirTarjeta(m.propuesta); // acción ya decidida: la tarjeta con su resultado
          } else {
            lineaHerramienta(m.nombre, {});
            if (m.estado) {
              ultima = { el: tarjetaEstado(m.estado), resumen: m.estado };
              log.append(ultima.el);
            }
          }
        }
        if (hilo.pendiente) anadirTarjeta(hilo.pendiente);
        if (ultima) comprobarVigencia(ultima);
      } catch {
        // el backend se reinició o el asistente no está disponible: se empieza de cero
        hiloId = null;
        guardarHilo(null);
        clear(log);
        bienvenida();
      }
      refrescarControles();
    }

    // --- Estado del asistente -------------------------------------------------------------------

    async function comprobarEstado({ manual = false } = {}) {
      let estado;
      try {
        estado = await asistenteApi.estado();
      } catch (error) {
        estado = { disponible: false, motivo: `No se puede consultar el asistente: ${error.message}` };
      }
      disponible = estado.disponible;
      niveles = estado.niveles ?? [];
      extremos = { superior: estado.superior ?? null, inferior: estado.inferior ?? null };
      if (disponible && estado.nivel) usarNivel(estado.nivel, estado.modelo, estado.perfil);
      else if (disponible && estado.modelo) subtitulo.textContent = `Ollama · ${estado.modelo}`;
      else subtitulo.textContent = "Sin modelo disponible";
      pintarContinuo();
      clear(aviso);
      if (!disponible) {
        const msg = stateMessage({
          icon: "alert-triangle",
          title: "El asistente no está disponible",
          detail: "No hay ningún modelo de IA activado en este servidor. Puedes consultar la red desde Resumen, Salud, Seguridad UE y Logs.",
          action: { label: "Reintentar", onClick: () => comprobarEstado({ manual: true }) },
          compact: true,
        });
        if (estado.motivo) {
          msg.append(h("details", { class: "as-detalle-tecnico" },
            h("summary", {}, "Detalle técnico para quien administra el servidor"),
            h("p", { class: "state-msg__detail mono" }, estado.motivo)));
        }
        aviso.append(msg);
        if (manual) toast("El asistente sigue sin modelo disponible");
      } else if (manual) {
        toast("Asistente conectado");
      }
      clearTimeout(reintento);
      reintento = setTimeout(comprobarEstado, disponible ? REFRESCO_MS : REINTENTO_MS);
      refrescarControles();
    }

    // --- Auditoría -------------------------------------------------------------------------------

    async function cargarAuditoria() {
      let datos;
      try {
        datos = await asistenteApi.propuestas(20);
      } catch (error) {
        clear(listaAuditoria).append(
          stateMessage({ icon: "x-circle", title: "No se pudo cargar el registro", detail: error.message, compact: true }),
        );
        return;
      }
      clear(listaAuditoria);
      if (!datos.disponible) {
        listaAuditoria.append(
          stateMessage({ icon: "slash-circle", title: "Registro no disponible", detail: datos.motivo, compact: true }),
        );
        return;
      }
      if (datos.propuestas.length === 0) {
        listaAuditoria.append(
          stateMessage({
            icon: "info",
            title: "Todavía no hay propuestas",
            detail: "Aquí se registran las acciones propuestas desde el chat del asistente con su aprobación y resultado. Las acciones manuales sobre UEs quedan en Seguridad UE › Historial.",
            compact: true,
          }),
        );
        return;
      }
      listaAuditoria.append(
        h(
          "ol",
          { class: "as-aud__lista" },
          datos.propuestas.map((p) =>
            h(
              "li",
              { class: "as-aud__item" },
              h("span", { class: "as-aud__hora mono" }, utc(p.ts).slice(11, 16) + " UTC"),
              h("span", { class: "as-aud__titulo" }, p.titulo),
              h("span", { class: "as-aud__insignias" }, insigniaEstado(p.estado),
                p.aviso ? h("span", { class: "chip as-chip--forzada" }, "Forzada") : null,
                insigniaVerificacion(p.verificacion)),
              p.resultado && h("span", { class: "as-aud__resultado" }, p.resultado),
            ),
          ),
        ),
      );
    }

    refrescarControles();
    comprobarEstado();
    recuperarHilo();
    cargarAuditoria();

    return {
      irA: (vista) => sub.mostrar(vista),
      unmount() {
        abortar.abort();
        clearTimeout(reintento);
      },
    };
  },
};
