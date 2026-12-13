#!/usr/bin/env bash
# Abre el diagrama de arquitectura de NEMOTEL con el botón «Code Analysis».
#
#   architecture/analizar.sh
#
# Arranca un servidor local de Archify, imprime una dirección (http://127.0.0.1:<puerto>) y se queda
# esperando: ábrela en el navegador y pulsa «Code Analysis» para analizar el código Python del
# backend (módulos, dependencias, complejidad). Ctrl+C para parar.
#
# Requisitos: Node.js y la herramienta Archify (por defecto, ~/.claude/skills/archify; otra ruta con
# ARCHIFY_DIR=/ruta/a/archify). El análisis usa el código de la rama que tengas activa y el
# diagrama describe el proyecto completo de la rama proyecto-unificado (siete módulos, núcleo
# común y scripts/lab.sh). El análisis ya hecho está guardado en architecture/nemotel-analisis.html.
#
# Los diagramas guardados (architecture/nemotel-*.html) se abren con doble clic y no necesitan esto: solo
# el botón de análisis necesita un servidor. La navegación a las vistas de detalle de cada módulo
# (Salud, Seguridad UE, Asistente) solo está en las páginas guardadas, no en esta. Lo que genera Archify queda en .archify/
# (ignorado por git).
set -euo pipefail

AQUI="$(cd "$(dirname "$0")" && pwd)"
RAIZ="${NEMOTEL_RAIZ:-$(cd "$AQUI/.." && pwd)}"
ARCHIFY_DIR="${ARCHIFY_DIR:-$HOME/.claude/skills/archify}"
IR="$AQUI/nemotel.architecture.json"

if [ ! -f "$ARCHIFY_DIR/bin/archify.mjs" ]; then
  echo "No encuentro Archify en $ARCHIFY_DIR. Indica su ruta con ARCHIFY_DIR=/ruta/a/archify" >&2
  exit 1
fi
if ! command -v node >/dev/null 2>&1; then
  echo "Falta Node.js (se necesita para ejecutar Archify)." >&2
  exit 1
fi
for modulo in salud seguridad_ue asistente laboratorio logs; do
  if [ ! -d "$RAIZ/backend/app/modules/$modulo" ]; then
    echo "Falta el módulo «$modulo» en la rama actual." >&2
    echo "El diagrama describe el proyecto completo: fusiona antes main, salud y feat/asistente." >&2
    exit 1
  fi
done

mkdir -p "$RAIZ/.archify"
TEMP="$RAIZ/.archify/nemotel.architecture.analisis.json"

# El JSON guardado cita líneas concretas de un commit de integración. Para analizar el código que
# tienes ahora, se genera una copia temporal que apunta al commit actual y conserva solo las rutas
# de los ficheros (el mapa componente → módulo); las líneas citadas no se vuelven a comprobar.
python3 - "$IR" "$TEMP" "$(git -C "$RAIZ" rev-parse HEAD)" <<'PY'
import json, sys
origen, destino, revision = sys.argv[1:4]
ir = json.load(open(origen, encoding="utf-8"))
ir["meta"]["repository"] = {
    "url": ir["meta"]["repository"]["url"],
    "link_mode": "local-only",
    "revision": revision,
}
for componente in ir["components"]:
    vistas, rutas = set(), []
    for fuente in componente.get("sources", []):
        if fuente["path"] not in vistas:
            vistas.add(fuente["path"])
            rutas.append({"path": fuente["path"]})
    if rutas:
        componente["sources"] = rutas
    else:
        componente.pop("sources", None)  # p. ej. el operador: no cita código y una lista vacía no es válida
    # El servidor del análisis solo sirve su propia página: los enlaces a las vistas de detalle darían 404
    componente.pop("href", None)
json.dump(ir, open(destino, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
PY

echo "→ Análisis de $RAIZ (adaptador Python). Ctrl+C para parar."
exec node "$ARCHIFY_DIR/bin/archify.mjs" start "$RAIZ" \
  --ir "$TEMP" --quality showcase --language py --out "$RAIZ/.archify/analisis"
