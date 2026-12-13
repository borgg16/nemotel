// Las cuatro tarjetas (gNB, Core, UEs, Host). Cada una dibuja lo que trae overview.cards[i]:
// título, estado, indicadores en baldosas y, si hay, la tendencia con su mini-gráfica.

import { h, clear } from "../../core/dom.js";
import { fmtRate, fmtValue } from "../../core/format.js";
import { badge } from "../../core/status.js";
import { bar } from "../../shared/bar.js";
import { sparkline } from "./sparkline.js";

// Indicador destacado con barra de progreso (y su cifra auxiliar) en cada tarjeta.
// Es la única dependencia de la interfaz con los id del contrato.
const FEATURED = {
  gnb: { id: "ram", extra: "ram_gb" },
};

export function renderCards(el, cards) {
  clear(el);
  for (const card of cards) el.append(entityCard(card));
}

function entityCard(card) {
  const rule = FEATURED[card.id];
  const featured = rule && card.indicators.find((i) => i.id === rule.id);
  const extra = rule && card.indicators.find((i) => i.id === rule.extra);
  const tiles = card.indicators.filter((i) => i !== featured && i !== extra);
  const titleId = `card-${card.id}-titulo`;

  return h(
    "article",
    { class: "entity-card", id: `card-${card.id}`, tabindex: "-1", dataset: { entity: card.id }, "aria-labelledby": titleId },
    h(
      "header",
      { class: "entity-card__head" },
      h("h3", { id: titleId, class: "entity-card__title" }, h("span", { class: "dot", "aria-hidden": "true" }), card.title),
      badge(card.state),
    ),
    card.subtitle && h("p", { class: "entity-card__sub mono" }, card.subtitle),
    featured && featuredBlock(featured, extra),
    tiles.length > 0 && h("div", { class: "tiles" }, tiles.map(tile)),
    card.addresses?.length > 0 && addressList(card.addresses),
    card.trend && trend(card.trend),
  );
}

// T21: IPs y puertos del componente. Una dirección que no se ve lleva su insignia y el motivo.
function addressList(addresses) {
  return h(
    "div",
    { class: "addresses" },
    h("span", { class: "label-caps muted" }, "Direcciones"),
    h(
      "ul",
      { class: "addresses__list" },
      addresses.map((a) =>
        h(
          "li",
          { class: "addresses__row", title: a.detail ?? "" },
          h("span", { class: "addresses__label" }, a.label),
          h("span", { class: `addresses__value mono v-${a.state}` }, a.value),
          a.state !== "ok" && badge(a.state, { compact: true }),
          a.state !== "ok" && a.detail && h("span", { class: "addresses__detail cell-sub" }, a.detail),
        ),
      ),
    ),
  );
}

function featuredBlock(indicator, extra) {
  const text = extra ? `${fmtValue(indicator)} (${fmtValue(extra)})` : fmtValue(indicator);
  return h(
    "div",
    { class: "featured" },
    h(
      "div",
      { class: "featured__row" },
      h("span", { class: "label-caps muted" }, indicator.label),
      h("span", { class: `mono num v-${indicator.state}` }, text),
    ),
    bar({
      value: indicator.value,
      thresholds: indicator.thresholds,
      state: indicator.state,
      label: indicator.label,
    }),
  );
}

function tile(indicator) {
  return h(
    "div",
    { class: "tile" },
    h(
      "div",
      { class: "tile__head" },
      h("span", { class: "label-caps muted" }, indicator.label),
      // un estado que no es "correcto" lleva insignia: el color del valor nunca va solo
      indicator.state !== "ok" && badge(indicator.state, { compact: true }),
    ),
    h("div", { class: `tile__value num v-${indicator.state}` }, fmtValue(indicator)),
  );
}

function trend(series) {
  const values = series.points.map((p) => p.value);
  const traffic = series.unit === "Mb/s";
  const show = (v) => (traffic ? fmtRate(v) : v);
  const description =
    values.length > 0
      ? `${series.title}: de ${show(values[0])} a ${show(values[values.length - 1])}${series.summary ? `, ${series.summary}` : ""}`
      : `${series.title}: sin datos`;
  return h(
    "div",
    { class: "trend" },
    h(
      "div",
      { class: "trend__head" },
      h("span", { class: "label-caps muted" }, series.title),
      series.summary && h("span", { class: "trend__sum mono" }, series.summary),
    ),
    sparkline(series.points, description, { zeroBased: traffic }),
  );
}
