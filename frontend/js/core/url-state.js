// Sincronización ligera de filtros con los parámetros del hash (#pestaña/sub?clave=valor).
// Usa history.replaceState para conservar el estado al recargar (F5) y compartir enlaces sin llenar el historial.

export function actualizarParametrosHash(cambios) {
  const crudo = location.hash.slice(1);
  const [ruta, consulta = ""] = crudo.split("?");
  if (!ruta) return;
  const params = new URLSearchParams(consulta);
  for (const [clave, valor] of Object.entries(cambios)) {
    if (valor === null || valor === undefined || valor === "") params.delete(clave);
    else params.set(clave, String(valor));
  }
  const sufijo = params.toString();
  const nuevo = `#${ruta}${sufijo ? `?${sufijo}` : ""}`;
  if (location.hash !== nuevo) history.replaceState(null, "", nuevo);
}

export const VENTANA_MS = {
  "15m": 15 * 60 * 1000,
  "1h": 60 * 60 * 1000,
  "24h": 24 * 60 * 60 * 1000,
};

export function desdeSegunVentana(ventana) {
  const ms = VENTANA_MS[ventana];
  return ms ? new Date(Date.now() - ms).toISOString() : null;
}
