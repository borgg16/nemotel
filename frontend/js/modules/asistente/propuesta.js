// Tarjeta de una acción propuesta por el asistente: qué hará, con qué parámetros, el riesgo
// y los botones Aprobar / Rechazar. Nada se ejecuta hasta que el operador pulsa Aprobar; las de
// riesgo alto (parar, reiniciar, bloquear) piden una segunda pulsación, como en Seguridad UE.

import { h } from "../../core/dom.js";
import { icon } from "../../core/icons.js";
import { badge } from "../../core/status.js";

const RIESGO = {
  bajo: { estado: "ok", label: "Riesgo bajo" },
  medio: { estado: "warning", label: "Riesgo medio" },
  alto: { estado: "critical", label: "Riesgo alto" },
};

const ESTADO = {
  propuesta: { estado: "nodata", label: "Pendiente de aprobación" },
  en_curso: { estado: "nodata", label: "En ejecución" },
  aplicada: { estado: "ok", label: "Aplicada" },
  fallida: { estado: "serious", label: "Fallida" },
  rechazada: { estado: "na", label: "Rechazada" },
  revertida: { estado: "na", label: "Revertida" },
};

// Comprobación del efecto tras ejecutarla (backend: verificacion.py)
const VERIFICACION = {
  verificada: { estado: "ok", label: "Verificada" },
  no_verificada: { estado: "warning", label: "No verificada" },
  error: { estado: "serious", label: "Error" },
  sin_verificar: { estado: "nodata", label: "Sin verificar" },
};

// Estado de cada paso de un plan de varias acciones (backend: plan.py)
const PASO = {
  pendiente: { estado: "na", label: "Pendiente" },
  en_curso: { estado: "nodata", label: "En curso" },
  omitido: { estado: "na", label: "Omitido" },
  fallida: { estado: "serious", label: "Fallido" },
  ...VERIFICACION,
};

const insigniaPaso = (estado) =>
  badge(PASO[estado]?.estado ?? "nodata", { label: PASO[estado]?.label ?? estado, compact: true });

function listaPasos(pasos) {
  return pasos.map((paso, i) =>
    h(
      "li",
      { class: `as-paso as-paso--${paso.estado}` },
      h("span", { class: "as-paso__num mono" }, `${i + 1}`),
      h("span", { class: "as-paso__titulo" }, paso.titulo),
      insigniaPaso(paso.estado),
      paso.detalle ? h("span", { class: "as-paso__detalle" }, paso.detalle) : null,
    ),
  );
}

// Diff de un cambio de configuración: cada línea con su clase (+ añadida, − quitada); nunca innerHTML
function vistaDiff(diff) {
  const lineas = diff.replace(/\n$/, "").split("\n");
  return h(
    "pre",
    { class: "as-prop__diff mono", "aria-label": "Cambio en el fichero" },
    lineas.map((linea) => {
      const tipo = linea.startsWith("+++") || linea.startsWith("---") ? "fichero"
        : linea.startsWith("@@") ? "zona"
        : linea.startsWith("+") ? "mas"
        : linea.startsWith("-") ? "menos"
        : "igual";
      return h("span", { class: `as-diff as-diff--${tipo}` }, `${linea}\n`);
    }),
  );
}

export const insigniaVerificacion = (verificacion) =>
  VERIFICACION[verificacion]
    ? badge(VERIFICACION[verificacion].estado, { label: VERIFICACION[verificacion].label, compact: true })
    : null;

export const insigniaRiesgo = (riesgo) =>
  badge(RIESGO[riesgo]?.estado ?? "nodata", { label: RIESGO[riesgo]?.label ?? riesgo, compact: true });

export const insigniaEstado = (estado) =>
  badge(ESTADO[estado]?.estado ?? "nodata", { label: ESTADO[estado]?.label ?? estado, compact: true });

/**
 * tarjetaPropuesta(propuesta, { onAprobar, onRechazar }) → { el, actualizar(propuesta), ocupado(bool) }
 * onAprobar y onRechazar devuelven una promesa; mientras dura, los botones quedan desactivados.
 */
export function tarjetaPropuesta(propuesta, { onAprobar, onRechazar, onRevertir }) {
  let confirmarHasta = 0;
  const estadoEl = h("span", {}, insigniaEstado(propuesta.estado));
  const resultadoEl = h("p", { class: "as-prop__resultado", hidden: !propuesta.resultado }, propuesta.resultado ?? "");
  const verificacionEl = h("p", { class: "as-prop__verificacion", hidden: true, role: "status" });
  // Un plan: sus pasos, en orden, con el estado de cada uno
  const pasosEl = propuesta.pasos ? h("ol", { class: "as-prop__pasos", "aria-label": "Pasos del plan" }) : null;

  const aprobar = h(
    "button",
    { class: "btn as-btn--primario", type: "button" },
    icon("check-circle", { size: 14 }),
    h("span", {}, "Aprobar y ejecutar"),
  );
  const rechazar = h("button", { class: "btn", type: "button" }, icon("x-circle", { size: 14 }), "Rechazar");
  const botones = h("div", { class: "as-prop__botones" }, aprobar, rechazar);
  // Un cambio de configuración aplicado se puede deshacer (restaura la copia del fichero)
  const revertir = h("button", { class: "btn", type: "button", hidden: true }, "Revertir");
  revertir.addEventListener("click", async () => {
    revertir.disabled = true;
    try {
      await onRevertir?.(propuesta);
    } finally {
      revertir.disabled = false;
    }
  });

  async function decidir(accion) {
    aprobar.disabled = rechazar.disabled = true;
    try {
      await accion();
    } finally {
      if (botones.isConnected && !botones.hidden) aprobar.disabled = rechazar.disabled = false;
    }
  }

  aprobar.addEventListener("click", () => {
    if (propuesta.riesgo === "alto" && Date.now() > confirmarHasta) {
      confirmarHasta = Date.now() + 5000;
      aprobar.lastChild.textContent = "Pulsa otra vez para confirmar";
      aprobar.classList.add("btn--active");
      setTimeout(() => {
        aprobar.lastChild.textContent = "Aprobar y ejecutar";
        aprobar.classList.remove("btn--active");
      }, 5000);
      return;
    }
    decidir(onAprobar);
  });
  rechazar.addEventListener("click", () => decidir(onRechazar));

  const parametros = Object.entries(propuesta.parametros ?? {}).filter(([clave]) => !(pasosEl && clave === "pasos"));
  const el = h(
    "article",
    { class: `as-prop as-prop--${propuesta.riesgo}`, "aria-label": `Acción propuesta: ${propuesta.titulo}` },
    h(
      "header",
      { class: "as-prop__cabecera" },
      icon("tool", { size: 16 }),
      h("h3", { class: "as-prop__titulo" }, propuesta.titulo),
    ),
    h("div", { class: "as-prop__insignias" }, insigniaRiesgo(propuesta.riesgo), estadoEl,
      propuesta.aviso ? h("span", { class: "chip as-chip--forzada" }, "Forzada") : null,
      propuesta.revertible ? h("span", { class: "chip" }, "Reversible") : null),
    // Acción que las reglas no recomiendan y que el operador ha pedido de todos modos
    propuesta.aviso &&
      h("p", { class: "as-prop__aviso", role: "note" }, icon("alert-triangle", { size: 14 }), propuesta.aviso),
    parametros.length > 0 &&
      h(
        "dl",
        { class: "as-prop__params mono" },
        parametros.map(([clave, valor]) => [h("dt", {}, clave), h("dd", {}, String(valor))]),
      ),
    pasosEl,
    propuesta.diff ? vistaDiff(propuesta.diff) : null,
    h(
      "p",
      { class: "as-prop__nota" },
      pasosEl
        ? "No se ejecuta nada hasta que lo apruebes. Los pasos van en orden y se comprueba cada uno; si uno falla, no se sigue."
        : "No se ejecuta nada hasta que lo apruebes. Queda en el registro de auditoría.",
    ),
    botones,
    revertir,
    resultadoEl,
    verificacionEl,
  );

  function actualizar(nueva) {
    propuesta = nueva;
    estadoEl.replaceChildren(insigniaEstado(nueva.estado));
    botones.hidden = nueva.estado !== "propuesta";
    revertir.hidden = !(onRevertir && nueva.herramienta === "cambiar_configuracion" && nueva.estado === "aplicada");
    resultadoEl.hidden = !nueva.resultado || Boolean(pasosEl); // en un plan ya lo dicen los pasos
    resultadoEl.textContent = nueva.resultado ?? "";
    // ¿Ha surtido efecto? Primero «comprobando…» y después el resultado de la comprobación
    verificacionEl.hidden = !nueva.verificacion;
    if (pasosEl && nueva.pasos) pasosEl.replaceChildren(...listaPasos(nueva.pasos));
    if (nueva.verificacion === "verificando") {
      verificacionEl.replaceChildren(
        icon("clock", { size: 14 }),
        pasosEl ? "Ejecutando el plan paso a paso…" : "Comprobando que ha surtido efecto…",
      );
    } else if (nueva.verificacion) {
      verificacionEl.replaceChildren(
        ...[insigniaVerificacion(nueva.verificacion), nueva.verificacion_detalle].filter(Boolean),
      );
    }
  }

  actualizar(propuesta);
  return { el, actualizar };
}
