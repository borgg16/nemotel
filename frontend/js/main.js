// Arranque de la interfaz: tema, barra lateral, cabecera, atajos y enrutado por módulos.
// Cada módulo se carga solo cuando se visita su pestaña (import dinámico).

import { clear } from "./core/dom.js";
import { store } from "./core/store.js";
import { loadStyles } from "./core/styles.js";
import { initTheme } from "./core/theme.js";
import { iniciarTraductor } from "./core/traductor.js";
import { MODULES } from "./modules/registry.js";
import { stateMessage } from "./shared/state-message.js";
import { capturarToken } from "./shared/token.js";
import { mountHeader } from "./shell/header.js";
import { vigilarEstado } from "./shell/estado.js";
import { mountSidebar } from "./shell/sidebar.js";
import { initShortcuts } from "./shell/shortcuts.js";
import { toast } from "./shell/toast.js";

const outlet = document.getElementById("contenido");
let current = null;
let montado = null; // id de la pestaña montada ahora (para cambiar de subpestaña sin volver a montarla)
let navigationToken = 0;

function go(id) {
  location.hash = id;
}

// El hash es «#<pestaña>», «#<pestaña>/<subpestaña>» y, detrás, «?a=1&b=2»: la subpestaña y los
// parámetros llegan al módulo (p. ej. #salud/laboratorio o #logs/registros?fuente=gnb&q=…)
const ALIAS_MODULO = { seguridad: "seguridad-ue" };

function leerHash() {
  const [ruta, consulta = ""] = location.hash.slice(1).split("?");
  // «#/salud» o «#SALUD» también valen: se quitan las barras del principio y se pasa a minúsculas
  const [crudo, sub = null] = ruta.replace(/^\/+/, "").toLowerCase().split("/");
  const id = ALIAS_MODULO[crudo] ?? crudo;
  return { id: id || MODULES[0].id, sub: sub || null, params: new URLSearchParams(consulta), eraAlias: crudo in ALIAS_MODULO };
}

async function navigate() {
  if (location.hash === "#contenido") {
    history.replaceState(null, "", `#${montado || MODULES[0].id}`);
    outlet?.focus();
    return;
  }
  const token = ++navigationToken;
  const { id, sub, params, eraAlias } = leerHash();
  if (eraAlias) {
    const q = params.toString();
    history.replaceState(null, "", `#${id}${sub ? `/${sub}` : ""}${q ? `?${q}` : ""}`);
  }
  let entry = MODULES.find((m) => m.id === id);
  if (!entry) {
    // Dirección que no es de ninguna pestaña: se avisa y se corrige la barra de direcciones (sin dejar
    // la dirección mala en el historial, para que «atrás» no vuelva a ella)
    entry = MODULES[0];
    toast(`No existe la sección «${id}»: te llevo a ${entry.title}`);
    history.replaceState(null, "", `#${entry.id}`);
  }

  // Otra subpestaña de la pestaña que ya está abierta: no se vuelve a montar (se conserva su estado)
  if (montado === entry.id && current?.irA) {
    current.irA(sub, params);
    return;
  }

  current?.unmount?.();
  current = null;
  montado = null;
  clear(outlet);
  store.set({ activeModule: entry.id });
  document.title = `${entry.title} · NEMOTEL`;

  try {
    const module = (await entry.loader()).default;
    await Promise.all((module.styles ?? []).map(loadStyles)); // hojas de estilo propias del módulo
    if (token !== navigationToken) return; // el usuario ya se fue a otra pestaña
    current = module.mount(outlet, { store, toast, params, sub }) ?? null;
    montado = entry.id;
  } catch (error) {
    console.error(error);
    outlet.append(
      stateMessage({
        icon: "x-circle",
        title: `No se pudo cargar el módulo ${entry.title}`,
        detail: `${error.message}. Recarga la página; si persiste, revisa la consola del navegador.`,
        action: { label: "Reintentar", onClick: navigate },
      }),
    );
  }
}

capturarToken(); // antes de enrutar: #token=… no es una pestaña
initTheme();
iniciarTraductor(); // con un idioma distinto del español, traduce lo que se pinta (core/i18n.js)
mountSidebar(document.getElementById("sidebar"));
initShortcuts({ modules: MODULES, go });
mountHeader(document.getElementById("header"));
vigilarEstado(store); // la cabecera y la barra lateral, al día en todas las pestañas
document.querySelector(".skip-link")?.addEventListener("click", (event) => {
  event.preventDefault();
  outlet?.focus();
});
window.addEventListener("hashchange", navigate);
navigate();
