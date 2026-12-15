#!/usr/bin/env bash
# Arranca NEMOTEL: la pila de monitorización (Docker) y la API con la interfaz.
#
#   scripts/arrancar.sh          datos reales del laboratorio (Prometheus + gNB + core)
#   scripts/arrancar.sh --mock   datos de ejemplo, sin laboratorio ni Docker
#   sudo scripts/arrancar.sh     datos reales y, con NEMOTEL_SEGURIDAD_CONTROL=1, control del laboratorio
#
# La configuración sale de nemotel.env (copia de nemotel.env.example): se busca en $NEMOTEL_ENV, en
# la raíz del repositorio y en ~/.config/nemotel/nemotel.env. Una variable ya definida al lanzar el
# script gana a la del fichero. Lo mismo vale en una instalación nativa y en una máquina virtual.
#
# El backend corre en el equipo (no en un contenedor) porque lee /proc y habla con docker.
# El laboratorio (core, gNB, UE) se arranca aparte (lab.sh o el propio portal): este script no lo toca.
set -euo pipefail

RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
USUARIO="${NEMOTEL_USER:-${SUDO_USER:-${USER:-$(id -un)}}}"
CASA="$(getent passwd "$USUARIO" | cut -d: -f6 || true)"
CASA="${CASA:-$HOME}"

# nemotel.env (ver scripts/nemotel-env.sh): el mismo cargador que usa scripts/lab.sh
# shellcheck source=scripts/nemotel-env.sh
source "$RAIZ/scripts/nemotel-env.sh"

PUERTO="${NEMOTEL_PORT:-8000}"
FUENTE="${NEMOTEL_SOURCE:-real}"
[ "${1:-}" = "--mock" ] && FUENTE=mock

if [ -n "${NEMOTEL_ENV_FILE:-}" ]; then
  echo "→ Configuración: $NEMOTEL_ENV_FILE"
else
  echo "→ Sin nemotel.env: se usan los valores por defecto y lo que se encuentre en $CASA."
  echo "  Para cambiar rutas, usuario o ejecutables: cp $RAIZ/nemotel.env.example $RAIZ/nemotel.env"
fi

if [ ! -x "$RAIZ/backend/.venv/bin/uvicorn" ]; then
  echo "Falta el entorno virtual. Créalo con:" >&2
  echo "  cd $RAIZ/backend && python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt" >&2
  exit 1
fi

if [ "${NEMOTEL_SEGURIDAD_CONTROL:-0}" = 1 ] && [ "$(id -u)" -ne 0 ]; then
  echo "→ Aviso: NEMOTEL_SEGURIDAD_CONTROL=1 necesita el portal con sudo (sudo $0). Sin él no se puede limitar ni bloquear un UE." >&2
fi

if [ "$FUENTE" = real ]; then
  echo "→ Levantando la pila de monitorización (Prometheus, node-exporter, process-exporter)…"
  docker compose -f "$RAIZ/deploy/compose.monitoring.yml" up -d
else
  echo "→ Modo ejemplo: no se usa Docker ni el laboratorio."
fi

echo "→ API y consola en http://127.0.0.1:$PUERTO  (fuente: $FUENTE). Ctrl+C para parar."
cd "$RAIZ/backend"
NEMOTEL_SOURCE="$FUENTE" exec ./.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port "$PUERTO"
