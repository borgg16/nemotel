// Atajos de teclado y diálogo de ayuda.
//   Espacio  pausar/reanudar el flujo de datos
//   g + r/s/m/u/l/a  ir a Resumen, Salud, Mapa, Seguridad UE, Logs o Asistente
//   /  ir al buscador (Logs)
//   ↑ ↓ y a  moverse por los UEs y saltar a su acción (Seguridad UE)
//   ?  abrir esta ayuda
// Es el único sitio donde se enseñan: la interfaz no los pinta junto a cada control para no distraer.

import { h } from "../core/dom.js";
import { store } from "../core/store.js";

let dialog = null;

export function openShortcuts() {
  if (dialog && !dialog.open) dialog.showModal();
}

function buildDialog(modules) {
  const rows = [
    ["Espacio", "Pausar o reanudar el flujo de datos"],
    ["g y luego una letra", modules.map((m) => `${m.shortcut} = ${m.title}`).join(", ")],
    ["/", "Ir al buscador (en Logs)"],
    ["← →", "Cambiar de subpestaña (con el foco en ellas)"],
    ["↑ ↓", "Pasar al UE anterior o siguiente (en la tabla de Seguridad UE)"],
    ["a", "Ir a la acción recomendada del UE elegido (bloquear, limitar…)"],
    ["?", "Abrir esta ayuda"],
    ["Esc", "Cerrar esta ayuda"],
  ];
  const el = h(
    "dialog",
    { "aria-labelledby": "atajos-titulo" },
    h("h2", { id: "atajos-titulo" }, "Atajos de teclado"),
    h(
      "table",
      {},
      h(
        "tbody",
        {},
        rows.map(([keys, text]) =>
          h("tr", {}, h("td", {}, h("kbd", { class: "kbd" }, keys)), h("td", {}, text)),
        ),
      ),
    ),
    h("button", { class: "btn", type: "button", onClick: () => el.close() }, "Cerrar"),
  );
  return el;
}

const isTyping = (target) =>
  target instanceof HTMLElement &&
  (target.isContentEditable || ["INPUT", "SELECT", "TEXTAREA"].includes(target.tagName));

const isActivable = (target) =>
  target instanceof HTMLElement && ["BUTTON", "A", "SUMMARY"].includes(target.tagName);

export function initShortcuts({ modules, go }) {
  dialog = buildDialog(modules);
  document.body.append(dialog);

  let waitingSecondKey = false;
  let timer = null;

  window.addEventListener("keydown", (event) => {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    if (isTyping(event.target) || dialog.open) return;

    if (waitingSecondKey) {
      waitingSecondKey = false;
      clearTimeout(timer);
      const target = modules.find((m) => m.shortcut === event.key.toLowerCase());
      if (target) {
        event.preventDefault();
        go(target.id);
      }
      return;
    }

    if (event.key === "g") {
      waitingSecondKey = true;
      timer = setTimeout(() => (waitingSecondKey = false), 1000);
    } else if (event.key === "?") {
      event.preventDefault();
      openShortcuts();
    } else if (event.code === "Space" && !isActivable(event.target)) {
      event.preventDefault();
      store.set({ paused: !store.get().paused });
    }
  });
}
