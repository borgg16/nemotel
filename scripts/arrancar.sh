#!/usr/bin/env bash
# Arranca NEMOTEL: la pila de monitorización (Docker) y la API con la interfaz.
#
#   scripts/arrancar.sh          datos reales del laboratorio (Prometheus + gNB + core)
#   scripts/arrancar.sh --mock   datos de ejemplo, sin laboratorio ni Docker
#
# El backend corre en el equipo (no en un contenedor) porque lee /proc y habla con docker.
# El laboratorio (core, gNB, UE) se arranca aparte: este script no lo toca.
set -euo pipefail

RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
PUERTO="${NEMOTEL_PORT:-8000}"
FUENTE=real
[ "${1:-}" = "--mock" ] && FUENTE=mock

# La configuración (NEMOTEL_*) va en .env, que carga el propio backend. Sin él, el asistente no tiene
# ningún nivel de Ollama configurado (el resto funciona con los valores por defecto).
if [ ! -f "$RAIZ/.env" ]; then
  echo "Aviso: no hay .env. Créalo a partir de la plantilla: cp .env.example .env" >&2
fi

if [ ! -x "$RAIZ/backend/.venv/bin/uvicorn" ]; then
  echo "Falta el entorno virtual. Créalo con:" >&2
  echo "  cd backend && python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt" >&2
  exit 1
fi

if [ "$FUENTE" = real ]; then
  echo "→ Levantando la pila de monitorización (Prometheus, node-exporter, process-exporter)…"
  docker compose -f "$RAIZ/deploy/compose.monitoring.yml" up -d
else
  echo "→ Modo ejemplo: no se usa Docker ni el laboratorio."
fi

echo "→ API y consola en http://localhost:$PUERTO  (fuente: $FUENTE). Ctrl+C para parar."
cd "$RAIZ/backend"
NEMOTEL_SOURCE="$FUENTE" exec ./.venv/bin/uvicorn app.main:app --port "$PUERTO"
