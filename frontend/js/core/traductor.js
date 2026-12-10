// Traductor de la página: con un idioma distinto del español, traduce los textos y los atributos visibles
// (title, aria-label, placeholder, alt) en cuanto aparecen, con el diccionario del idioma (core/i18n.js).
//
// Cómo busca cada texto (sin los espacios de los extremos):
//   1. tal cual en el diccionario;
//   2. si lleva « · » o «; », cada parte por separado («Riesgo 85 · Sospechoso» → «Risk 85 · Suspicious»);
//   3. con los textos con partes variables del diccionario («Riesgo {n}»), cuyas partes también se traducen.
// Lo que no encuentra se queda en español.
//
// No traduce los logs, los paquetes, el contenido de las evidencias ni lo que escribe el asistente (son datos),
// ni nada dentro de un elemento con el atributo data-sin-traducir.

import { diccionario, idioma } from "./i18n.js";

const NO_TRADUCIR = new Set(["PRE", "CODE", "KBD", "TEXTAREA", "SCRIPT", "STYLE", "INPUT", "SELECT"]);
const ZONAS_DE_DATOS = "[data-sin-traducir], .lg-msg, .lg-pre, .lg-ses__lineas, .ev__pre, .ev__donde, .as-md, .as-msg__texto";
const ATRIBUTOS = ["title", "aria-label", "placeholder", "alt"];
const SEPARADORES = [" · ", "; "];

let exactos = {};
let patrones = []; // [{ re, nombres, traduccion }]

function preparar(dicc) {
  exactos = dicc;
  patrones = Object.entries(dicc)
    .filter(([es]) => /\{\w+\}/.test(es))
    .map(([es, traduccion]) => {
      const nombres = [];
      const partes = es.split(/(\{\w+\})/).map((p) => {
        const m = p.match(/^\{(\w+)\}$/);
        if (!m) return p.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
        nombres.push(m[1]);
        return "(.+?)";
      });
      return { re: new RegExp(`^${partes.join("")}$`, "s"), nombres, traduccion };
    })
    // los más largos (más concretos) primero
    .sort((a, b) => b.re.source.length - a.re.source.length);
}

export function traducir(texto, profundidad = 0) {
  if (!texto || profundidad > 3) return texto;
  if (Object.hasOwn(exactos, texto)) return exactos[texto];
  for (const sep of SEPARADORES) {
    if (!texto.includes(sep)) continue;
    const partes = texto.split(sep);
    const traducidas = partes.map((p) => traducir(p, profundidad + 1));
    if (traducidas.some((p, i) => p !== partes[i])) return traducidas.join(sep);
  }
  for (const { re, nombres, traduccion } of patrones) {
    const m = texto.match(re);
    if (!m) continue;
    // cada parte variable se traduce también (sin sus espacios de los extremos, que se conservan)
    const valores = Object.fromEntries(nombres.map((n, i) => [n, m[i + 1].replace(m[i + 1].trim(), traducir(m[i + 1].trim(), profundidad + 1))]));
    return traduccion.replace(/\{(\w+)\}/g, (todo, n) => (n in valores ? valores[n] : todo));
  }
  return texto;
}

function traducirNodoTexto(nodo) {
  const original = nodo.nodeValue;
  const limpio = original.trim();
  if (!limpio || !/[A-Za-zÁÉÍÓÚáéíóúÑñ¿¡]/.test(limpio)) return;
  const traducido = traducir(limpio);
  if (traducido !== limpio) nodo.nodeValue = original.replace(limpio, traducido);
}

function traducirAtributos(el) {
  for (const a of ATRIBUTOS) {
    const valor = el.getAttribute?.(a);
    if (!valor) continue;
    const traducido = traducir(valor.trim());
    if (traducido !== valor.trim()) el.setAttribute(a, traducido);
  }
}

const excluido = (el) => !el || NO_TRADUCIR.has(el.tagName) || Boolean(el.closest?.(ZONAS_DE_DATOS));

function recorrer(raiz) {
  if (raiz.nodeType === Node.TEXT_NODE) {
    if (!excluido(raiz.parentElement)) traducirNodoTexto(raiz);
    return;
  }
  if (raiz.nodeType !== Node.ELEMENT_NODE || excluido(raiz)) return;
  traducirAtributos(raiz);
  const caminante = document.createTreeWalker(raiz, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
    acceptNode: (n) => {
      if (n.nodeType === Node.ELEMENT_NODE) return excluido(n) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT;
      return NodeFilter.FILTER_ACCEPT;
    },
  });
  for (let n = caminante.nextNode(); n; n = caminante.nextNode()) {
    if (n.nodeType === Node.TEXT_NODE) traducirNodoTexto(n);
    else traducirAtributos(n);
  }
}

/** Empieza a traducir la página si el idioma no es el español. Se llama una vez, al arrancar. */
export function iniciarTraductor(raiz = document.body) {
  if (idioma() === "es") return;
  preparar(diccionario());
  document.title = traducir(document.title);
  recorrer(raiz);
  new MutationObserver((cambios) => {
    for (const c of cambios) {
      if (c.type === "characterData") {
        if (!excluido(c.target.parentElement)) traducirNodoTexto(c.target);
      } else if (c.type === "attributes") {
        if (!excluido(c.target)) traducirAtributos(c.target);
      } else {
        c.addedNodes.forEach(recorrer);
      }
    }
  }).observe(raiz, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATRIBUTOS });
  // El título de la pestaña lo cambia main.js al navegar
  new MutationObserver(() => {
    const traducido = traducir(document.title);
    if (traducido !== document.title) document.title = traducido;
  }).observe(document.querySelector("title"), { childList: true, characterData: true, subtree: true });
}
