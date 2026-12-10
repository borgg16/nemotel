// Idiomas de la interfaz. Los textos se escriben en español, como siempre, y cada idioma tiene un
// diccionario «texto en español → texto traducido» (frontend/js/i18n/en.js). Así:
//
//   - Los módulos no cambian: el traductor (core/traductor.js) traduce lo que pintan, también los textos
//     que llegan de la API (reglas, motivos, avisos…), en cuanto aparecen en la página.
//   - En código nuevo también se puede pedir el texto directamente: t("Riesgo {n}", { n: 85 }).
//   - Un texto con partes variables se escribe con {nombre}: «Riesgo {n}» → «Risk {n}».
//   - Para añadir un texto: una línea en cada diccionario. Para añadir un idioma: copiar en.js como fr.js,
//     traducirlo y añadir una línea a IDIOMAS. Lo que falta en un diccionario se ve en español.
//
// El idioma se guarda en el navegador (nemotel.idioma); cambiarlo recarga la página.

import en from "../i18n/en.js";

export const IDIOMAS = [
  { id: "es", nombre: "Español", corto: "ES", locale: "es-ES", textos: {} }, // el idioma de los textos
  { id: "en", nombre: "English", corto: "EN", locale: "en-GB", textos: en },
];

const CLAVE = "nemotel.idioma";
const POR_DEFECTO = "es";

function inicial() {
  try {
    const guardado = localStorage.getItem(CLAVE);
    if (IDIOMAS.some((i) => i.id === guardado)) return guardado;
  } catch {
    // sin almacenamiento: el de por defecto
  }
  return POR_DEFECTO;
}

let actual = IDIOMAS.find((i) => i.id === inicial()) ?? IDIOMAS[0];
document.documentElement.lang = actual.id;

export const idioma = () => actual.id;
export const locale = () => actual.locale;
export const diccionario = () => actual.textos;

const rellenar = (texto, valores) =>
  valores ? texto.replace(/\{(\w+)\}/g, (todo, nombre) => (nombre in valores ? String(valores[nombre]) : todo)) : texto;

/** El texto en el idioma elegido (o en español si no está traducido), con sus valores. */
export function t(texto, valores) {
  return rellenar(actual.textos[texto] ?? texto, valores);
}

/** Guarda el idioma y recarga la página (con la misma pestaña abierta). */
export function cambiarIdioma(id) {
  if (!IDIOMAS.some((i) => i.id === id) || id === actual.id) return;
  try {
    localStorage.setItem(CLAVE, id);
  } catch {
    return; // sin almacenamiento no se puede recordar: se queda como está
  }
  location.reload();
}

/** El siguiente idioma de la lista (el botón de la cabecera alterna entre ellos). */
export function siguienteIdioma() {
  return IDIOMAS[(IDIOMAS.indexOf(actual) + 1) % IDIOMAS.length];
}
