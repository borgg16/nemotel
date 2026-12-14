// Cliente de la API del Asistente (/api/asistente/...).
//
// El chat, aprobar y rechazar responden en streaming (text/event-stream): cada evento es una
// línea «data: {json}». EventSource solo admite GET, así que se lee con fetch + ReadableStream.
// Todas llevan la cabecera X-Nemotel, que el backend exige (una web ajena no puede enviarla).

import { CONFIG } from "../../config.js";
import { getJSON } from "../../core/api.js";
import { cabecerasAccion } from "../../shared/token.js";

export const asistenteApi = {
  estado: () => getJSON("/api/asistente/estado", { timeoutMs: 5000 }),
  propuestas: (limite = 20) => getJSON(`/api/asistente/propuestas?limite=${limite}`),
  hilo: (hiloId) => getJSON(`/api/asistente/hilos/${encodeURIComponent(hiloId)}`),
  chat: (texto, hiloId, opciones) => eventos("/api/asistente/chat", { texto, hilo_id: hiloId ?? null }, opciones),
  aprobar: (hiloId, propuestaId, opciones) =>
    eventos(`/api/asistente/hilos/${encodeURIComponent(hiloId)}/aprobar`, { propuesta_id: propuestaId }, opciones),
  revertir: async (propuestaId) => {
    const r = await fetch(`${CONFIG.apiBase}/api/asistente/propuestas/${encodeURIComponent(propuestaId)}/revertir`, {
      method: "POST",
      headers: cabecerasAccion({ Accept: "application/json" }),
    });
    const cuerpo = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(cuerpo.detail ? String(cuerpo.detail) : `HTTP ${r.status}`);
    return cuerpo;
  },
  rechazar: (hiloId, propuestaId, opciones) =>
    eventos(`/api/asistente/hilos/${encodeURIComponent(hiloId)}/rechazar`, { propuesta_id: propuestaId }, opciones),
};

/** POST que devuelve los eventos del servidor uno a uno (for await … of). */
async function* eventos(path, body, { signal } = {}) {
  const response = await fetch(CONFIG.apiBase + path, {
    method: "POST",
    headers: cabecerasAccion({ "Content-Type": "application/json", Accept: "text/event-stream" }),
    body: JSON.stringify(body),
    signal,
  });
  if (!response.ok) {
    let detalle = "";
    try {
      const d = (await response.json()).detail;
      detalle = Array.isArray(d) ? d.map((x) => x.msg).join("; ") : (d ?? "");
    } catch {
      // la respuesta de error no era JSON
    }
    throw new Error(detalle ? String(detalle) : `HTTP ${response.status}`);
  }

  const lector = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let pendiente = "";
  for (;;) {
    const { value, done } = await lector.read();
    if (done) break;
    pendiente += value;
    let corte;
    while ((corte = pendiente.indexOf("\n\n")) >= 0) {
      const bloque = pendiente.slice(0, corte);
      pendiente = pendiente.slice(corte + 2);
      const datos = bloque
        .split("\n")
        .filter((linea) => linea.startsWith("data:"))
        .map((linea) => linea.slice(5).trimStart())
        .join("\n");
      if (datos) yield JSON.parse(datos);
    }
  }
}
