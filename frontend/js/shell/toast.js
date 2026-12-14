// Aviso breve y no intrusivo (se anuncia a lectores de pantalla con aria-live).

import { h } from "../core/dom.js";

let region = null;
let timer = null;
let clearTimer = null;

export function toast(message) {
  if (!region) {
    region = h("div", { class: "toast", role: "status", "aria-live": "polite" });
    document.body.append(region);
  }
  clearTimeout(timer);
  clearTimeout(clearTimer);
  region.textContent = message;
  region.classList.add("toast--show");
  timer = setTimeout(() => {
    region.classList.remove("toast--show");
    clearTimer = setTimeout(() => { if (region) region.textContent = ""; }, 250);
  }, 3500);
}
