// Utilidades para construir el DOM sin innerHTML: todo texto entra como texto,
// así que ningún dato de la API puede inyectar HTML.

const SVG_NS = "http://www.w3.org/2000/svg";

/**
 * Crea un elemento HTML.
 *   h("button", { class: "btn", onClick: fn }, icono, "Texto")
 * Props especiales: class, text, dataset (objeto), onXxx (eventos).
 * `true` pone el atributo vacío; `false` y null se ignoran.
 */
export function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props ?? {})) {
    if (value == null || value === false) continue;
    if (key === "class") el.className = value;
    else if (key === "text") el.textContent = value;
    else if (key === "dataset") Object.assign(el.dataset, value);
    else if (key.startsWith("on") && typeof value === "function") {
      el.addEventListener(key.slice(2).toLowerCase(), value);
    } else if (value === true) el.setAttribute(key, "");
    else el.setAttribute(key, String(value));
  }
  return append(el, children);
}

/** Añade hijos (nodos o texto); aplana arrays y descarta null/false. */
export function append(el, children) {
  for (const child of children.flat(Infinity)) {
    if (child == null || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}

/** Vacía un elemento. */
export function clear(el) {
  el.replaceChildren();
  return el;
}

/** Vacía un elemento e inserta hijos descartando null/undefined/false (evita nodos «null»). */
export function poner(el, ...children) {
  return append(clear(el), children);
}

/** Crea un elemento SVG. */
export function svgEl(tag, attrs = {}, ...children) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value != null) el.setAttribute(key, String(value));
  }
  return append(el, children);
}
