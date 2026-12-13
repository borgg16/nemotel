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
const SANGRADA = /^\s{2,}\S/;

/** Analizador de bloques: recorre las líneas y cada tipo de bloque tiene su manejador. */
class Lector {
  constructor(lineas) {
    this.lineas = lineas;
    this.i = 0;
    this.salida = [];
    this.parrafo = null;
    this.lista = null;
  }

  siguiente() {
    return this.lineas[this.i + 1] ?? "";
  }

  cerrar() {
    this.parrafo = null;
    this.lista = null;
  }

  /** Un bloque que corta cualquier párrafo o lista abiertos. */
  bloque(nodo) {
    this.cerrar();
    this.salida.push(nodo);
    return true;
  }

  valla(linea) {
    if (!VALLA.test(linea)) return false;
    const valla = linea.trim().slice(0, 3);
    const codigo = [];
    while (++this.i < this.lineas.length && !this.lineas[this.i].trim().startsWith(valla)) codigo.push(this.lineas[this.i]);
    return this.bloque({ tipo: "codigo", texto: codigo.join("\n") });
  }

  blanco(linea) {
    if (linea.trim()) return false;
    this.parrafo = null;
    // Una línea en blanco entre elementos no corta la lista (los modelos la ponen a menudo)
    const sigue = ELEMENTO.test(this.siguiente()) || SANGRADA.test(this.siguiente());
    if (this.lista && !sigue) this.lista = null;
    return true;
  }

  tabla(linea) {
    if (!FILA.test(linea) || !ALINEACION.test(this.siguiente())) return false;
    const tabla = { tipo: "tabla", cabecera: celdas(linea), filas: [] };
    this.i++; // la línea de alineación
    while (this.i + 1 < this.lineas.length && FILA.test(this.lineas[this.i + 1])) tabla.filas.push(celdas(this.lineas[++this.i]));
    return this.bloque(tabla);
  }

  titulo(linea) {
    const titulo = linea.match(TITULO);
    return !!titulo && this.bloque({ tipo: "titulo", nivel: titulo[1].length, texto: titulo[2] });
  }

  separador(linea) {
    return SEPARADOR.test(linea) && this.bloque({ tipo: "separador" });
  }

  elemento(linea) {
    const elemento = linea.match(ELEMENTO);
    if (!elemento) return false;
    this.parrafo = null;
    const sangria = elemento[1].replace(/\t/g, "    ").length;
    const ordenada = /\d/.test(elemento[2]);
    const nuevo = { texto: elemento[3], hijos: null };
    if (this.lista && sangria >= 2 && this.lista.elementos.length > 0) {
      const padre = this.lista.elementos.at(-1);
      padre.hijos ??= { tipo: "lista", ordenada, elementos: [] };
      padre.hijos.elementos.push(nuevo);
      return true;
    }
    if (!this.lista || this.lista.ordenada !== ordenada) {
      this.lista = { tipo: "lista", ordenada, elementos: [] };
      this.salida.push(this.lista);
    }
    this.lista.elementos.push(nuevo);
    return true;
  }

  /** Línea sangrada tras un elemento: continúa su texto. */
  continuacion(linea) {
    if (!this.lista || !SANGRADA.test(linea)) return false;
    const ultimo = this.lista.elementos.at(-1);
    const destino = ultimo.hijos?.elementos.at(-1) ?? ultimo;
    destino.texto += "\n" + linea.trim();
    return true;
  }

  enParrafo(linea) {
    this.lista = null;
    if (!this.parrafo) {
      this.parrafo = { tipo: "parrafo", lineas: [] };
      this.salida.push(this.parrafo);
    }
    this.parrafo.lineas.push(linea.trim());
    return true;
  }
}

// Orden en que se prueban los manejadores: el primero que reconoce la línea se la queda
const MANEJADORES = ["valla", "blanco", "tabla", "titulo", "separador", "elemento", "continuacion", "enParrafo"];

export function bloques(texto) {
  const lector = new Lector(String(texto ?? "").replace(/\r\n?/g, "\n").split("\n"));
  for (; lector.i < lector.lineas.length; lector.i++) {
    const linea = lector.lineas[lector.i];
    MANEJADORES.some((nombre) => lector[nombre](linea));
  }
  return lector.salida;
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
