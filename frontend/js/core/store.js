// Estado compartido de la aplicación. Es el "tablón" por el que se hablan la cabecera,
// la barra lateral y los módulos sin conocerse entre sí:
//   - el módulo Salud publica (global, topology, mock, connection, lastUpdate, meta)
//   - la cabecera y la barra lateral los leen y se repintan
//   - la cabecera publica (paused, theme, gnb) y el módulo Salud reacciona
// Solo se guardan en el navegador las preferencias (tema y gNB elegido).

const KEY = "nemotel.prefs";

const state = {
  theme: "dark",
  gnb: null,
  paused: false,
  window: "live",
  activeModule: null,
  connection: "connecting", // connecting | live | paused | reconnecting | offline
  meta: null, // respuesta de /api/salud/meta
  global: null, // aviso global del overview
  topology: [], // [{ id, label, state }]
  mock: false, // true si algún dato viene de la fuente de ejemplo
  lastUpdate: null, // marca de tiempo (ms) de la última respuesta correcta
};

const subscribers = new Set();

const VALID_WINDOWS = new Set(["live", "15m", "1h", "24h"]);

function load() {
  try {
    const prefs = JSON.parse(localStorage.getItem(KEY) ?? "{}");
    if (prefs.theme === "light" || prefs.theme === "dark") state.theme = prefs.theme;
    if (typeof prefs.gnb === "string") state.gnb = prefs.gnb;
    if (VALID_WINDOWS.has(prefs.window)) state.window = prefs.window;
  } catch {
    // sin almacenamiento o contenido ilegible: se usan los valores por defecto
  }
}

function save() {
  try {
    localStorage.setItem(KEY, JSON.stringify({ theme: state.theme, gnb: state.gnb, window: state.window }));
  } catch {
    // modo privado o almacenamiento bloqueado: no pasa nada
  }
}

const same = (a, b) =>
  a === b || (typeof a === "object" && typeof b === "object" && JSON.stringify(a) === JSON.stringify(b));

export const store = {
  get: () => state,

  /** Aplica un cambio y avisa a los suscriptores solo de lo que cambió de verdad. */
  set(patch) {
    const changed = {};
    for (const [key, value] of Object.entries(patch)) {
      if (!same(state[key], value)) changed[key] = value;
    }
    if (Object.keys(changed).length === 0) return;
    Object.assign(state, changed);
    if ("theme" in changed || "gnb" in changed || "window" in changed) save();
    subscribers.forEach((fn) => fn(state, changed));
  },

  /** fn(estado, cambios). Devuelve la función para darse de baja. */
  subscribe(fn) {
    subscribers.add(fn);
    return () => subscribers.delete(fn);
  },
};

load();
