// Cliente de la API. Es el único fichero que sabe cómo se piden los datos:
// si mañana cambian las rutas o llega el WebSocket, se toca aquí y en stream.js.

import { CONFIG } from "../config.js";
import { cabecerasAccion } from "../shared/token.js";

export class ApiError extends Error {
  constructor(message, { status = null, cause = null, detail = "" } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.cause = cause;
    this.detail = detail; // el motivo que da la API (sin «HTTP 403:»), para enseñarlo tal cual
  }
}

/** Petición que devuelve JSON. Lanza ApiError con un mensaje comprensible si algo falla. */
async function requestJSON(path, { method = "GET", timeoutMs = CONFIG.requestTimeoutMs, headers = {} } = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(CONFIG.apiBase + path, {
      method,
      headers: { Accept: "application/json", ...headers },
      signal: controller.signal,
    });
    if (!response.ok) {
      let detail = "";
      try {
        detail = (await response.json()).detail ?? "";
      } catch {
        // la respuesta de error no era JSON
      }
      throw new ApiError(`HTTP ${response.status}${detail ? `: ${detail}` : ""}`, {
        status: response.status,
        detail: Array.isArray(detail) ? detail.map((d) => d.msg).join("; ") : String(detail),
      });
    }
    return await response.json();
  } catch (error) {
    if (error instanceof ApiError) throw error;
    const aborted = error?.name === "AbortError";
    throw new ApiError(
      aborted ? "La API no respondió a tiempo" : "No se puede contactar con la API",
      { cause: error },
    );
  } finally {
    clearTimeout(timer);
  }
}

/** GET que devuelve JSON. */
export function getJSON(path, opciones) {
  return requestJSON(path, { ...opciones, method: "GET" });
}

/** GET con caché ETag en memoria: si el servidor responde 304, reutiliza el último JSON sin transferir el cuerpo. */
export async function getJSONConEtag(path, cache, { timeoutMs = CONFIG.requestTimeoutMs } = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const previo = cache.get(path);
  try {
    const headers = { Accept: "application/json" };
    if (previo?.etag) headers["If-None-Match"] = previo.etag;
    const response = await fetch(CONFIG.apiBase + path, { method: "GET", headers, signal: controller.signal });
    if (response.status === 304 && previo) return previo.datos;
    if (!response.ok) {
      let detail = "";
      try { detail = (await response.json()).detail ?? ""; } catch { /* no JSON */ }
      throw new ApiError(`HTTP ${response.status}${detail ? `: ${detail}` : ""}`, {
        status: response.status,
        detail: Array.isArray(detail) ? detail.map((d) => d.msg).join("; ") : String(detail),
      });
    }
    const datos = await response.json();
    const etag = response.headers.get("ETag");
    if (etag) {
      if (cache.size > 16) cache.clear();
      cache.set(path, { etag, datos });
    }
    return datos;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new ApiError(error?.name === "AbortError" ? "La API no respondió a tiempo" : "No se puede contactar con la API", { cause: error });
  } finally {
    clearTimeout(timer);
  }
}

/** POST sin cuerpo que devuelve JSON (acciones como "sincronizar"). */
export function postJSON(path, opciones) {
  return requestJSON(path, { ...opciones, method: "POST" });
}

/**
 * POST de una acción con efecto real (arrancar o parar el laboratorio…).
 * Lleva la cabecera X-Nemotel, que el backend exige: una web ajena abierta en el navegador no puede
 * enviarla sin permiso (CORS), así que ninguna otra página puede pedir estas acciones.
 */
export function postAccion(path, opciones) {
  return requestJSON(path, { timeoutMs: 15000, ...opciones, method: "POST", headers: cabecerasAccion() });
}

/** Rutas del módulo Salud (backend: /api/salud/...). */
export const saludApi = {
  meta: () => getJSON("/api/salud/meta"),
  snapshot: (ventana = "15m") => getJSON(`/api/salud/snapshot?ventana=${encodeURIComponent(ventana)}`),
  sync: () => postJSON("/api/salud/sync"),
  overview: () => getJSON("/api/salud/overview"),
  ues: () => getJSON("/api/salud/ues"),
  comprobaciones: () => getJSON("/api/salud/comprobaciones"),
  proceso: (nombre) => getJSON(`/api/salud/process/${encodeURIComponent(nombre)}`),
};
