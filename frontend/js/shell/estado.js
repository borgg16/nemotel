// Estado general en todas las pestañas: la cabecera (aviso global, «En vivo», «Datos de ejemplo») y la
// barra lateral (topología) se alimentaban solo desde Salud, así que en las demás pestañas se quedaban en
// «Esperando datos…». Aquí se piden /api/salud/meta y /api/salud/overview cada pocos segundos mientras la
// pestaña abierta no es Salud (Salud ya los publica con su propio refresco, más rápido).

import { getJSON } from "../core/api.js";

const CADA_MS = 8000;

export function vigilarEstado(store) {
  let temporizador = 0;

  async function leer() {
    const s = store.get();
    if (s.activeModule !== "salud" && !s.paused) {
      try {
        const meta = s.meta ?? (await getJSON("/api/salud/meta"));
        const o = await getJSON(`/api/salud/overview?ventana=${encodeURIComponent(s.window || "15m")}`);
        store.set({
          meta,
          global: o.global_status,
          topology: o.cards.map((c) => ({ id: c.id, label: c.title, state: c.state })),
          mock: o.cards.some((c) => c.indicators.some((i) => i.source === "mock")),
          lastUpdate: Date.now(),
          connection: "live",
        });
      } catch {
        store.set({ connection: "offline" });
      }
    }
    temporizador = setTimeout(leer, CADA_MS);
  }

  leer();
  return () => clearTimeout(temporizador);
}
