// Token de las acciones con efecto (riesgo R7, T36). El portal escribe al arrancar un enlace como
// http://127.0.0.1:8000/#token=…: al abrirlo, capturarToken() lo guarda en este navegador y lo quita
// de la barra de direcciones. Las acciones (Seguridad UE, Asistente) lo envían con cabecerasAccion().
// Otro programa del equipo puede enviar X-Nemotel, pero no conoce el token.

const CLAVE = "nemotel.token";
let token = null;

/** Lee #token=… de la dirección (al cargar la página, antes de enrutar) y lo guarda. */
export function capturarToken() {
  const m = location.hash.match(/^#token=([A-Za-z0-9_-]{16,})$/);
  if (!m) return;
  token = m[1];
  try {
    localStorage.setItem(CLAVE, token);
  } catch {
    // sin almacenamiento (modo privado estricto): vale mientras la página siga abierta
  }
  history.replaceState(null, "", location.pathname + location.search);
}

function guardado() {
  if (token) return token;
  try {
    return localStorage.getItem(CLAVE);
  } catch {
    return null;
  }
}

/** Devuelve true si este navegador tiene guardado un token de acciones. */
export function tieneToken() {
  return Boolean(guardado());
}

/** Cabeceras de una petición con efecto: X-Nemotel y, si lo hay, el token. */
export function cabecerasAccion(extra = {}) {
  const t = guardado();
  return { ...extra, "X-Nemotel": "1", ...(t ? { "X-Nemotel-Token": t } : {}) };
}
