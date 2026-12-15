#!/usr/bin/env bash
# Simula tráfico (iperf3) entre el UE y el equipo, pidiendo la contraseña de sudo.
#
#   scripts/simular.sh <subida|bajada> <udp|tcp> <Mb/s 1-100> <segundos 5-300> [netns del UE]
#
# La consola web lo abre en una terminal del equipo al pulsar «Iniciar simulación», con lo elegido en la
# página; también se puede ejecutar a mano. Así el portal no necesita sudo: solo lo usa este script, para
# entrar en el espacio de red del UE. La contraseña se pide SIEMPRE, como en scripts/lab.sh.
#
# Es un script aparte de lab.sh para que una simulación larga no ocupe el turno del laboratorio.
#
# Se comunica con la API por ficheros de $NEMOTEL_CONTROL_DIR:
#   simulador.json     el progreso y el resultado (esperando_clave, en_curso, ok, error)
#   simulador.salida   lo que escribe iperf3
#   simulador.parar    si aparece, la simulación se detiene (botón «Parar»; no hace falta otra contraseña)
# Cada simulación queda en $LOGS/nemotel_control.log.

set -uo pipefail

uso() {
  echo "Uso: scripts/simular.sh <subida|bajada> <udp|tcp> <Mb/s 1-100> <segundos 5-300> [netns del UE]" >&2
  exit 2
}
DIRECCION="${1:-}"; PROTOCOLO="${2:-}"; MBPS="${3:-}"; SEGUNDOS="${4:-}"
[[ "$DIRECCION" =~ ^(subida|bajada)$ && "$PROTOCOLO" =~ ^(udp|tcp)$ ]] || uso
[[ "$MBPS" =~ ^[1-9][0-9]{0,2}$ && "$SEGUNDOS" =~ ^[1-9][0-9]{0,2}$ ]] || uso
[ "$MBPS" -le 100 ] && [ "$SEGUNDOS" -ge 5 ] && [ "$SEGUNDOS" -le 300 ] || uso

RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
CASA="${HOME:-$(getent passwd "$(id -un)" | cut -d: -f6)}"
# shellcheck source=scripts/nemotel-env.sh
source "$RAIZ/scripts/nemotel-env.sh"

NETNS="${5:-${NEMOTEL_UE_NETNS:-ue1}}"
[[ "$NETNS" =~ ^[A-Za-z0-9_][A-Za-z0-9_-]*$ ]] || uso

primera_ruta() { for r in "$@"; do [ -d "$r" ] && { echo "$r"; return; }; done; echo "$1"; }
LAB="${NEMOTEL_LAB_DIR:-$(primera_ruta "$HOME/arm" "$HOME")}"
LOGS="${NEMOTEL_LAB_LOGS:-$LAB/Logs}"
UE_SUBRED="${NEMOTEL_UE_SUBNET:-10.45.0.0/16}"
CORE_IP="${NEMOTEL_CORE_IP:-10.53.1.2}"
HOST_IP="${NEMOTEL_HOST_IP:-10.53.1.1}"
PUERTO=5202 # el mismo que ajustes.py (puerto_iperf): 5201 queda libre para pruebas a mano

# La misma carpeta de estado que lab.sh: propia, real (no un enlace) y cerrada a otros usuarios
if [ "$(id -u)" = 0 ] && [ -z "${NEMOTEL_CONTROL_DIR:-}" ]; then
  RUN="/run/nemotel-control"
else
  RUN="${NEMOTEL_CONTROL_DIR:-${XDG_RUNTIME_DIR:-/tmp}/nemotel-control-$(id -u)}"
fi
mkdir -p "$RUN" "$LOGS"
if [ -L "$RUN" ] || [ ! -O "$RUN" ]; then
  echo "simular.sh: $RUN no es una carpeta de $(id -un); bórrala o fija NEMOTEL_CONTROL_DIR" >&2
  exit 1
fi
chmod 700 "$RUN"
ESTADO="$RUN/simulador.json"
SALIDA="$RUN/simulador.salida"
SALIDA_SERVIDOR="$RUN/simulador.servidor" # no en $LOGS: ahí puede haber uno de root (portal con sudo)
PARAR="$RUN/simulador.parar"

exec 9> "$RUN/bloqueo_simulador"
if ! flock -n 9; then
  echo "Ya hay una simulación en curso. Espera a que termine o párala desde la página." >&2
  exit 3
fi

if [ "$PROTOCOLO" = udp ]; then
  DESCRIPCION="UDP de $DIRECCION a $MBPS Mb/s durante $SEGUNDOS s"
else
  DESCRIPCION="TCP de $DIRECCION (lo que dé la celda) durante $SEGUNDOS s"
fi
CLIENTE=(ip netns exec "$NETNS" iperf3 -c "$HOST_IP" -p "$PUERTO" -t "$SEGUNDOS")
[ "$PROTOCOLO" = udp ] && CLIENTE+=(-u -b "${MBPS}M")
[ "$DIRECCION" = bajada ] && CLIENTE+=(-R)

json_texto() { printf '%s' "$1" | tr -d '\000-\037' | sed 's/\\/\\\\/g; s/"/\\"/g'; }
INICIO="$(date -u +%FT%TZ)"
escribir_estado() { # <estado> <mensaje>
  local fin=""; [ "$1" = ok ] || [ "$1" = error ] && fin="$(date -u +%FT%TZ)"
  printf '{"estado":"%s","mensaje":"%s","descripcion":"%s","orden":"%s","pid":%s,"usuario":"%s","inicio":"%s","fin":"%s"}\n' \
    "$1" "$(json_texto "$2")" "$DESCRIPCION" "${CLIENTE[*]}" "$$" "$(id -un)" "$INICIO" "$fin" > "$ESTADO.tmp" && mv -f "$ESTADO.tmp" "$ESTADO"
}
auditar() { echo "$(date -u +%FT%TZ) usuario=$(id -un) accion=simular resultado=$1 $2 ($DESCRIPCION)" >> "$LOGS/nemotel_control.log"; }

SERVIDOR=""; VIGILANTE=""
limpiar() {
  [ -z "$VIGILANTE" ] || kill "$VIGILANTE" 2> /dev/null
  [ -z "$SERVIDOR" ] || kill "$SERVIDOR" 2> /dev/null
  rm -f "$PARAR"
}
trap limpiar EXIT
INTERRUMPIDA=0
trap 'INTERRUMPIDA=1' INT # Ctrl+C detiene la simulación, pero deja apuntar cómo acabó

terminar() { # <ok|error> <mensaje>
  escribir_estado "$1" "$2"
  auditar "$1" "$2"
  sudo -k 2> /dev/null # no deja la contraseña guardada
  echo
  if [ "$1" = ok ]; then echo "✔ $2"; else echo "✘ $2"; fi
  local espera=4; [ "$1" = ok ] || espera=20
  [ -t 0 ] && { echo; read -r -t "$espera" -p "Esta ventana se cierra sola; pulsa Intro para cerrarla ya… " _ || true; }
  [ "$1" = ok ]; exit
}

# «Parar» mientras se espera la contraseña: se apunta y se cierra este script (y con él, la terminal)
vigilar_clave() {
  while sleep 0.5; do
    [ -e "$PARAR" ] || continue
    escribir_estado error "Simulación cancelada antes de escribir la contraseña: no se ha hecho nada"
    auditar error "Simulación cancelada antes de escribir la contraseña"
    rm -f "$PARAR"
    kill -TERM "$$"
    exit
  done
}
# «Parar» con la simulación en marcha: al cerrarse el servidor (de este usuario), el cliente termina
vigilar_parada() {
  while sleep 0.5; do
    [ -e "$PARAR" ] && { kill "$SERVIDOR" 2> /dev/null; exit; }
  done
}

rm -f "$PARAR"; : > "$SALIDA"
clear 2> /dev/null || true
echo "════════ NEMOTEL · simulador de tráfico ════════"
echo "$DESCRIPCION"
echo
echo "Introduce tu contraseña de sudo para continuar (Ctrl+C cancela)."
escribir_estado esperando_clave "Esperando la contraseña de sudo en la terminal del equipo…"
sudo -k 2> /dev/null
vigilar_clave 9>&- &
VIGILANTE=$!
sudo -v || terminar error "Contraseña incorrecta o cancelada: no se ha hecho nada"
kill "$VIGILANTE" 2> /dev/null; wait "$VIGILANTE" 2> /dev/null; VIGILANTE=""

command -v iperf3 > /dev/null || terminar error "Falta iperf3 en este equipo: instálalo (p. ej. sudo apt install iperf3)"
sudo ip netns exec "$NETNS" ip -4 -o addr show tun_srsue 2> /dev/null | grep -q 'inet ' ||
  terminar error "El UE no está conectado: inícialo primero (Salud → Control del laboratorio)"
sudo ip route replace "$UE_SUBRED" via "$CORE_IP" || # el equipo responde al UE por el core
  terminar error "No se pudo crear la ruta a los UEs por el core ($CORE_IP)"

iperf3 -s -1 -p "$PUERTO" > "$SALIDA_SERVIDOR" 2>&1 < /dev/null 9>&- &
SERVIDOR=$!
sleep 1
kill -0 "$SERVIDOR" 2> /dev/null || terminar error "No se pudo abrir iperf3 en el puerto $PUERTO: $(tail -n 1 "$SALIDA_SERVIDOR" | cut -c1-150)"
vigilar_parada 9>&- &
VIGILANTE=$!

escribir_estado en_curso "Simulando $DESCRIPCION…"
echo; echo "▶ Simulando… (Ctrl+C o «Parar» en la página la detienen)"
sudo timeout $((SEGUNDOS + 30)) "${CLIENTE[@]}" > "$SALIDA" 2>&1 < /dev/null
CODIGO=$?

if [ -e "$PARAR" ] || [ "$INTERRUMPIDA" = 1 ]; then
  terminar ok "Simulación detenida por el operador"
elif [ "$CODIGO" != 0 ]; then
  terminar error "Simulación interrumpida: $(tail -n 1 "$SALIDA" | cut -c1-150)"
fi
LINEA="$(grep -m1 receiver "$SALIDA")"
CAUDAL="$(grep -oE '[0-9.]+ [KMG]?bits/sec' <<< "$LINEA")"
PERDIDA="$(grep -oE '\([0-9.e+]+%\)' <<< "$LINEA" | tr -d '()')"
terminar ok "Simulación terminada: ${CAUDAL:-sin resultado}${PERDIDA:+, pérdida $PERDIDA}"
