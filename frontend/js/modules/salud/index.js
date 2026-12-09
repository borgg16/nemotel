// Módulo Salud: dibuja la pantalla y la mantiene al día.
//
// Cómo encaja todo:
//   1. mount() crea el esqueleto de la pantalla y un Stream que pide datos a la API cada segundo.
//   2. Cada respuesta llega como evento "data": se repinta lo que cambió y se publica en el store
//      lo que necesitan la cabecera y la barra lateral (aviso global, topología, conexión…).
//   3. Los controles de la cabecera (pausa, gNB) escriben en el store y este módulo reacciona.
//   4. unmount() para el Stream y las suscripciones al cambiar de pestaña.

import { h } from "../../core/dom.js";
import { icon } from "../../core/icons.js";
import { saludApi } from "../../core/api.js";
import { Stream } from "../../core/stream.js";
import { CONFIG } from "../../config.js";
import { gnbSelect, pauseButton } from "../../shared/controls.js";
import { stateMessage } from "../../shared/state-message.js";
import { renderBanner } from "./banner.js";
import { renderCards } from "./cards.js";
import { renderChecks } from "./checks.js";
import { createFooter } from "./footer.js";
import { renderProcess } from "./process.js";
import { createControl } from "./control.js";
import { renderUes } from "./ues.js";

const settled = (result) => (result.status === "fulfilled" ? result.value : null);
const reason = (result) => (result.status === "rejected" ? result.reason?.message ?? "Error desconocido" : null);

/**
 * Pide todo lo que necesita la pantalla en una sola petición (snapshot): así todos los bloques
 * salen de la misma lectura. Solo el overview es imprescindible; si otro bloque falla, el backend
 * lo indica en `errors` y la pantalla lo muestra sin tumbar el resto.
 */
async function load(ventana) {
  const snap = await saludApi.snapshot(ventana);
  if (!snap.overview) throw new Error(snap.errors?.overview ?? "La API no devolvió el resumen");
  const errors = snap.errors ?? {};
  return {
    meta: snap.meta,
    overview: snap.overview,
    ues: snap.ues,
    checks: snap.comprobaciones,
    proceso: snap.proceso,
    errors: { ues: errors.ues ?? null, checks: errors.comprobaciones ?? null, proceso: errors.proceso ?? null },
  };
}

/** Huella de los datos sin las marcas de tiempo: si no cambia, no se repinta nada. */
const fingerprint = (data) => JSON.stringify(data, (key, value) => (key === "ts" ? undefined : value));

export default {
  id: "salud",
  title: "Salud",
  styles: ["css/salud.css"],

  mount(container, { store, toast }) {
    const local = { uesView: "table", data: null, fingerprint: null };
    const cleanups = [];

    // --- Esqueleto de la pantalla ---------------------------------------------------------
    const crumbSelect = gnbSelect(store);
    const crumbPause = pauseButton(store, { pauseLabel: "Pausar flujo", resumeLabel: "Reanudar flujo" });
    cleanups.push(crumbSelect.destroy, crumbPause.destroy);

    const telemetry = h("span", { class: "hint" }, icon("clock", { size: 14 }));
    const telemetryText = h("span", {}, "Telemetría: —");
    telemetry.append(telemetryText);

    const bannerEl = h("div", { class: "banner" });
    const cardsEl = h("div", { class: "cards" });
    const processEl = h("section", { class: "panel", "aria-labelledby": "proc-titulo" });
    const checksEl = h("section", { class: "panel", "aria-labelledby": "chk-titulo" });
    const uesEl = h("section", { class: "panel", "aria-labelledby": "ues-titulo" });

    const stream = new Stream(() => load(store.get().window), { intervalMs: 1000 });
    const footer = createFooter({
      getNextAt: () => stream.nextAt,
      isPaused: () => store.get().paused,
      getHost: () => store.get().meta?.node_name,
      onForce: async () => {
        try {
          await saludApi.sync(); // el backend descarta lo guardado y vuelve a leer las fuentes
          stream.refreshNow();
          toast("Sincronizado con las fuentes");
        } catch (error) {
          toast(`No se pudo sincronizar: ${error.message}`);
        }
      },
    });
    cleanups.push(footer.destroy);

    // Control del laboratorio: arrancar y parar el core, el gNB y el UE (se oculta si no hay API de control)
    const control = createControl({ toast, getUes: () => local.data?.ues?.ues?.length ?? 0 });

    const root = h(
      "div",
      { class: "salud" },
      h(
        "div",
        { class: "salud__crumbs" },
        h(
          "nav",
          { class: "crumbs", "aria-label": "Ruta de navegación" },
          icon("network", { size: 14 }),
          h("span", {}, "Arquitectura"),
          h("span", { class: "crumbs__sep", "aria-hidden": "true" }, "/"),
          crumbSelect.el,
          h("span", { class: "crumbs__sep", "aria-hidden": "true" }, "/"),
          h("span", { class: "crumbs__current" }, `proceso ${CONFIG.processName}`),
        ),
        h("div", { class: "crumbs__tools" }, telemetry, crumbPause.el),
      ),
      h("section", { class: "panel", "aria-label": "Estado de la arquitectura" }, bannerEl, cardsEl),
      control.el,
      processEl,
      h("div", { class: "bottom" }, checksEl, uesEl),
      footer.el,
    );
    container.append(root);

    // Primera carga: esqueletos hasta que lleguen datos (las recargas conservan lo que ya se ve)
    for (let i = 0; i < 4; i += 1) cardsEl.append(h("div", { class: "skeleton", "aria-hidden": "true" }));

    // --- Pintar -----------------------------------------------------------------------------
    function renderUesView() {
      const { data } = local;
      renderUes(uesEl, data.ues, {
        view: local.uesView,
        error: data.errors.ues,
        onView: (view) => {
          local.uesView = view;
          renderUesView();
        },
      });
    }

    function render(data) {
      renderBanner(bannerEl, data.overview);
      renderCards(cardsEl, data.overview.cards);
      renderProcess(processEl, data.proceso, data.errors.proceso);
      renderChecks(checksEl, data.checks, data.errors.checks);
      renderUesView();
    }

    // --- Reaccionar a los datos y a la conexión --------------------------------------------
    stream.addEventListener("data", (event) => {
      const data = event.detail;
      local.data = data;

      const print = fingerprint(data);
      if (print !== local.fingerprint) {
        local.fingerprint = print;
        render(data);
      }

      const meta = data.meta ?? store.get().meta;
      if (data.meta) stream.setInterval(data.meta.telemetry_interval_ms);
      telemetryText.textContent = meta ? `Telemetría: ${meta.telemetry_interval_ms} ms` : "Telemetría: —";

      store.set({
        meta,
        global: data.overview.global_status,
        topology: data.overview.cards.map((c) => ({ id: c.id, label: c.title, state: c.state })),
        mock: data.overview.cards.some((c) => c.indicators.some((i) => i.source === "mock")),
        lastUpdate: Date.now(),
      });
      footer.update();
    });

    stream.addEventListener("status", (event) => {
      const status = event.detail;
      store.set({ connection: status });
      root.classList.toggle("is-stale", status === "reconnecting" || status === "offline");
      if (status === "offline" && !local.data) {
        // Nunca llegaron datos: en vez de esqueletos eternos, se explica qué pasa y qué hacer.
        cardsEl.replaceChildren(
          stateMessage({
            icon: "x-circle",
            title: "No se puede contactar con la API",
            detail:
              "El servidor no responde. Comprueba que está en marcha (uvicorn app.main:app --reload) y pulsa Reintentar.",
            action: { label: "Reintentar", onClick: () => stream.refreshNow() },
          }),
        );
      }
    });

    // Pausa desde la cabecera, el atajo de teclado o el botón de esta pantalla
    cleanups.push(
      store.subscribe((state, changed) => {
        if ("paused" in changed) stream.setPaused(state.paused);
        if ("window" in changed) stream.refreshNow(); // otra ventana de tiempo: se pide de nuevo
      }),
    );
    stream.setPaused(store.get().paused);
    stream.start();
    control.start();

    return {
      unmount() {
        stream.stop();
        control.stop();
        cleanups.forEach((fn) => fn());
      },
    };
  },
};
