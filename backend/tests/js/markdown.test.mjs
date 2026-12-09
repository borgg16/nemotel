// Pruebas del analizador Markdown del asistente (frontend/js/modules/asistente/markdown.js).
// Se ejecutan con gjs (motor JavaScript de GNOME, sin DOM) desde tests/test_asistente_markdown.py.
import { bloques, enLinea } from "../../../frontend/js/modules/asistente/markdown.js";
const p = (x) => print(JSON.stringify(x));
let fallos = 0;
const igual = (nombre, a, b) => { const ok = JSON.stringify(a) === JSON.stringify(b); if (!ok) { fallos++; print("FALLA " + nombre); p(a); p(b); } else print("ok " + nombre); };
const T = (t) => ({ tipo: "texto", texto: t });
igual("negrita", enLinea("El **ue-4603** – riesgo"), [T("El "), { tipo: "negrita", hijos: [T("ue-4603")] }, T(" – riesgo")]);
igual("snake_case no es cursiva", enLinea("usa parar_gnb y estado_laboratorio"), [T("usa parar_gnb y estado_laboratorio")]);
igual("cursiva", enLinea("es *crítico* y _serio_"), [T("es "), { tipo: "cursiva", hijos: [T("crítico")] }, T(" y "), { tipo: "cursiva", hijos: [T("serio")] }]);
igual("codigo", enLinea("con `NEMOTEL_SOURCE=real`"), [T("con "), { tipo: "codigo", texto: "NEMOTEL_SOURCE=real" }]);
igual("negrita sin cerrar (streaming)", enLinea("El **ue-46"), [T("El **ue-46")]);
igual("br", enLinea("a<br>b<BR/>c"), [T("a"), { tipo: "br" }, T("b"), { tipo: "br" }, T("c")]);
igual("html no se interpreta", enLinea("<img src=x onerror=alert(1)>"), [T("<img src=x onerror=alert(1)>")]);
igual("producto 2 * 3 * 4", enLinea("2 * 3 * 4"), [T("2 * 3 * 4")]);
igual("enlace", enLinea("[docs](https://x.org)"), [{ tipo: "enlace", hijos: [T("docs")], url: "https://x.org" }]);

const qwen = `Sí, hay **2 UEs sospechosos**:

1.  **ue-4603** (riesgo crítico):
    *   **Motivo:** Fallos de registro.
    *   **Detalles:** 9 intentos.

2.  **ue-4601** (riesgo alto):
    *   **Motivo:** Exceso de subida.

---
### Tabla

| UE | Riesgo |
|---|---|
| **ue-4603** | 90<br>crítico |
| ue-4601 | 60 |

\`\`\`bash
ollama pull qwen3.5:9b
\`\`\`
Fin
con salto`;
const b = bloques(qwen);
igual("tipos", b.map((x) => x.tipo), ["parrafo", "lista", "separador", "titulo", "tabla", "codigo", "parrafo"]);
igual("lista anidada", b[1].elementos.map((e) => [e.texto, e.hijos?.elementos.map((h) => h.texto)]), [["**ue-4603** (riesgo crítico):", ["**Motivo:** Fallos de registro.", "**Detalles:** 9 intentos."]], ["**ue-4601** (riesgo alto):", ["**Motivo:** Exceso de subida."]]]);
igual("ordenada", b[1].ordenada, true);
igual("tabla", [b[4].cabecera, b[4].filas], [["UE", "Riesgo"], [["**ue-4603**", "90<br>crítico"], ["ue-4601", "60"]]]);
igual("codigo", b[5].texto, "ollama pull qwen3.5:9b");
igual("parrafo multilinea", b[6].lineas, ["Fin", "con salto"]);
igual("codigo sin cerrar", bloques("```\nabc").map((x) => x.tipo), ["codigo"]);
igual("lista simple", bloques("- a\n- b\n\nTexto").map((x) => x.tipo), ["lista", "parrafo"]);
igual("tabla a medias", bloques("| a | b |").map((x) => x.tipo), ["parrafo"]);
igual("vacio", bloques(""), []);
print(fallos ? `${fallos} FALLOS` : "TODO OK");
if (fallos) imports.system.exit(1);
