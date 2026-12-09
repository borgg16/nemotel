// Markdown del asistente → DOM, sin innerHTML.
//
// Los modelos responden en Markdown (negritas, listas, tablas…). Aquí se interpreta un subconjunto
// y se construye el DOM con h(): todo el texto entra como nodos de texto, así que el modelo no puede
// inyectar HTML aunque lo escriba (salvo <br>, que se convierte en un salto de línea).
//
// Dos pasos, para poder probar el primero sin navegador:
//   bloques(texto) y enLinea(texto) → estructura de datos (funciones puras)
//   markdown(texto)                 → DocumentFragment
//
// Admite: párrafos, # títulos, listas (- * + y 1.) con un nivel de anidamiento, tablas con |,
// bloques ``` y en línea: **negrita**, __negrita__, *cursiva*, _cursiva_, `código`, [texto](url), <br>.
// Un _ dentro de una palabra (parar_gnb) no es cursiva. Lo que no se cierra (por ejemplo, mientras
// llega el streaming) se queda como texto tal cual.

import { h } from "../../core/dom.js";

// --- En línea -------------------------------------------------------------------------------------

const EN_LINEA = new RegExp(
  [
    "(`+)([^`]|[^`][\\s\\S]*?[^`])\\1(?!`)", // 1-2 código
    "\\*\\*(?=\\S)([\\s\\S]*?\\S)\\*\\*", // 3 negrita
    "(?<![\\w_])__(?=\\S)([\\s\\S]*?\\S)__(?![\\w_])", // 4 negrita
    "(?<![\\w*])\\*(?=[^\\s*])([^*\\n]*?[^\\s*])\\*(?![\\w*])", // 5 cursiva
    "(?<![\\w_])_(?=[^\\s_])([^_\\n]*?[^\\s_])_(?![\\w_])", // 6 cursiva
    "<br\\s*\\/?>", // salto de línea
    "\\[([^\\]\\n]+)\\]\\(([^)\\s]+)\\)", // 7-8 enlace
  ].join("|"),
  "gi",
);

/** Texto en línea → [{ tipo: "texto"|"negrita"|"cursiva"|"codigo"|"br"|"enlace", … }] */
export function enLinea(texto) {
  const salida = [];
  const patron = new RegExp(EN_LINEA.source, EN_LINEA.flags); // propio: la función es recursiva
  let ultimo = 0;
  let m;
  while ((m = patron.exec(texto))) {
    if (m.index > ultimo) salida.push({ tipo: "texto", texto: texto.slice(ultimo, m.index) });
    if (m[1]) salida.push({ tipo: "codigo", texto: m[2].trim() || m[2] });
    else if (m[3] !== undefined || m[4] !== undefined) salida.push({ tipo: "negrita", hijos: enLinea(m[3] ?? m[4]) });
    else if (m[5] !== undefined || m[6] !== undefined) salida.push({ tipo: "cursiva", hijos: enLinea(m[5] ?? m[6]) });
    else if (m[7] !== undefined) salida.push({ tipo: "enlace", hijos: enLinea(m[7]), url: m[8] });
    else salida.push({ tipo: "br" });
    ultimo = patron.lastIndex;
  }
  if (ultimo < texto.length) salida.push({ tipo: "texto", texto: texto.slice(ultimo) });
  return salida;
}

// --- Bloques ------------------------------------------------------------------------------------

const VALLA = /^\s*(```|~~~)/;
const TITULO = /^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$/;
const SEPARADOR = /^\s{0,3}([-*_])(\s*\1){2,}\s*$/;
const ELEMENTO = /^(\s*)([-*+]|\d{1,3}[.)])\s+(.*)$/;
const FILA = /^\s*\|.*\|\s*$/;
const ALINEACION = /^\s*\|?(\s*:?-{2,}:?\s*\|)+\s*:?-{0,}:?\s*\|?\s*$/;

const celdas = (linea) =>
  linea
    .trim()
    .replace(/^\||\|$/g, "")
    .split(/(?<!\\)\|/)
    .map((c) => c.trim().replace(/\\\|/g, "|"));

/** Texto → [{ tipo: "parrafo"|"titulo"|"lista"|"tabla"|"codigo"|"separador", … }] */
export function bloques(texto) {
  const lineas = String(texto ?? "").replace(/\r\n?/g, "\n").split("\n");
  const salida = [];
  let parrafo = null;
  let lista = null;

  const cerrar = () => {
    parrafo = null;
    lista = null;
  };

  for (let i = 0; i < lineas.length; i++) {
    const linea = lineas[i];

    if (VALLA.test(linea)) {
      cerrar();
      const valla = linea.trim().slice(0, 3);
      const codigo = [];
      while (++i < lineas.length && !lineas[i].trim().startsWith(valla)) codigo.push(lineas[i]);
      salida.push({ tipo: "codigo", texto: codigo.join("\n") });
      continue;
    }

    if (!linea.trim()) {
      parrafo = null;
      // Una línea en blanco entre elementos no corta la lista (los modelos la ponen a menudo)
      if (lista && !ELEMENTO.test(lineas[i + 1] ?? "") && !/^\s{2,}\S/.test(lineas[i + 1] ?? "")) lista = null;
      continue;
    }

    if (FILA.test(linea) && ALINEACION.test(lineas[i + 1] ?? "")) {
      cerrar();
      const tabla = { tipo: "tabla", cabecera: celdas(linea), filas: [] };
      i++; // la línea de alineación
      while (i + 1 < lineas.length && FILA.test(lineas[i + 1])) tabla.filas.push(celdas(lineas[++i]));
      salida.push(tabla);
      continue;
    }

    const titulo = linea.match(TITULO);
    if (titulo) {
      cerrar();
      salida.push({ tipo: "titulo", nivel: titulo[1].length, texto: titulo[2] });
      continue;
    }

    if (SEPARADOR.test(linea)) {
      cerrar();
      salida.push({ tipo: "separador" });
      continue;
    }

    const elemento = linea.match(ELEMENTO);
    if (elemento) {
      parrafo = null;
      const sangria = elemento[1].replace(/\t/g, "    ").length;
      const ordenada = /\d/.test(elemento[2]);
      const nuevo = { texto: elemento[3], hijos: null };
      if (lista && sangria >= 2 && lista.elementos.length > 0) {
        const padre = lista.elementos.at(-1);
        padre.hijos ??= { tipo: "lista", ordenada, elementos: [] };
        padre.hijos.elementos.push(nuevo);
      } else {
        if (!lista || lista.ordenada !== ordenada) {
          lista = { tipo: "lista", ordenada, elementos: [] };
          salida.push(lista);
        }
        lista.elementos.push(nuevo);
      }
      continue;
    }

    // Línea sangrada tras un elemento: continúa su texto
    if (lista && /^\s{2,}\S/.test(linea)) {
      const ultimo = lista.elementos.at(-1);
      const destino = ultimo.hijos?.elementos.at(-1) ?? ultimo;
      destino.texto += "\n" + linea.trim();
      continue;
    }

    lista = null;
    if (!parrafo) {
      parrafo = { tipo: "parrafo", lineas: [] };
      salida.push(parrafo);
    }
    parrafo.lineas.push(linea.trim());
  }
  return salida;
}

// --- DOM -------------------------------------------------------------------------------------------

function nodosEnLinea(texto) {
  return enLinea(texto).flatMap(function nodo(t) {
    switch (t.tipo) {
      case "negrita":
        return [h("strong", {}, t.hijos.flatMap(nodo))];
      case "cursiva":
        return [h("em", {}, t.hijos.flatMap(nodo))];
      case "codigo":
        return [h("code", { class: "as-md__code" }, t.texto)];
      case "br":
        return [h("br")];
      case "enlace":
        // Solo enlaces web; se abren aparte y sin dar acceso a esta página
        return /^https?:\/\//i.test(t.url)
          ? [h("a", { href: t.url, target: "_blank", rel: "noopener noreferrer" }, t.hijos.flatMap(nodo))]
          : t.hijos.flatMap(nodo);
      default:
        // Los saltos de línea dentro de un párrafo se respetan
        return t.texto.split("\n").flatMap((trozo, i) => (i ? [h("br"), trozo] : [trozo]));
    }
  });
}

function nodoLista(lista) {
  return h(
    lista.ordenada ? "ol" : "ul",
    {},
    lista.elementos.map((e) => h("li", {}, nodosEnLinea(e.texto), e.hijos && nodoLista(e.hijos))),
  );
}

/** Markdown → DocumentFragment listo para añadir. */
export function markdown(texto) {
  const fragmento = document.createDocumentFragment();
  for (const b of bloques(texto)) {
    switch (b.tipo) {
      case "parrafo":
        fragmento.append(h("p", {}, nodosEnLinea(b.lineas.join("\n"))));
        break;
      case "titulo":
        // Como párrafo destacado: un h1-h6 dentro del chat rompería la estructura de la página
        fragmento.append(h("p", { class: `as-md__titulo as-md__titulo--${Math.min(b.nivel, 3)}` }, nodosEnLinea(b.texto)));
        break;
      case "lista":
        fragmento.append(nodoLista(b));
        break;
      case "tabla":
        fragmento.append(
          h(
            "div",
            { class: "table-wrap as-md__tabla" },
            h(
              "table",
              { class: "data" },
              h("thead", {}, h("tr", {}, b.cabecera.map((c) => h("th", { scope: "col" }, nodosEnLinea(c))))),
              h("tbody", {}, b.filas.map((f) => h("tr", {}, b.cabecera.map((_c, i) => h("td", {}, nodosEnLinea(f[i] ?? "")))))),
            ),
          ),
        );
        break;
      case "codigo":
        fragmento.append(h("pre", { class: "as-md__pre" }, h("code", {}, b.texto)));
        break;
      case "separador":
        fragmento.append(h("hr", { class: "as-md__hr" }));
        break;
    }
  }
  return fragmento;
}
