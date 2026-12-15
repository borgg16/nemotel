#!/usr/bin/env bash
# Arranca, para o reinicia el laboratorio 5G pidiendo la contraseña de sudo.
#
#   scripts/lab.sh <acción> [ue]
#
#   core:   iniciar_core  parar_core  reiniciar_core
#   gNB:    iniciar_gnb   parar_gnb   reiniciar_gnb
#   UE:     iniciar_ue    parar_ue    reiniciar_ue      (un UE: se indica cuál si hay varios)
#   límite: limitar_ue    quitar_limite_ue              (la subida de un UE a 1 Mb/s; lo usa Seguridad UE)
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
# Secuencia de arranque (T24): cada paso se apunta con su hora de inicio y de fin en $NEMOTEL_CONTROL_DIR/
# pasos.jsonl, con sus evidencias (la línea del log que lo demuestra, con fichero y número de línea, o la orden
# que se ejecutó y lo que respondió). Al terminar, la acción entera se añade a $LOGS/nemotel_secuencias.jsonl:
# la última se enseña hasta el siguiente intento, también después de reiniciar el equipo.
#
# Al parar el gNB (o todo) se guardan los logs de la sesión en $LOGS/old/<fecha_hora>/ (comprimidos), para
# estudiarla después en la pestaña Logs aunque el gNB y el UE sobrescriban sus logs al volver a arrancar.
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
    limitar_ue | quitar_limite_ue | \
    iniciar_ue | parar_ue | reiniciar_ue | iniciar_ues | parar_ues | iniciar_todo | parar_todo | reiniciar_todo) ;;
  *)
    echo "Uso: scripts/lab.sh <iniciar|parar|reiniciar>_<core|gnb|ue|todo> | <iniciar|parar>_ues | limitar_ue | quitar_limite_ue  [ue]" >&2
    exit 2
    ;;
esac
UE_ARG="${2:-}"
if [ -n "$UE_ARG" ] && ! [[ "$UE_ARG" =~ ^[A-Za-z0-9_-]+$ ]]; then
  echo "Identificador de UE no válido: solo letras, números, «_» y «-»." >&2
  exit 2
fi

# --- Configuración (las mismas variables que usa la API) ----------------------------------------------

RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
CASA="${HOME:-$(getent passwd "$(id -un)" | cut -d: -f6)}"
# shellcheck source=scripts/nemotel-env.sh
source "$RAIZ/scripts/nemotel-env.sh" # nemotel.env: las rutas e IPs de este equipo (nativo o máquina virtual)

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
UE_SUBRED="${NEMOTEL_UE_SUBNET:-10.45.0.0/16}"
CORE_IP="${NEMOTEL_CORE_IP:-10.53.1.2}"
HOST_IP="${NEMOTEL_HOST_IP:-10.53.1.1}"       # el puente del core en el equipo (el gNB escucha aquí)
METRICAS_IP="${NEMOTEL_METRICS_IP:-172.19.1.1}" # la red de métricas de Grafana, si el gNB la usa
ARCHIVO="${NEMOTEL_LAB_ARCHIVO:-$LOGS/old}"    # sesiones guardadas
GUARDAR="${NEMOTEL_LAB_KEEP:-50}"              # cuántas sesiones se conservan (las más antiguas se borran)
LIMITE_UL="1mbit" # «limitar»: el mismo valor que ajustes.py (limite_ul), por debajo de la regla de exceso de subida
ESPERA_ARRANQUE="${NEMOTEL_LAB_ESPERA:-90}" # segundos que se espera al gNB y al UE

# Carpeta de estado. Como root (sudo suele quitar XDG_RUNTIME_DIR) va a /run y no a /tmp: en /tmp otro
# usuario podría crearla antes con enlaces dentro y hacer que root sobrescribiera cualquier fichero.
if [ "$(id -u)" = 0 ] && [ -z "${NEMOTEL_CONTROL_DIR:-}" ]; then
  RUN="/run/nemotel-control"
else
  RUN="${NEMOTEL_CONTROL_DIR:-${XDG_RUNTIME_DIR:-/tmp}/nemotel-control-$(id -u)}"
fi
GNB_PROC="$(basename "$GNB_BIN")"; GNB_PROC="${GNB_PROC:0:15}" # pgrep -x compara 15 caracteres

mkdir -p "$RUN" "$LOGS"
# Solo se usa una carpeta propia y real (no un enlace): si es de otro usuario, se para aquí
if [ -L "$RUN" ] || [ ! -O "$RUN" ]; then
  echo "lab.sh: $RUN no es una carpeta de $(id -un); bórrala o fija NEMOTEL_CONTROL_DIR" >&2
  exit 1
fi
chmod 700 "$RUN"
ESTADO="$RUN/estado.json"
PASOS="$RUN/pasos.jsonl"
AUDITORIA="$LOGS/nemotel_control.log"
SECUENCIAS="$LOGS/nemotel_secuencias.jsonl"

# --- Estado y registro ----------------------------------------------------------------------------------

json_texto() { printf '%s' "$1" | tr -d '\000-\037' | sed 's/\\/\\\\/g; s/"/\\"/g'; }

INICIO="$(date -u +%FT%TZ)"
escribir_estado() { # <estado> <mensaje>
  local fin=""; [ "$1" = ok ] || [ "$1" = error ] && fin="$(date -u +%FT%TZ)"
  printf '{"accion":"%s","ue":"%s","estado":"%s","mensaje":"%s","pid":%s,"usuario":"%s","inicio":"%s","fin":"%s"}\n' \
    "$ACCION" "$UE_ARG" "$1" "$(json_texto "$2")" "$$" "$(id -un)" "$INICIO" "$fin" > "$ESTADO.tmp" && mv -f "$ESTADO.tmp" "$ESTADO"
}

# --- Secuencia: pasos con hora de inicio y fin, y sus evidencias (T24) ----------------------------------

# Texto de varias líneas para JSON: escapa \ y ", quita los caracteres de control y une las líneas con \n
json_multilinea() { printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g' | tr -d '\000-\011\013-\037' | awk 'BEGIN { ORS = "\\n" } 1' | sed 's/\\n$//'; }
ahora() { date -u +%FT%T.%3NZ; }
PASO_N=0
PASO_ABIERTO=0
apuntar() { printf '{%s}\n' "$1" >> "$PASOS"; } # <campos JSON sin llaves>

cerrar_paso() { # <ok|aviso|error>
  [ "$PASO_ABIERTO" = 1 ] || return 0
  apuntar "\"n\":$PASO_N,\"evento\":\"fin\",\"ts\":\"$(ahora)\",\"estado\":\"$1\""
  PASO_ABIERTO=0
}

paso() {
  cerrar_paso ok
  PASO_N=$((PASO_N + 1))
  PASO_ABIERTO=1
  apuntar "\"n\":$PASO_N,\"evento\":\"inicio\",\"ts\":\"$(ahora)\",\"texto\":\"$(json_texto "$*")\""
  echo; echo "▶ $*"; escribir_estado en_curso "$*"
}

# La primera línea de <fichero> que contiene <texto> a partir del byte <desde>: se apunta con su número de línea
evidencia_log() { # <fichero> <texto> <desde> <nota>
  local f="$1" texto="$2" desde="${3:-0}" nota="${4:-}" base n linea
  n="$(tail -c +"$((desde + 1))" "$f" 2> /dev/null | grep -n -F -m1 -- "$texto" | cut -d: -f1)"
  [ -n "$n" ] || return 1
  base="$(head -c "$desde" "$f" 2> /dev/null | wc -l)"
  linea="$(tail -c +"$((desde + 1))" "$f" 2> /dev/null | sed -n "${n}p")"
  apuntar "\"n\":$PASO_N,\"evento\":\"evidencia\",\"tipo\":\"log\",\"ts\":\"$(ahora)\",\"ruta\":\"$(json_texto "$f")\",\"linea\":$((base + n)),\"texto\":\"$(json_texto "$linea")\",\"nota\":\"$(json_texto "$nota")\""
}

# Ejecuta una orden y apunta la orden y lo que respondió (las últimas 20 líneas). Devuelve su código.
evidencia_orden() { # <nota> <orden…>
  local nota="$1" salida codigo; shift
  salida="$("$@" 2>&1)"; codigo=$?
  apuntar "\"n\":$PASO_N,\"evento\":\"evidencia\",\"tipo\":\"orden\",\"ts\":\"$(ahora)\",\"orden\":\"$(json_texto "$*")\",\"texto\":\"$(json_multilinea "$(printf '%s' "$salida" | tail -n 20)")\",\"nota\":\"$(json_texto "$nota (código $codigo)")\""
  return "$codigo"
}

# La acción entera (con sus pasos) se añade a $SECUENCIAS; se conservan las 200 últimas
guardar_secuencia() { # <ok|error> <mensaje>
  [ "$PASO_N" -gt 0 ] && [ -s "$PASOS" ] || return 0
  {
    printf '{"accion":"%s","ue":"%s","usuario":"%s","inicio":"%s","fin":"%s","estado":"%s","mensaje":"%s","eventos":[' \
      "$ACCION" "$UE_ARG" "$(id -un)" "$INICIO" "$(date -u +%FT%TZ)" "$1" "$(json_texto "$2")"
    paste -sd, "$PASOS" | tr -d '\n'
    printf ']}\n'
  } >> "$SECUENCIAS" 2> /dev/null || return 0
  tail -n 200 "$SECUENCIAS" > "$SECUENCIAS.tmp" 2> /dev/null && mv -f "$SECUENCIAS.tmp" "$SECUENCIAS"
}

terminar() { # <ok|error> <mensaje>
  cerrar_paso "$1"
  escribir_estado "$1" "$2"
  guardar_secuencia "$1" "$2"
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
  evidencia_orden "el contenedor del core está en marcha" docker inspect -f '{{.Name}} {{.State.Status}} desde {{.State.StartedAt}}' "$CORE"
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
  ip -4 -o addr show | grep -qw "$HOST_IP" || die "No existe el puente $HOST_IP: el core no ha creado su red"
  if grep -q "$METRICAS_IP" "$GNB_CONF" 2> /dev/null && ! ip -4 -o addr show | grep -qw "$METRICAS_IP"; then
    die "Falta la red de métricas $METRICAS_IP: levanta Grafana como en la guía del laboratorio y vuelve a intentarlo"
  fi
  paso "Lanzando el gNB…"
  local registro="$LOGS/gnb_consola.log" desde
  desde="$(stat -c %s "$registro" 2> /dev/null || echo 0)"
  lanzar_en_tmux nemotel-gnb "$registro" "$GNB_BIN" -c "$GNB_CONF"
  rm -f "$RUN/gnb_usado"; : > "$RUN/gnb_fresco"
  paso "Esperando «gNB started»…"
  local i; for i in $(seq 1 "$ESPERA_ARRANQUE"); do
    evidencia_log "$registro" "gNB started" "$desde" "el gNB ha arrancado" && break
    gnb_vivo || die "El gNB se cerró al arrancar (revisa $registro)"
    [ "$i" -lt "$ESPERA_ARRANQUE" ] || die "El gNB no escribió «gNB started» en $ESPERA_ARRANQUE s"
    sleep 1
  done
  paso "Esperando la asociación N2 (SCTP) con el AMF…"
  for i in $(seq 1 "$ESPERA_ARRANQUE"); do
    if n2_ok; then
      evidencia_orden "asociación SCTP del gNB con el AMF (N2, puerto 38412)" bash -c 'ss -Sn | grep 38412'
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
  guardar_sesion
  MENSAJE="gNB detenido (y los UEs, si estaban en marcha)"
}

# --- Sesiones guardadas --------------------------------------------------------------------------------------

log_gnb() { # log.filename de la configuración del gNB
  awk '/^log:/ {s = 1; next} s && /^[^[:space:]#]/ {s = 0} s && /filename:/ {sub(/.*filename:[[:space:]]*/, ""); gsub(/["\047]/, ""); print; exit}' "$GNB_CONF" 2> /dev/null
}
log_ue() { # <config>: filename de la sección [log] de srsue
  awk '/^\[/ {s = ($0 ~ /^\[log\]/)} s && /^[[:space:]]*filename[[:space:]]*=/ {sub(/^[^=]*=[[:space:]]*/, ""); sub(/[[:space:]]*[#;].*/, ""); print; exit}' "$1" 2> /dev/null
}
GUARDADOS=0
copiar_log() { # <origen> <nombre> <destino>: comprimido (los escribe root: se leen con sudo)
  [ -n "$1" ] && sudo test -s "$1" || return 0
  sudo cat "$1" | gzip -c > "$3/$2.gz" && GUARDADOS=$((GUARDADOS + 1))
}

# Guarda los logs de la sesión en $ARCHIVO/<fecha_hora>/ para estudiarla después (pestaña Logs, Sesiones)
guardar_sesion() {
  paso "Guardando los logs de la sesión…"
  local destino u
  destino="$ARCHIVO/$(date +%F_%H%M%S)"
  mkdir -p "$destino" || { cerrar_paso aviso; return 0; }
  GUARDADOS=0
  copiar_log "$(log_gnb)" gnb.log "$destino"
  copiar_log "$LOGS/gnb_consola.log" gnb_consola.log "$destino"
  for u in "${UE_IDS[@]}"; do
    copiar_log "$(log_ue "${UE_CONF[$u]}")" "ue_$u.log" "$destino"
    copiar_log "$LOGS/ue_${u}_consola.log" "ue_${u}_consola.log" "$destino"
    cp "${UE_CONF[$u]}" "$destino/" 2> /dev/null
  done
  cp "$GNB_CONF" "$destino/" 2> /dev/null
  if [ "$GUARDADOS" -eq 0 ]; then
    rm -rf "$destino"
    cerrar_paso aviso
    return 0
  fi
  # shellcheck disable=SC2012 # los nombres son fechas: ls basta
  ls -1d "$ARCHIVO"/*/ 2> /dev/null | sort | head -n -"$GUARDAR" | xargs -r rm -rf
  evidencia_orden "sesión guardada ($GUARDADOS logs)" ls -l "$destino"
}

ue_parar() { # <id>
  paso "Parando el UE $1…"
  parar_proceso_ue "$1"
  sudo tmux kill-session -t "nemotel-ue-$1" 2> /dev/null || true
  rm -f "$RUN/limite_$1" # la cola desaparece con tun_srsue
  MENSAJE="UE $1 detenido"
}

# Limitar la subida de un UE (cola tbf en su interfaz). La API no puede mirar dentro del espacio de red sin sudo,
# así que se apunta en $RUN/limite_<id> el PID de srsue: el límite vale mientras siga siendo ese proceso.
ue_limitar() { # <id>
  local ns="$1" dev="${UE_DEV[$1]}"
  ue_vivo_id "$1" || die "El UE $1 no está en marcha"
  paso "Limitando la subida del UE $1…"
  evidencia_orden "cola tbf en la subida del UE" sudo ip netns exec "$ns" \
    tc qdisc replace dev "$dev" root tbf rate "$LIMITE_UL" burst 32kbit latency 400ms || die "No se pudo limitar el UE $1"
  pgrep -f -x "$UE_BIN ${UE_CONF[$1]}" > "$RUN/limite_$1"
  evidencia_orden "la cola queda puesta" sudo ip netns exec "$ns" tc qdisc show dev "$dev"
  MENSAJE="subida del UE $1 limitada a ${LIMITE_UL/mbit/ Mb\/s}"
}

ue_quitar_limite() { # <id>
  ue_vivo_id "$1" || die "El UE $1 no está en marcha"
  paso "Quitando el límite de subida del UE $1…"
  evidencia_orden "quitar la cola tbf" sudo ip netns exec "$1" tc qdisc del dev "${UE_DEV[$1]}" root ||
    die "No se pudo quitar el límite del UE $1"
  rm -f "$RUN/limite_$1"
  MENSAJE="límite de subida del UE $1 quitado"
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
  paso "Lanzando el UE $id…"
  local desde; desde="$(stat -c %s "$registro" 2> /dev/null || echo 0)"
  lanzar_en_tmux "nemotel-ue-$id" "$registro" "$UE_BIN" "${UE_CONF[$id]}"
  : > "$RUN/gnb_usado"
  paso "Esperando el registro y la IP del UE $id…"
  for i in $(seq 1 "$ESPERA_ARRANQUE"); do
    ip="$(sudo ip netns exec "$ns" ip -4 -o addr show "$dev" 2> /dev/null | grep -o 'inet [0-9.]*' | cut -d' ' -f2)"
    if [ -n "$ip" ]; then
      evidencia_log "$registro" "PDU Session Establishment successful" "$desde" "el UE se registró y tiene sesión PDU" || true
      evidencia_orden "IP del UE en $dev (espacio de red $ns)" sudo ip netns exec "$ns" ip -4 -o addr show "$dev"
      gw="${ip%.*}.1" # ogstun tiene la dirección .1 de cada subred de UEs
      paso "Creando la ruta por defecto del UE $id…"
      sudo ip netns exec "$ns" ip route replace default via "$gw" dev "$dev" || die "No se pudo crear la ruta por defecto del UE $id"
      evidencia_orden "ruta por defecto del UE por el túnel" sudo ip netns exec "$ns" ip route show default
      paso "Comprobando el túnel: ping del UE $id a $gw (N3 → UPF → N6)…"
      evidencia_orden "ping por el túnel GTP-U hasta ogstun" sudo ip netns exec "$ns" ping -c 2 -W 2 "$gw" || cerrar_paso aviso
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
: > "$PASOS" # la secuencia anterior se conserva en $SECUENCIAS; esta empieza de cero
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
  limitar_ue) resolver_ue; ue_limitar "$UE_OBJETIVO" ;;
  quitar_limite_ue) resolver_ue; ue_quitar_limite "$UE_OBJETIVO" ;;
  iniciar_ues) [ "${#UE_IDS[@]}" -gt 0 ] || die "No se encontró ninguna configuración de UE ($UE_GLOB)"
    ues_iniciar_todos; MENSAJE="UEs en marcha: ${UE_IDS[*]}" ;;
  parar_ues) if ue_vivo; then ues_parar_todos; MENSAJE="UEs detenidos"; else MENSAJE="no había ningún UE en marcha"; fi ;;
  *) "$ACCION" ;;
esac

terminar ok "${MENSAJE:-$ACCION terminado}"
[ -t 0 ] && { echo; read -r -t 8 -p "Esta ventana se cierra sola; pulsa Intro para cerrarla ya… " _ || true; }
exit 0
