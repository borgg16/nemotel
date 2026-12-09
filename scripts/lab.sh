#!/usr/bin/env bash
# Arranca, para o reinicia el laboratorio 5G pidiendo la contraseña de sudo.
#
#   scripts/lab.sh <acción>
#
#   core:   iniciar_core  parar_core  reiniciar_core
#   gNB:    iniciar_gnb   parar_gnb   reiniciar_gnb
#   UE:     iniciar_ue    parar_ue    reiniciar_ue
#   todo:   iniciar_todo  parar_todo  reiniciar_todo      (la arquitectura entera, en el orden correcto)
#
# La consola web lo abre en una terminal del equipo cuando se pulsa un botón de control, y también se
# puede ejecutar a mano. La contraseña se pide SIEMPRE (se borra la que sudo tuviera guardada antes y
# después), así que quien solo tiene acceso a la página no puede parar ni arrancar nada.
#
# El progreso y el resultado se escriben en $NEMOTEL_CONTROL_DIR/estado.json (lo lee la API) y cada
# acción queda en $LOGS/nemotel_control.log.
#
# Orden y esperas: el core va primero; el gNB espera a «gNB started» y a la asociación N2 con el AMF; y con la
# radio virtual ZeroMQ el UE solo se registra contra un gNB recién arrancado, así que iniciar el UE reinicia
# el gNB si ya había tenido un UE conectado.
#
# gnb y srsue corren en una sesión de tmux de root (nemotel-gnb, nemotel-ue): tienen su terminal y siguen
# vivos al cerrarse esta ventana. Para verlos: sudo tmux attach -t nemotel-gnb

set -uo pipefail

ACCION="${1:-}"
case "$ACCION" in
  iniciar_core | parar_core | reiniciar_core | iniciar_gnb | parar_gnb | reiniciar_gnb | \
    iniciar_ue | parar_ue | reiniciar_ue | iniciar_todo | parar_todo | reiniciar_todo) ;;
  *)
    echo "Uso: scripts/lab.sh <iniciar|parar|reiniciar>_<core|gnb|ue|todo>" >&2
    exit 2
    ;;
esac

# --- Configuración (las mismas variables que usa la API) ----------------------------------------------

primera_ruta() { for r in "$@"; do [ -d "$r" ] && { echo "$r"; return; }; done; echo "$1"; }

LAB="${NEMOTEL_LAB_DIR:-$(primera_ruta "$HOME/arm" "$HOME")}"
CFG="${NEMOTEL_LAB_CONFIG:-$LAB/Config}"
LOGS="${NEMOTEL_LAB_LOGS:-$LAB/Logs}"
DOCKER_DIR="${NEMOTEL_OCUDU_DOCKER:-$(primera_ruta "$LAB/ocudu/docker" "$HOME/ocudu/docker" "$HOME/Downloads/ocudu/docker" "$HOME/Descargas/ocudu/docker")}"
CORE="${NEMOTEL_CORE_CONTAINER:-open5gs_5gc}"
GNB_BIN="${NEMOTEL_GNB_BIN:-gnb}"
UE_BIN="${NEMOTEL_SRSUE_BIN:-srsue}"
GNB_CONF="${NEMOTEL_GNB_CONFIG:-$CFG/gnb_zmq.yaml}"
UE_CONF="${NEMOTEL_UE_CONFIG:-$CFG/ue_zmq.conf}"
NETNS="${NEMOTEL_UE_NETNS:-ue1}"
UE_SUBRED="10.45.0.0/16"
CORE_IP="10.53.1.2"
UE_GATEWAY="10.45.1.1"
ESPERA_ARRANQUE="${NEMOTEL_LAB_ESPERA:-90}" # segundos que se espera al gNB y al UE

RUN="${NEMOTEL_CONTROL_DIR:-${XDG_RUNTIME_DIR:-/tmp}/nemotel-control-$(id -u)}"
GNB_PROC="$(basename "$GNB_BIN")"; GNB_PROC="${GNB_PROC:0:15}" # pgrep -x compara 15 caracteres
UE_PROC="$(basename "$UE_BIN")"; UE_PROC="${UE_PROC:0:15}"

mkdir -p "$RUN" "$LOGS"
chmod 700 "$RUN"
ESTADO="$RUN/estado.json"
AUDITORIA="$LOGS/nemotel_control.log"

# --- Estado y registro ----------------------------------------------------------------------------------

json_texto() { printf '%s' "$1" | tr -d '\000-\037' | sed 's/\\/\\\\/g; s/"/\\"/g'; }

INICIO="$(date -u +%FT%TZ)"
escribir_estado() { # <estado> <mensaje>
  local fin=""; [ "$1" = ok ] || [ "$1" = error ] && fin="$(date -u +%FT%TZ)"
  printf '{"accion":"%s","estado":"%s","mensaje":"%s","pid":%s,"usuario":"%s","inicio":"%s","fin":"%s"}\n' \
    "$ACCION" "$1" "$(json_texto "$2")" "$$" "$(id -un)" "$INICIO" "$fin" > "$ESTADO.tmp" && mv -f "$ESTADO.tmp" "$ESTADO"
}

paso() { echo; echo "▶ $*"; escribir_estado en_curso "$*"; }

terminar() { # <ok|error> <mensaje>
  escribir_estado "$1" "$2"
  echo "$(date -u +%FT%TZ) usuario=$(id -un) accion=$ACCION resultado=$1 $2" >> "$AUDITORIA"
  sudo -k 2> /dev/null # no deja la contraseña guardada
  echo
  if [ "$1" = ok ]; then echo "✔ $2"; else echo "✘ $2"; fi
}

die() {
  terminar error "$*"
  [ -t 0 ] && { echo; read -r -t 20 -p "Pulsa Intro para cerrar… " _ || true; }
  exit 1
}

# --- Una acción cada vez ----------------------------------------------------------------------------------

exec 9> "$RUN/bloqueo"
if ! flock -n 9; then
  echo "Ya hay otra acción en curso. Espera a que termine." >&2
  exit 3
fi

# --- Estado del laboratorio (sin privilegios) ------------------------------------------------------------

core_vivo() { [ "$(docker inspect -f '{{.State.Running}}' "$CORE" 2> /dev/null)" = true ]; }
gnb_vivo() { pgrep -x "$GNB_PROC" > /dev/null; }
ue_vivo() { pgrep -x "$UE_PROC" > /dev/null; }
n2_ok() { ss -Sn 2> /dev/null | grep -q 38412; }

esperar() { # <segundos> <orden…>: repite la orden cada segundo hasta que funcione
  local t="$1"; shift
  while [ "$t" -gt 0 ]; do "$@" && return 0; sleep 1; t=$((t - 1)); done
  return 1
}

# --- Piezas ----------------------------------------------------------------------------------------------------

parar_proceso() { # <nombre>: como Ctrl+C; si en 10 s no termina, se fuerza. Nunca Ctrl+Z.
  pgrep -x "$1" > /dev/null || return 0
  sudo pkill -INT -x "$1"
  local i; for i in $(seq 1 20); do pgrep -x "$1" > /dev/null || break; sleep 0.5; done
  pgrep -x "$1" > /dev/null && sudo pkill -KILL -x "$1"
  sleep 1 # deja libres los puertos ZMQ
}

lanzar_en_tmux() { # <sesión> <registro> <orden…>
  local sesion="$1" registro="$2"; shift 2
  local orden; orden="$(printf 'exec stdbuf -oL -eL'; printf ' %q' "$@"; printf ' >> %q 2>&1' "$registro")"
  sudo tmux kill-session -t "$sesion" 2> /dev/null || true
  sudo tmux new-session -d -s "$sesion" "$orden"
}

core_iniciar() {
  paso "Iniciando el core…"
  (cd "$DOCKER_DIR" && docker compose up -d 5gc) || die "No se pudo iniciar el core (docker compose en $DOCKER_DIR)"
  esperar 60 core_vivo || die "El core no arrancó"
  MENSAJE="core iniciado"
}

core_parar() {
  paso "Parando el core…"
  docker stop "$CORE" > /dev/null || die "No se pudo parar el core"
  MENSAJE="core detenido"
}

gnb_iniciar() {
  core_vivo || die "El core no está en marcha: inícialo primero"
  gnb_vivo && { MENSAJE="el gNB ya estaba en marcha"; return; }
  ip -4 -o addr show | grep -qw 10.53.1.1 || die "No existe el puente 10.53.1.1: el core no ha creado su red"
  if grep -q 172.19.1.1 "$GNB_CONF" 2> /dev/null && ! ip -4 -o addr show | grep -qw 172.19.1.1; then
    die "Falta la red de métricas 172.19.1.1: levanta Grafana como en la guía del laboratorio y vuelve a intentarlo"
  fi
  paso "Iniciando el gNB (espera a «gNB started» y a la asociación N2 con el AMF)…"
  local registro="$LOGS/gnb_consola.log" desde
  desde="$(stat -c %s "$registro" 2> /dev/null || echo 0)"
  lanzar_en_tmux nemotel-gnb "$registro" "$GNB_BIN" -c "$GNB_CONF"
  rm -f "$RUN/gnb_usado"; : > "$RUN/gnb_fresco"
  local i; for i in $(seq 1 "$ESPERA_ARRANQUE"); do
    if tail -c +"$((desde + 1))" "$registro" 2> /dev/null | grep -q "gNB started" && n2_ok; then
      sleep 2; MENSAJE="gNB iniciado y conectado al AMF"; return
    fi
    gnb_vivo || die "El gNB se cerró al arrancar (revisa $registro)"
    sleep 1
  done
  die "El gNB no conectó con el AMF en $ESPERA_ARRANQUE s"
}

gnb_parar() {
  ue_vivo && ue_parar
  paso "Parando el gNB…"
  parar_proceso "$GNB_PROC"
  sudo tmux kill-session -t nemotel-gnb 2> /dev/null || true
  rm -f "$RUN/gnb_fresco" "$RUN/gnb_usado"
  MENSAJE="gNB detenido (y el UE, si estaba en marcha)"
}

ue_parar() {
  paso "Parando el UE…"
  parar_proceso "$UE_PROC"
  sudo tmux kill-session -t nemotel-ue 2> /dev/null || true
  MENSAJE="UE detenido"
}

ue_iniciar() {
  core_vivo || die "El core no está en marcha: inícialo primero"
  ue_vivo && ue_parar
  # Con ZMQ el UE solo se registra contra un gNB recién arrancado: si no lo es, se reinicia
  if ! gnb_vivo || [ ! -e "$RUN/gnb_fresco" ] || [ -e "$RUN/gnb_usado" ] || ! n2_ok; then
    gnb_vivo && gnb_parar
    gnb_iniciar
  fi
  paso "Preparando la red del UE…"
  sudo ip netns list | grep -qw "$NETNS" || sudo ip netns add "$NETNS" || die "No se pudo crear el espacio de red $NETNS"
  sudo ip route replace "$UE_SUBRED" via "$CORE_IP" || die "No se pudo crear la ruta a los UEs"
  paso "Iniciando el UE (espera su dirección IP)…"
  lanzar_en_tmux nemotel-ue "$LOGS/ue_consola.log" "$UE_BIN" "$UE_CONF"
  : > "$RUN/gnb_usado"
  local i ip
  for i in $(seq 1 "$ESPERA_ARRANQUE"); do
    ip="$(sudo ip netns exec "$NETNS" ip -4 -o addr show tun_srsue 2> /dev/null | grep -o 'inet [0-9.]*' | cut -d' ' -f2)"
    if [ -n "$ip" ]; then
      sudo ip netns exec "$NETNS" ip route replace default via "$UE_GATEWAY" dev tun_srsue || die "No se pudo crear la ruta por defecto del UE"
      MENSAJE="UE registrado con IP $ip y ruta por defecto creada"; return
    fi
    ue_vivo || die "El UE se cerró (revisa $LOGS/ue_consola.log)"
    sleep 1
  done
  die "El UE no obtuvo IP en $ESPERA_ARRANQUE s"
}

# --- Acciones compuestas --------------------------------------------------------------------------------------

parar_todo() { ue_vivo && ue_parar; gnb_vivo && gnb_parar; core_vivo && core_parar; MENSAJE="laboratorio parado (UE, gNB y core)"; }
iniciar_todo() { core_vivo || core_iniciar; gnb_vivo || gnb_iniciar; ue_vivo || ue_iniciar; MENSAJE="laboratorio en marcha (core, gNB y UE)"; }

# Reiniciar una pieza: se paran antes las que dependen de ella y se vuelven a lanzar las que estaban en marcha
reiniciar_core() {
  local con_gnb=0 con_ue=0
  gnb_vivo && con_gnb=1; ue_vivo && con_ue=1
  ue_vivo && ue_parar; gnb_vivo && gnb_parar; core_vivo && core_parar
  core_iniciar
  [ "$con_gnb" = 1 ] || [ "$con_ue" = 1 ] && gnb_iniciar
  [ "$con_ue" = 1 ] && ue_iniciar
  MENSAJE="core reiniciado$([ "$con_gnb$con_ue" != 00 ] && echo ' y las piezas que dependen de él')"
}
reiniciar_gnb() {
  local con_ue=0; ue_vivo && con_ue=1
  gnb_vivo && gnb_parar
  gnb_iniciar
  [ "$con_ue" = 1 ] && ue_iniciar
  MENSAJE="gNB reiniciado$([ "$con_ue" = 1 ] && echo ' y el UE vuelto a lanzar')"
}
reiniciar_ue() { ue_iniciar; }
reiniciar_todo() { parar_todo; iniciar_todo; MENSAJE="laboratorio reiniciado (core, gNB y UE)"; }

# --- Programa ----------------------------------------------------------------------------------------------------

clear 2> /dev/null || true
echo "════════ NEMOTEL · control del laboratorio ════════"
echo "Acción: ${ACCION//_/ }"
echo "Usuario: $(id -un)"
echo
echo "Introduce tu contraseña de sudo para continuar (Ctrl+C cancela)."
escribir_estado esperando_clave "Esperando la contraseña de sudo en la terminal…"
sudo -k 2> /dev/null
if ! sudo -v; then
  terminar error "Contraseña incorrecta o cancelada: no se ha hecho nada"
  [ -t 0 ] && { echo; read -r -t 10 -p "Pulsa Intro para cerrar… " _ || true; }
  exit 1
fi

MENSAJE=""
case "$ACCION" in
  iniciar_core) core_vivo && MENSAJE="el core ya estaba en marcha" || core_iniciar ;;
  parar_core) core_vivo && { ue_vivo && ue_parar; gnb_vivo && gnb_parar; core_parar; } || MENSAJE="el core ya estaba parado" ;;
  iniciar_gnb) gnb_iniciar ;;
  parar_gnb) gnb_vivo || ue_vivo && gnb_parar || MENSAJE="el gNB ya estaba parado" ;;
  iniciar_ue) ue_iniciar ;;
  parar_ue) ue_vivo && ue_parar || MENSAJE="el UE ya estaba parado" ;;
  *) "$ACCION" ;;
esac

terminar ok "${MENSAJE:-$ACCION terminado}"
[ -t 0 ] && { echo; read -r -t 8 -p "Esta ventana se cierra sola; pulsa Intro para cerrarla ya… " _ || true; }
exit 0
