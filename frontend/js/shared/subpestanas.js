// Subpestañas de una pestaña: la pantalla se divide en vistas y solo se ve una cada vez, para no
// enseñar todo de golpe. Cada vista tiene su propia dirección (#<pestaña>/<vista>): funcionan los
// enlaces, el botón «atrás» del navegador y recargar la página.
//
//   const sub = subpestanas({ modulo: "salud", etiqueta: "Secciones de Salud", vistas: [
//     { id: "estado", titulo: "Estado", icono: "activity", contenido: [panelA, panelB] }, …] });
//   raiz.append(sub.nav, ...sub.paneles);
//   sub.mostrar(ctx.sub);                 // al montar, con la vista que pide la dirección
//   return { irA: (vista) => sub.mostrar(vista), … };   // main.js lo llama al cambiar de vista
//
// Accesibilidad (WAI-ARIA, patrón «tabs»): ←/→ pasan a la vista vecina, Inicio y Fin a la primera y
// a la última; solo la pestaña activa entra en el orden de tabulación.

import { h } from "../core/dom.js";
import { icon } from "../core/icons.js";

export function subpestanas({ modulo, etiqueta, vistas, alMostrar }) {
  const ids = vistas.map((v) => v.id);
  let actual = null;

  const marcas = new Map(); // contador o aviso junto al título de una vista («UEs 2»)
  const pestanas = vistas.map((v, i) => {
    const marca = h("span", { class: "subtabs__marca", hidden: true });
    marcas.set(v.id, marca);
    return h(
      "a",
      {
        class: "subtabs__tab",
        role: "tab",
        id: `${modulo}-tab-${v.id}`,
        href: `#${modulo}/${v.id}`,
        "aria-controls": `${modulo}-vista-${v.id}`,
        "aria-selected": "false",
        tabindex: "-1",
        onKeydown: (e) => {
          const destino = {
            ArrowRight: ids[(i + 1) % ids.length],
            ArrowLeft: ids[(i + ids.length - 1) % ids.length],
            Home: ids[0],
            End: ids.at(-1),
          }[e.key];
          if (!destino) return;
          e.preventDefault();
          location.hash = `${modulo}/${destino}`;
          document.getElementById(`${modulo}-tab-${destino}`)?.focus();
        },
      },
      v.icono && icon(v.icono, { size: 16 }),
      h("span", {}, v.titulo),
      marca,
    );
  });

  const paneles = vistas.map((v) =>
    h(
      "div",
      { class: "subtabs__vista", role: "tabpanel", id: `${modulo}-vista-${v.id}`, "aria-labelledby": `${modulo}-tab-${v.id}`, hidden: true },
      v.contenido,
    ),
  );

  const nav = h("nav", { class: "subtabs", "aria-label": etiqueta }, h("div", { class: "subtabs__lista", role: "tablist" }, pestanas));

  /** Enseña la vista `id` (o la primera si no existe) y devuelve la que queda visible. */
  function mostrar(id) {
    const elegida = ids.includes(id) ? id : ids[0];
    // Una subpestaña que no existe (#salud/noexiste) abre la primera y corrige la dirección
    if (id && id !== elegida) history.replaceState(null, "", `#${modulo}/${elegida}${location.hash.includes("?") ? location.hash.slice(location.hash.indexOf("?")) : ""}`);
    if (elegida === actual) return actual;
    const anterior = actual;
    actual = elegida;
    vistas.forEach((v, i) => {
      const activa = v.id === elegida;
      pestanas[i].setAttribute("aria-selected", String(activa));
      pestanas[i].tabIndex = activa ? 0 : -1;
      paneles[i].hidden = !activa;
    });
    alMostrar?.(elegida, anterior);
    // En una pantalla estrecha la lista se desplaza en horizontal: la activa se trae a la vista
    const lista = nav.firstChild;
    if (lista && nav.scrollWidth > nav.clientWidth) {
      const pestana = pestanas[ids.indexOf(elegida)];
      requestAnimationFrame(() => { nav.scrollLeft = pestana.offsetLeft - (nav.clientWidth - pestana.offsetWidth) / 2; });
    }
    return elegida;
  }

  /** Pone (o quita, con null o 0) una marca junto al título de una vista; `estado` colorea la marca. */
  function marcar(id, texto, estado = null) {
    const marca = marcas.get(id);
    if (!marca) return;
    marca.hidden = !texto;
    marca.textContent = texto ? String(texto) : "";
    marca.className = `subtabs__marca${estado ? ` subtabs__marca--${estado}` : ""}`;
  }

  return { nav, paneles, mostrar, marcar, actual: () => actual };
}
