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
let ultimoFoco = null;

const GLOSARIO = [
  ["UE", "Dispositivo móvil conectado a la red 5G (aquí simulado con srsUE)."],
  ["gNB", "Estación base 5G (aquí OCUDU) que conecta los UEs con el core."],
  ["Core (AMF/SMF/UPF)", "Núcleo Open5GS: AMF gestiona registros, SMF sesiones PDU y UPF el tráfico de datos."],
  ["N2 / N3 / N6", "N2: control gNB↔AMF (SCTP); N3: datos gNB↔UPF (GTP-U/UDP); N6: salida del UPF hacia la red."],
  ["PLMN / IMSI / RNTI", "PLMN: código de red (00101); IMSI: identificador fijo de la SIM; C-RNTI: id temporal en radio."],
  ["BLER / SoC / ZMQ", "BLER: tasa de bloques con error en radio; SoC: temperatura del procesador del servidor; ZMQ: radio simulada por red local."],
];

export function openShortcuts() {
  if (dialog && !dialog.open) {
    ultimoFoco = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    dialog.showModal();
  }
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
    h(
      "details",
      { class: "glosario" },
      h("summary", {}, "Glosario rápido 5G (siglas)"),
      h(
        "dl",
        { class: "glosario__lista" },
        GLOSARIO.flatMap(([sigla, desc]) => [h("dt", { class: "mono" }, sigla), h("dd", { class: "muted" }, desc)]),
      ),
    ),
    h("button", { class: "btn", type: "button", onClick: () => el.close() }, "Cerrar"),
  );
  el.addEventListener("close", () => {
    ultimoFoco?.focus?.();
    ultimoFoco = null;
  });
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
