// Cabecera de tres filas:
//   1. marca del laboratorio, PLMN, aviso global y estado de la conexión
//   2. pestañas de los módulos
//   3. filtros (nodo gNB y ventana de tiempo)
// Todo lo que muestra sale del store; la cabecera no pide nada a la API.

import { h } from "../core/dom.js";
import { icon } from "../core/icons.js";
import { store } from "../core/store.js";
import { toggleTheme } from "../core/theme.js";
import { cambiarIdioma, siguienteIdioma } from "../core/i18n.js";
import { ago } from "../core/format.js";
import { STATES, badge } from "../core/status.js";
import { MODULES } from "../modules/registry.js";
import { gnbSelect, pauseButton } from "../shared/controls.js";
import { openShortcuts } from "./shortcuts.js";

const CONNECTION = {
  connecting: { text: "Conectando…", led: "reconnecting" },
  live: { text: "En vivo", led: "live" },
  paused: { text: "Pausado", led: "paused" },
  reconnecting: { text: "Reconectando…", led: "reconnecting" },
  offline: { text: "Sin conexión", led: "offline" },
};

const WINDOWS = [
  { id: "live", label: "En vivo" },
  { id: "15m", label: "15 min" },
  { id: "1h", label: "1 h" },
  { id: "24h", label: "24 h" },
];

/** En una pantalla estrecha las pestañas se desplazan en horizontal: la activa se trae a la vista. */
function mostrarPestana(link) {
  const tabs = link.parentElement;
  if (!tabs || tabs.scrollWidth <= tabs.clientWidth) return;
  const reducir = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  link.scrollIntoView({ block: "nearest", inline: "center", behavior: reducir ? "auto" : "smooth" });
}

export function mountHeader(root) {
  const lab = h("span", { class: "chip mono topbar__extra" });
  const plmn = h("span", { class: "chip mono topbar__extra" });
  const mock = h(
    "span",
    {
      class: "chip chip--info",
      hidden: true,
      title: "Los datos proceden de la fuente de ejemplo, no del laboratorio",
    },
    "Datos de ejemplo",
  );
  const pill = h("div", { class: "global-pill", role: "status" });
  let pillKey = null;

  const led = h("span", { class: "led", "aria-hidden": "true" });
  const liveText = h("span", { class: "mono" });
  const updated = h("span", { class: "mono muted topbar__extra" });
  const pause = pauseButton(store, { pauseLabel: "Pausar vista", resumeLabel: "Reanudar vista" });

  const themeButton = h("button", { class: "btn btn--icon", type: "button", onClick: toggleTheme });
  // Idioma: el botón dice a cuál se cambia (ES ↔ EN); la elección se guarda en el navegador
  const otro = siguienteIdioma();
  const langButton = h(
    "button",
    { class: "btn btn--icon mono", type: "button", "aria-label": `Cambiar a ${otro.nombre}`, title: `Cambiar a ${otro.nombre}`,
      onClick: () => cambiarIdioma(otro.id) },
    // Solo el nombre corto va en el otro idioma; la etiqueta accesible está en el idioma actual
    h("span", { lang: otro.id }, otro.corto),
  );
  const helpButton = h(
    "button",
    // Las pistas de atajos no se enseñan por toda la pantalla: «?» (o este botón) abre la lista completa
    { class: "btn btn--icon", type: "button", "aria-label": "Atajos de teclado", title: "Atajos de teclado (?)", "aria-keyshortcuts": "?", onClick: openShortcuts },
    icon("help", { size: 18 }),
  );
  const settingsButton = h(
    "button",
    {
      class: "btn btn--icon",
      type: "button",
      "aria-label": "Ajustes (próximamente)",
      "aria-disabled": "true",
      title: "Ajustes: próximamente",
    },
    icon("sliders", { size: 18 }),
  );
  const avatar = h("span", { class: "avatar", role: "img", "aria-label": "Usuario" }, icon("user", { size: 18 }));

  const tabLinks = MODULES.map((m) =>
    h("a", { class: "tab", href: `#${m.id}`, dataset: { id: m.id }, "aria-keyshortcuts": `g ${m.shortcut}` }, m.title),
  );

  const windowScope = h("span", { class: "hint topbar__window-scope", hidden: true }, "Aplica a Salud, Resumen y Logs");
  const select = gnbSelect(store);
  const windowButtons = WINDOWS.map((w) =>
    h(
      "button",
      { type: "button", "aria-pressed": String(w.id === store.get().window), onClick: () => store.set({ window: w.id }) },
      w.label,
    ),
  );

  root.append(
    h(
      "div",
      { class: "topbar__row topbar__row--brand" },
      h("div", { class: "topbar__left" }, h("span", { class: "topbar__title" }, "Consola NOC"), lab, plmn, pill, mock),
      h(
        "div",
        { class: "topbar__right" },
        h("span", { class: "live" }, led, liveText, updated),
        pause.el,
        h("span", { class: "divider", "aria-hidden": "true" }),
        themeButton,
        langButton,
        helpButton,
        settingsButton,
        avatar,
      ),
    ),
    h("div", { class: "topbar__row topbar__row--tabs" }, h("nav", { class: "tabs", "aria-label": "Módulos" }, tabLinks)),
    h(
      "div",
      { class: "topbar__row topbar__row--filters" },
      h(
        "div",
        { class: "filters" },
        h(
          "div",
          { class: "filters__group" },
          h("label", { class: "label-caps muted", for: "filtro-gnb" }, "Nodo gNB:"),
          select.el,
        ),
        h("span", { class: "divider", "aria-hidden": "true" }),
        h(
          "div",
          { class: "filters__group" },
          h("span", { class: "label-caps muted", id: "filtro-ventana" }, "Ventana:"),
          h("div", { class: "seg", role: "group", "aria-labelledby": "filtro-ventana" }, windowButtons),
          windowScope,
        ),
      ),
    ),
  );
  select.el.id = "filtro-gnb";

  function renderPill(state) {
    let st;
    let text;
    if (state.connection === "offline") {
      st = "nodata";
      text = "Sin conexión · la API no responde";
    } else if (!state.global) {
      st = "nodata";
      text = "Esperando datos…";
    } else {
      st = state.global.state;
      text = `${STATES[st]?.label ?? "Sin datos"} · ${state.global.headline}`;
    }
    const key = `${st}|${text}`;
    if (key === pillKey) return; // no se repinta (ni se anuncia) si no ha cambiado
    pillKey = key;
    const insignia = badge(st, { label: text, large: true });
    const offline = state.connection === "offline";
    const clicable = Boolean(state.global) && st !== "ok" && !offline;
    pill.replaceChildren(
      clicable
        ? h("a", { class: "global-pill__link", href: "#salud/estado", title: "Ver detalle del aviso en Salud" }, insignia)
        : insignia,
    );
  }

  function renderUpdated(state) {
    updated.textContent =
      state.lastUpdate && state.connection !== "offline" ? `· Actualizado ${ago(state.lastUpdate)}` : "";
  }

  function render(state) {
    lab.textContent = state.meta?.lab_name ?? "—";
    plmn.textContent = `PLMN ${state.meta?.plmn ?? "—"}`;
    mock.hidden = !state.mock;
    renderPill(state);

    const conn = CONNECTION[state.connection] ?? CONNECTION.connecting;
    led.className = `led led--${conn.led}`;
    liveText.textContent = conn.text;
    renderUpdated(state);

    for (const link of tabLinks) {
      const activa = link.dataset.id === state.activeModule;
      if (activa && !link.hasAttribute("aria-current")) requestAnimationFrame(() => mostrarPestana(link));
      if (activa) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }

    windowButtons.forEach((button, i) => button.setAttribute("aria-pressed", String(WINDOWS[i].id === state.window)));
    windowScope.hidden = ["salud", "resumen", "logs"].includes(state.activeModule);

    const dark = state.theme === "dark";
    themeButton.replaceChildren(icon(dark ? "sun" : "moon", { size: 18 }));
    themeButton.setAttribute("aria-label", dark ? "Cambiar a tema claro" : "Cambiar a tema oscuro");
  }

  render(store.get());
  store.subscribe((state) => render(state));
  setInterval(() => renderUpdated(store.get()), 1000);
}
