#!/usr/bin/env bash
# Arranca, para o reinicia el laboratorio 5G pidiendo la contraseña de sudo.
#
#   scripts/lab.sh <acción> [ue]
#
#   core:   iniciar_core  parar_core  reiniciar_core
#   gNB:    iniciar_gnb   parar_gnb   reiniciar_gnb
#   UE:     iniciar_ue    parar_ue    reiniciar_ue      (un UE: se indica cuál si hay varios)
#   UEs:    iniciar_ues   parar_ues                     (todos los UEs)
#   todo:   iniciar_todo  parar_todo  reiniciar_todo    (la arquitectura entera, en el orden correcto)
#
# Varios UEs: cada configuración de srsue (NEMOTEL_UE_CONFIGS, por defecto $CFG/ue_zmq*.conf) es un UE, que se
# identifica por el `netns` de su sección [gw] (p. ej. ue1, ue2): cada UE necesita el suyo y sus propios puertos
# ZMQ. Cada srsue se reconoce por su línea de órdenes, así que parar uno no toca a los demás. Con ZMQ, varios
# UEs contra un mismo gNB exigen un intermediario (broker) de GNU Radio: este script no lo monta.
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
    iniciar_ue | parar_ue | reiniciar_ue | iniciar_ues | parar_ues | iniciar_todo | parar_todo | reiniciar_todo) ;;
  *)
    echo "Uso: scripts/lab.sh <iniciar|parar|reiniciar>_<core|gnb|ue|todo> | <iniciar|parar>_ues  [ue]" >&2
    exit 2
    ;;
esac
UE_ARG="${2:-}"
if [ -n "$UE_ARG" ] && ! [[ "$UE_ARG" =~ ^[A-Za-z0-9_-]+$ ]]; then
  echo "Identificador de UE no válido: solo letras, números, «_» y «-»." >&2
  exit 2
fi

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
UE_GLOB="${NEMOTEL_UE_CONFIGS:-$CFG/ue_zmq*.conf}" # una configuración de srsue por UE
UE_SUBRED="10.45.0.0/16"
CORE_IP="10.53.1.2"
ESPERA_ARRANQUE="${NEMOTEL_LAB_ESPERA:-90}" # segundos que se espera al gNB y al UE

RUN="${NEMOTEL_CONTROL_DIR:-${XDG_RUNTIME_DIR:-/tmp}/nemotel-control-$(id -u)}"
GNB_PROC="$(basename "$GNB_BIN")"; GNB_PROC="${GNB_PROC:0:15}" # pgrep -x compara 15 caracteres

mkdir -p "$RUN" "$LOGS"
chmod 700 "$RUN"
ESTADO="$RUN/estado.json"
AUDITORIA="$LOGS/nemotel_control.log"

# --- Estado y registro ----------------------------------------------------------------------------------

json_texto() { printf '%s' "$1" | tr -d '\000-\037' | sed 's/\\/\\\\/g; s/"/\\"/g'; }

INICIO="$(date -u +%FT%TZ)"
escribir_estado() { # <estado> <mensaje>
  local fin=""; [ "$1" = ok ] || [ "$1" = error ] && fin="$(date -u +%FT%TZ)"
  printf '{"accion":"%s","ue":"%s","estado":"%s","mensaje":"%s","pid":%s,"usuario":"%s","inicio":"%s","fin":"%s"}\n' \
    "$ACCION" "$UE_ARG" "$1" "$(json_texto "$2")" "$$" "$(id -un)" "$INICIO" "$fin" > "$ESTADO.tmp" && mv -f "$ESTADO.tmp" "$ESTADO"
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

# --- Los UEs: uno por configuración de srsue --------------------------------------------------------------

declare -a UE_IDS=()
declare -A UE_CONF=() UE_DEV=()

descubrir_ues() {
  local f netns dev
  # shellcheck disable=SC2086 # el patrón se expande a propósito
  for f in $UE_GLOB; do
    [ -f "$f" ] || continue
    netns="$(sed -n 's/^[[:space:]]*netns[[:space:]]*=[[:space:]]*\([^[:space:]]*\).*/\1/p' "$f" | head -1)"
    dev="$(sed -n 's/^[[:space:]]*ip_devname[[:space:]]*=[[:space:]]*\([^[:space:]]*\).*/\1/p' "$f" | head -1)"
    [ -n "$netns" ] || { echo "Aviso: $f no define «netns» en [gw]: se ignora (cada UE necesita el suyo)." >&2; continue; }
    [[ "$netns" =~ ^[A-Za-z0-9_-]+$ ]] || { echo "Aviso: el netns «$netns» de $f no es válido (solo letras, números, «_» y «-»): se ignora." >&2; continue; }
    [[ "${dev:-tun_srsue}" =~ ^[A-Za-z0-9_-]+$ ]] || { echo "Aviso: el ip_devname de $f no es válido: se ignora." >&2; continue; }
    [ -z "${UE_CONF[$netns]+x}" ] || { echo "Aviso: el netns $netns se repite en $f: se ignora." >&2; continue; }
    UE_IDS+=("$netns"); UE_CONF[$netns]="$f"; UE_DEV[$netns]="${dev:-tun_srsue}"
  done
}
descubrir_ues

ue_valido() { [ -n "${UE_CONF[$1]+x}" ]; }

# Qué UE pide la acción: el indicado o, si solo hay uno, ese
resolver_ue() {
  [ "${#UE_IDS[@]}" -gt 0 ] || die "No se encontró ninguna configuración de UE ($UE_GLOB)"
  if [ -n "$UE_ARG" ]; then
    ue_valido "$UE_ARG" || die "No existe el UE «$UE_ARG» (los hay: ${UE_IDS[*]})"
    UE_OBJETIVO="$UE_ARG"
  elif [ "${#UE_IDS[@]}" -eq 1 ]; then
    UE_OBJETIVO="${UE_IDS[0]}"
  else
    die "Hay varios UEs (${UE_IDS[*]}): indica cuál"
  fi
}

# --- Estado del laboratorio (sin privilegios) ------------------------------------------------------------

core_vivo() { [ "$(docker inspect -f '{{.State.Running}}' "$CORE" 2> /dev/null)" = true ]; }
gnb_vivo() { pgrep -x "$GNB_PROC" > /dev/null; }
n2_ok() { ss -Sn 2> /dev/null | grep -q 38412; }
# Cada srsue se reconoce por su línea de órdenes completa («srsue /ruta/ue.conf»): así uno no se confunde con otro
ue_vivo_id() { pgrep -f -x "$UE_BIN ${UE_CONF[$1]}" > /dev/null; }
ue_vivo() { local u; for u in "${UE_IDS[@]}"; do ue_vivo_id "$u" && return 0; done; return 1; }
ues_vivos() { local u; for u in "${UE_IDS[@]}"; do ue_vivo_id "$u" && echo "$u"; done; }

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

parar_proceso_ue() { # <id>: solo el srsue de esa configuración
  local linea="$UE_BIN ${UE_CONF[$1]}"
  pgrep -f -x "$linea" > /dev/null || return 0
  sudo pkill -INT -f -x "$linea"
  local i; for i in $(seq 1 20); do pgrep -f -x "$linea" > /dev/null || break; sleep 0.5; done
  pgrep -f -x "$linea" > /dev/null && sudo pkill -KILL -f -x "$linea"
  sleep 1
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
  ues_parar_todos
  paso "Parando el gNB…"
  parar_proceso "$GNB_PROC"
  sudo tmux kill-session -t nemotel-gnb 2> /dev/null || true
  rm -f "$RUN/gnb_fresco" "$RUN/gnb_usado"
  MENSAJE="gNB detenido (y los UEs, si estaban en marcha)"
}

ue_parar() { # <id>
  paso "Parando el UE $1…"
  parar_proceso_ue "$1"
  sudo tmux kill-session -t "nemotel-ue-$1" 2> /dev/null || true
  MENSAJE="UE $1 detenido"
}

ues_parar_todos() { local u; for u in $(ues_vivos); do ue_parar "$u"; done; }

ue_iniciar() { # <id>
  local id="$1" ns="$1" dev="${UE_DEV[$1]}" registro="$LOGS/ue_$1_consola.log" ip gw i otros=""
  core_vivo || die "El core no está en marcha: inícialo primero"
  ue_vivo_id "$id" && ue_parar "$id"
  # Con ZMQ el UE solo se registra contra un gNB recién arrancado. Si hay otros UEs en marcha NO se reinicia el
  # gNB (los desconectaría): este UE entra en el gNB que ya está y que se registre depende de la radio.
  if [ -n "$(ues_vivos)" ]; then
    otros="$(ues_vivos | tr '\n' ' ')"; otros="${otros% }"
  elif ! gnb_vivo || [ ! -e "$RUN/gnb_fresco" ] || [ -e "$RUN/gnb_usado" ] || ! n2_ok; then
    gnb_vivo && gnb_parar
    gnb_iniciar
  fi
  paso "Preparando la red del UE $id…"
  sudo ip netns list | grep -qw "$ns" || sudo ip netns add "$ns" || die "No se pudo crear el espacio de red $ns"
  sudo ip route replace "$UE_SUBRED" via "$CORE_IP" || die "No se pudo crear la ruta a los UEs"
  paso "Iniciando el UE $id (espera su dirección IP)…"
  lanzar_en_tmux "nemotel-ue-$id" "$registro" "$UE_BIN" "${UE_CONF[$id]}"
  : > "$RUN/gnb_usado"
  for i in $(seq 1 "$ESPERA_ARRANQUE"); do
    ip="$(sudo ip netns exec "$ns" ip -4 -o addr show "$dev" 2> /dev/null | grep -o 'inet [0-9.]*' | cut -d' ' -f2)"
    if [ -n "$ip" ]; then
      gw="${ip%.*}.1" # ogstun tiene la dirección .1 de cada subred de UEs
      sudo ip netns exec "$ns" ip route replace default via "$gw" dev "$dev" || die "No se pudo crear la ruta por defecto del UE $id"
      MENSAJE="UE $id registrado con IP $ip y ruta por defecto creada"
      [ -z "$otros" ] || MENSAJE="$MENSAJE (el gNB no se reinició para no desconectar a: $otros)"
      return
    fi
    ue_vivo_id "$id" || die "El UE $id se cerró (revisa $registro)"
    sleep 1
  done
  die "El UE $id no obtuvo IP en $ESPERA_ARRANQUE s${otros:+ (había otros UEs en marcha: $otros)}"
}

ues_iniciar_todos() { local u; for u in "${UE_IDS[@]}"; do ue_vivo_id "$u" || ue_iniciar "$u"; done; }

# --- Acciones compuestas --------------------------------------------------------------------------------------

parar_todo() { ues_parar_todos; gnb_vivo && gnb_parar; core_vivo && core_parar; MENSAJE="laboratorio parado (UEs, gNB y core)"; }
iniciar_todo() { core_vivo || core_iniciar; gnb_vivo || gnb_iniciar; ues_iniciar_todos; MENSAJE="laboratorio en marcha (core, gNB y UEs)"; }

# Reiniciar una pieza: se paran antes las que dependen de ella y se vuelven a lanzar las que estaban en marcha
relanzar_ues() { local u; for u in "$@"; do ue_iniciar "$u"; done; }

reiniciar_core() {
  local con_gnb=0 antes; antes="$(ues_vivos | tr '\n' ' ')"
  gnb_vivo && con_gnb=1
  ues_parar_todos; gnb_vivo && gnb_parar; core_vivo && core_parar
  core_iniciar
  [ "$con_gnb" = 1 ] || [ -n "$antes" ] && gnb_iniciar
  # shellcheck disable=SC2086
  [ -z "$antes" ] || relanzar_ues $antes
  MENSAJE="core reiniciado$([ "$con_gnb" = 1 ] || [ -n "$antes" ] && echo ' y las piezas que dependen de él')"
}
reiniciar_gnb() {
  local antes; antes="$(ues_vivos | tr '\n' ' ')"
  gnb_vivo && gnb_parar
  gnb_iniciar
  # shellcheck disable=SC2086
  [ -z "$antes" ] || relanzar_ues $antes
  MENSAJE="gNB reiniciado$([ -n "$antes" ] && echo ' y los UEs vueltos a lanzar')"
}
reiniciar_todo() { parar_todo; iniciar_todo; MENSAJE="laboratorio reiniciado (core, gNB y UEs)"; }

# --- Programa ----------------------------------------------------------------------------------------------------

UE_OBJETIVO=""
clear 2> /dev/null || true
echo "════════ NEMOTEL · control del laboratorio ════════"
echo "Acción: ${ACCION//_/ }${UE_ARG:+ ($UE_ARG)}"
echo "Usuario: $(id -un)"
echo
echo "Introduce tu contraseña de sudo para continuar (Ctrl+C cancela)."
escribir_estado esperando_clave "Esperando la contraseña de sudo en la terminal del equipo…"
sudo -k 2> /dev/null
if ! sudo -v; then
  terminar error "Contraseña incorrecta o cancelada: no se ha hecho nada"
  [ -t 0 ] && { echo; read -r -t 10 -p "Pulsa Intro para cerrar… " _ || true; }
  exit 1
fi

MENSAJE=""
case "$ACCION" in
  iniciar_core) core_vivo && MENSAJE="el core ya estaba en marcha" || core_iniciar ;;
  parar_core) core_vivo && { ues_parar_todos; gnb_vivo && gnb_parar; core_parar; } || MENSAJE="el core ya estaba parado" ;;
  iniciar_gnb) gnb_iniciar ;;
  parar_gnb) gnb_vivo || ue_vivo && gnb_parar || MENSAJE="el gNB ya estaba parado" ;;
  iniciar_ue | reiniciar_ue) resolver_ue; ue_iniciar "$UE_OBJETIVO" ;;
  parar_ue) resolver_ue; ue_vivo_id "$UE_OBJETIVO" && ue_parar "$UE_OBJETIVO" || MENSAJE="el UE $UE_OBJETIVO ya estaba parado" ;;
  iniciar_ues) [ "${#UE_IDS[@]}" -gt 0 ] || die "No se encontró ninguna configuración de UE ($UE_GLOB)"
    ues_iniciar_todos; MENSAJE="UEs en marcha: ${UE_IDS[*]}" ;;
  parar_ues) if ue_vivo; then ues_parar_todos; MENSAJE="UEs detenidos"; else MENSAJE="no había ningún UE en marcha"; fi ;;
  *) "$ACCION" ;;
esac

terminar ok "${MENSAJE:-$ACCION terminado}"
[ -t 0 ] && { echo; read -r -t 8 -p "Esta ventana se cierra sola; pulsa Intro para cerrarla ya… " _ || true; }
exit 0
