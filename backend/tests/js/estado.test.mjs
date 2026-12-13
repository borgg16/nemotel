// Pruebas de la vigencia de la tarjeta de estado (frontend/js/modules/asistente/estado.js).
// Se ejecutan con gjs desde tests/test_asistente_markdown.py.
import { mismoEstado } from "../../../frontend/js/modules/asistente/estado.js";

let fallos = 0;
const igual = (nombre, a, b) => {
  if (a === b) print("ok " + nombre);
  else { fallos++; print(`FALLA ${nombre}: ${a} !== ${b}`); }
};

const resumen = {
  estado: "critical",
  titular: "Proceso gnb: Detenido",
  elementos: [{ id: "gnb", estado: "critical" }, { id: "core", estado: "critical" }, { id: "host", estado: "ok" }],
};
const overview = (global, gnb, core = "critical", host = "ok", titular = "Proceso gnb: Detenido") => ({
  global_status: { state: global, headline: titular },
  cards: [{ id: "gnb", state: gnb }, { id: "core", state: core }, { id: "host", state: host }],
});

igual("mismo estado", mismoEstado(resumen, overview("critical", "critical")), true);
igual("el motivo con otras cifras no cuenta", mismoEstado(resumen, overview("critical", "critical", "critical", "ok", "otro texto")), true);
igual("cambia el estado global", mismoEstado(resumen, overview("warning", "critical")), false);
igual("cambia un elemento", mismoEstado(resumen, overview("critical", "ok")), false);
igual("falta un elemento", mismoEstado(resumen, { global_status: { state: "critical" }, cards: [] }), false);

print(fallos ? `${fallos} FALLOS` : "TODO OK");
if (fallos) imports.system.exit(1);
