#!/usr/bin/env bash
# Evalúa el asistente contra cada nivel del continuo (Cloud, Fog, Edge) con los modelos reales.
#
#   scripts/evaluar_asistente.sh                                 todos los niveles de nemotel.env
#   scripts/evaluar_asistente.sh --niveles edge                  solo Edge
#   scripts/evaluar_asistente.sh --casos estado,bloquear         solo esos casos
#   scripts/evaluar_asistente.sh --salida evaluacion.md          guardar además un informe
#
# Usa datos de ejemplo y un laboratorio simulado: no toca el laboratorio real. Termina con error si
# falla algún caso. Los casos están en backend/app/modules/asistente/evaluacion.py.
set -euo pipefail

RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
if [ ! -x "$RAIZ/backend/.venv/bin/python" ]; then
  echo "Falta el entorno virtual: cd backend && python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt" >&2
  exit 1
fi
cd "$RAIZ/backend"
exec ./.venv/bin/python -m app.modules.asistente.evaluacion "$@"
