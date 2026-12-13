// Controles que aparecen en más de un sitio y deben estar siempre sincronizados:
// el selector de gNB y el botón de pausa. Ambos leen y escriben en el store,
// así que dos copias en pantalla muestran siempre lo mismo.

import { h } from "../core/dom.js";
import { icon } from "../core/icons.js";

/** Selector de nodo gNB. Las opciones salen de /api/salud/meta. */
export function gnbSelect(store) {
  const select = h("select", { class: "select", "aria-label": "Seleccionar nodo gNB" });

  function render() {
    const { meta, gnb } = store.get();
    const gnbs = meta?.gnbs ?? [];
    const key = gnbs.join("|");
    if (select.dataset.key !== key) {
      select.replaceChildren(...gnbs.map((name) => h("option", { value: name }, name)));
      select.dataset.key = key;
    }
    select.disabled = gnbs.length === 0;
    select.value = gnb && gnbs.includes(gnb) ? gnb : (gnbs[0] ?? "");
  }

  select.addEventListener("change", () => store.set({ gnb: select.value }));
  render();
  const unsubscribe = store.subscribe((_state, changed) => {
    if ("meta" in changed || "gnb" in changed) render();
  });
  return { el: select, destroy: unsubscribe };
}

/** Botón que pausa y reanuda el flujo de datos. */
export function pauseButton(store, { pauseLabel, resumeLabel, showKbd = false }) {
  const iconSlot = h("span", { class: "icon" });
  const label = h("span", { class: "btn__texto" });
  const button = h(
    "button",
    {
      class: "btn",
      type: "button",
      onClick: () => store.set({ paused: !store.get().paused }),
    },
    iconSlot,
    label,
    showKbd && h("kbd", { class: "kbd" }, "Espacio"),
  );

  function render() {
    const paused = store.get().paused;
    label.textContent = paused ? resumeLabel : pauseLabel;
    iconSlot.replaceChildren(icon(paused ? "play" : "pause", { size: 14 }));
    button.classList.toggle("btn--active", paused);
  }

  render();
  const unsubscribe = store.subscribe((_state, changed) => {
    if ("paused" in changed) render();
  });
  return { el: button, destroy: unsubscribe };
}
