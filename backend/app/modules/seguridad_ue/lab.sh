#!/usr/bin/env bash
# lab.sh — start, stop and check the ARM 5G lab (OCUDU gNB + srsUE + Open5GS) with one command.
#
#   ./lab.sh start     everything: core, Grafana, routes, gNB, UE, UE default route, Internet NAT
#   ./lab.sh core      only core, Grafana, route and UE namespace (for NEMOTEL's lab control)
#   ./lab.sh stop      stops everything, removes what start added and saves the session's logs
#   ./lab.sh status    shows what is running
#   ./lab.sh config    shows every path, binary and name it will use, and where it looked for them
#
# Run it as your normal user (not with sudo): it asks for your password once and uses sudo inside.
# gNB and UE run in the background; their output goes to <Logs>/gnb_consola.log and ue_consola.log.
# Each session's logs (ue.log, the gNB log, both console logs, compressed) and a copy of the two
# config files are saved in <Logs>/old/<date_time>/, which NEMOTEL reads.
#
# Settings: the same NEMOTEL_* variables as the portal, read from nemotel.env (copy of
# nemotel.env.example). It is looked for in $NEMOTEL_ENV, next to this script, in the repository root
# and in ~/.config/nemotel/nemotel.env. Variables already set in the environment win over the file.
# Anything not set is searched in the usual places (~/ARM, the home folder, ~/Downloads, ~/Descargas,
# the build folders), so the same script works natively and inside a VM with another user.

set -uo pipefail

green() { printf '\033[32m%s\033[0m\n' "$*"; }
red()   { printf '\033[31m%s\033[0m\n' "$*"; }
yellow(){ printf '\033[33m%s\033[0m\n' "$*"; }
step()  { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
fail()  { red "ERROR: $*"; exit 1; }

SCRIPT_DIR=$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)   # also through a symlink
REPO_ROOT=$(cd "$SCRIPT_DIR/../../../.." 2>/dev/null && pwd)

# --- whose lab is it (also when run with sudo or inside a VM with another user) -------------------
LAB_USER="${NEMOTEL_USER:-${SUDO_USER:-${USER:-$(id -un)}}}"
USER_HOME=$(getent passwd "$LAB_USER" | cut -d: -f6)
USER_HOME="${USER_HOME:-$HOME}"

# "~/x" -> "<lab user's home>/x" (never root's home)
expand() {
  case "$1" in
    "~") echo "$USER_HOME" ;;
    "~/"*) echo "$USER_HOME/${1#\~/}" ;;
    *) echo "$1" ;;
  esac
}

# --- nemotel.env: KEY=value lines, read literally (no shell code is run); the environment wins ----
ENV_FILE=""
load_env() {
  local f line key val
  for f in "${NEMOTEL_ENV:-}" "$SCRIPT_DIR/nemotel.env" "${REPO_ROOT:+$REPO_ROOT/nemotel.env}" \
           "$USER_HOME/.config/nemotel/nemotel.env"; do
    [[ -n "$f" && -f "$f" ]] || continue
    ENV_FILE=$f
    while IFS= read -r line || [[ -n "$line" ]]; do
      line="${line%%#*}"                                  # comments
      line="${line#"${line%%[![:space:]]*}"}"             # leading spaces
      line="${line%"${line##*[![:space:]]}"}"             # trailing spaces
      [[ "$line" =~ ^(export[[:space:]]+)?([A-Z_][A-Z0-9_]*)=(.*)$ ]] || continue
      key=${BASH_REMATCH[2]}
      val=${BASH_REMATCH[3]}
      val="${val%\"}"; val="${val#\"}"; val="${val%\'}"; val="${val#\'}"
      [[ -z "${!key+x}" ]] && export "$key=$val"           # already set in the environment: keep it
    done < "$f"
    export NEMOTEL_ENV_FILE="$f"
    return 0
  done
}
load_env

# --- every setting: variable, else the old short name, else search the usual places --------------
# FROM[name] records where a value came from and SEARCHED[name] where it was looked for, for
# ./lab.sh config and the error messages.
declare -A FROM SEARCHED

pick() {  # pick OUT NAME VARIABLE OLD_NAME candidate...  (sets $OUT)
  local out=$1 name=$2 var=$3 old=$4 p; shift 4
  if [[ -n "${!var:-}" ]]; then FROM[$name]="$var"; printf -v "$out" '%s' "$(expand "${!var}")"; return; fi
  if [[ -n "$old" && -n "${!old:-}" ]]; then FROM[$name]="$old"; printf -v "$out" '%s' "$(expand "${!old}")"; return; fi
  FROM[$name]="searched"; SEARCHED[$name]="$*"
  for p in "$@"; do [[ -e "$p" ]] && { printf -v "$out" '%s' "$p"; return; }; done
  printf -v "$out" '%s' "$1"
}

if [[ -n "${NEMOTEL_LAB_DIR:-}${ARM:-}" ]]; then
  LAB=$(expand "${NEMOTEL_LAB_DIR:-$ARM}")
else
  # the lab folder is the one with Config/gnb_zmq.yaml (or the loose file); else ~/ARM if it exists
  LAB=""
  for d in "$USER_HOME/ARM" "$USER_HOME"; do
    if [[ -f "$d/Config/gnb_zmq.yaml" || -f "$d/gnb_zmq.yaml" ]]; then LAB=$d; break; fi
  done
  if [[ -z "$LAB" ]]; then
    if [[ -d "$USER_HOME/ARM" ]]; then LAB="$USER_HOME/ARM"; else LAB="$USER_HOME"; fi
  fi
fi
if [[ -n "${NEMOTEL_LAB_DIR:-}${ARM:-}${CONFIG:-}" ]]; then
  CONFIG="${CONFIG:-$LAB/Config}"
  CFG_DIRS=("$CONFIG" "$LAB")
else
  CFG_DIRS=("$USER_HOME/ARM/Config" "$USER_HOME/ARM" "$USER_HOME/Config" "$USER_HOME")
fi
pick GNB_CFG gnb_cfg NEMOTEL_GNB_CONFIG GNB_CFG "${CFG_DIRS[@]/%//gnb_zmq.yaml}"
pick UE_CFG ue_cfg NEMOTEL_UE_CONFIG UE_CFG "${CFG_DIRS[@]/%//ue_zmq.conf}"
pick LOGS logs NEMOTEL_LAB_LOGS LOGS "$LAB/Logs"
pick OCUDU ocudu NEMOTEL_OCUDU_DOCKER OCUDU \
  "$USER_HOME/ocudu/docker" "$USER_HOME/Downloads/ocudu/docker" "$USER_HOME/Descargas/ocudu/docker"
ARCHIVE=$(expand "${NEMOTEL_LAB_ARCHIVO:-$LOGS/old}")
CORE="${NEMOTEL_CORE_CONTAINER:-open5gs_5gc}"
CORE_SERVICE="${NEMOTEL_CORE_SERVICE:-5gc}"
UI_COMPOSE="${NEMOTEL_UI_COMPOSE:-docker-compose.ui.yml}"
NETNS="${NEMOTEL_UE_NETNS:-ue1}"
CORE_IP="${NEMOTEL_CORE_IP:-10.53.1.2}"
UE_SUBNET="${NEMOTEL_UE_SUBNET:-10.45.0.0/16}"
UE_GW="${NEMOTEL_UE_GATEWAY:-10.45.1.1}"
METRICS_IP="${NEMOTEL_METRICS_IP:-172.19.1.1}"
KEEP="${NEMOTEL_LAB_KEEP:-${KEEP:-50}}"   # saved sessions kept (the oldest are deleted)
RUN=/tmp/armlab                           # FIFOs and PIDs that keep gNB/UE stdin open in the background

# Binaries: the variable, else the PATH (yours plus /usr/local/bin and /usr/sbin), else the build folders
find_bin() {  # find_bin OUT NAME VARIABLE candidate...  (sets $OUT)
  local out=$1 name=$2 var=$3 p; shift 3
  if [[ -n "${!var:-}" ]]; then FROM[$name]="$var"; printf -v "$out" '%s' "$(expand "${!var}")"; return; fi
  FROM[$name]="searched"; SEARCHED[$name]="PATH, /usr/local/bin, $*"
  if p=$(PATH="$PATH:/usr/local/sbin:/usr/local/bin:/usr/sbin:/sbin" command -v "$name" 2>/dev/null); then
    printf -v "$out" '%s' "$p"; return
  fi
  for p in "$@"; do [[ -x "$p" ]] && { printf -v "$out" '%s' "$p"; return; }; done
  printf -v "$out" '%s' "$name"
}
find_bin GNB_BIN gnb NEMOTEL_GNB_BIN \
  "$USER_HOME/ocudu/build/apps/gnb/gnb" "$USER_HOME/Downloads/ocudu/build/apps/gnb/gnb" \
  "$USER_HOME/Descargas/ocudu/build/apps/gnb/gnb" "$USER_HOME/srsRAN_Project/build/apps/gnb/gnb"
find_bin UE_BIN srsue NEMOTEL_SRSUE_BIN \
  "$USER_HOME/srsRAN_4G/build/srsue/src/srsue" "$USER_HOME/Downloads/srsRAN_4G/build/srsue/src/srsue" \
  "$USER_HOME/Descargas/srsRAN_4G/build/srsue/src/srsue"
GNB_PROC=$(basename "$GNB_BIN" | cut -c1-15)   # the name pgrep -x sees
UE_PROC=$(basename "$UE_BIN" | cut -c1-15)

bin_ok() { [[ "$1" == */* ]] && [[ -x "$1" ]] || { [[ "$1" != */* ]] && sudo sh -c "command -v '$1'" >/dev/null 2>&1; }; }

# What is missing, and how to fix it
explain_missing() {  # explain_missing NAME DESCRIPTION VARIABLE VALUE
  local name=$1 what=$2 var=$3 value=$4
  red "Not found: $what ($value)"
  if [[ "${FROM[$name]:-}" == "searched" ]]; then
    echo "  Searched in: ${SEARCHED[$name]}"
  else
    echo "  It comes from ${FROM[$name]:-$var}."
  fi
  echo "  Fix: put the right path in $var in nemotel.env${ENV_FILE:+ ($ENV_FILE)}, or run: $var=/path/to/it $0 ${CMD:-start}"
}

require() {  # require NAME DESCRIPTION VARIABLE VALUE TEST
  local name=$1 what=$2 var=$3 value=$4 test=$5
  if ! eval "$test" >/dev/null 2>&1; then explain_missing "$name" "$what" "$var" "$value"; exit 1; fi
}

wait_for() {  # wait up to $1 seconds for the command in $2 to succeed
  local secs=$1 cmd=$2
  for _ in $(seq "$secs"); do
    if eval "$cmd" >/dev/null 2>&1; then return 0; fi
    sleep 1
  done
  return 1
}

# Start a program in the background with its stdin kept open (gNB and srsUE read commands from
# stdin; a background job reading the terminal would be stopped, and /dev/null would give EOF).
# setsid detaches them from this terminal, so they keep running after the script ends.
start_bg() {
  local name=$1 cmd=$2 log=$3
  mkdir -p "$RUN"
  rm -f "$RUN/$name.in"
  mkfifo "$RUN/$name.in"
  setsid sleep infinity > "$RUN/$name.in" &
  echo $! > "$RUN/$name.holder"
  # stdbuf: line-buffered output, so the log fills in real time instead of in big blocks
  sudo setsid bash -c "exec stdbuf -oL -eL $cmd < '$RUN/$name.in' >> '$log' 2>&1" &
}

stop_bg() {
  local name=$1
  if [[ -f "$RUN/$name.holder" ]]; then
    kill "$(cat "$RUN/$name.holder")" 2>/dev/null
    rm -f "$RUN/$name.holder"
  fi
  rm -f "$RUN/$name.in"
}

# Like Ctrl+C; force it after 10 s
stop_proc() {
  local proc=$1
  pgrep -x "$proc" >/dev/null || return 0
  sudo pkill -INT -x "$proc"
  if wait_for 10 "! pgrep -x $proc"; then
    green "$proc stopped"
  else
    sudo pkill -KILL -x "$proc"
    red "$proc did not stop with Ctrl+C: killed"
  fi
}

ue_ip() {
  sudo ip netns exec "$NETNS" ip -4 -o addr show tun_srsue 2>/dev/null | awk '{print $4}' | cut -d/ -f1
}

wan_if() { ip route show default | awk '/default/ {print $5; exit}'; }

# --- the logs of a session ---------------------------------------------------------------------

# srsUE's log: NEMOTEL_UE_LOG; else the absolute `filename` in [log] of ue_zmq.conf; else srsue's
# default /tmp/ue.log if the file sets none; else Logs/ue.log (same rule as the portal)
ue_log_path() {
  [[ -n "${NEMOTEL_UE_LOG:-}" ]] && { expand "$NEMOTEL_UE_LOG"; return; }
  [[ -r "$UE_CFG" ]] || { echo "$LOGS/ue.log"; return; }
  local f
  f=$(awk '/^[[:space:]]*\[/ {s=tolower($0)} /^[[:space:]]*filename[[:space:]]*=/ && (s=="" || s ~ /\[log\]/) {sub(/^[^=]*=[[:space:]]*/, ""); sub(/[[:space:]#].*$/, ""); print; exit}' "$UE_CFG")
  if [[ -z "$f" ]]; then echo /tmp/ue.log
  elif [[ "$f" == /* ]]; then echo "$f"
  else echo "$LOGS/ue.log"; fi
}

# The gNB's own log: NEMOTEL_GNB_LOG; else `filename:` inside `log:` of gnb_zmq.yaml; else /tmp/gnb.log
gnb_log_path() {
  [[ -n "${NEMOTEL_GNB_LOG:-}" ]] && { expand "$NEMOTEL_GNB_LOG"; return; }
  local f
  f=$(awk '/^log:/ {s=1; next} s && /^[^[:space:]#]/ {s=0} s && /filename:/ {sub(/.*filename:[[:space:]]*/, ""); gsub(/["\047]/, ""); print; exit}' "$GNB_CFG" 2>/dev/null)
  if [[ "$f" == /* ]]; then echo "$f"; else echo /tmp/gnb.log; fi
}

save_session() {
  local ue_log gnb_log ref="" stamp name dest src dst saved=0
  ue_log=$(ue_log_path)
  gnb_log=$(gnb_log_path)
  for f in "$ue_log" "$LOGS/gnb_consola.log" "$LOGS/ue_consola.log"; do
    if [[ -s "$f" ]]; then ref=$f; break; fi
  done
  [[ -n "$ref" ]] || return 0                       # nothing to save
  stamp=$(stat -c %Y "$ref")
  if [[ "$(cat "$LOGS/.last_saved" 2>/dev/null)" == "$stamp" ]]; then return 0; fi   # already saved

  name=$(date -d "@$stamp" +%F_%H%M%S)              # when the session ended (last write to its log)
  dest="$ARCHIVE/$name"
  mkdir -p "$dest"
  for pair in "$ue_log:ue.log" "$gnb_log:gnb.log" "$LOGS/gnb_consola.log:gnb_consola.log" "$LOGS/ue_consola.log:ue_consola.log"; do
    src=${pair%%:*}
    dst=${pair##*:}
    [[ -n "$src" && -s "$src" ]] || continue
    sudo cat "$src" | gzip -c > "$dest/$dst.gz" && saved=$((saved + 1))   # sudo: srsue/gnb run as root
  done
  cp "$UE_CFG" "$GNB_CFG" "$dest/" 2>/dev/null
  echo "$stamp" > "$LOGS/.last_saved"
  : > "$LOGS/gnb_consola.log" 2>/dev/null
  : > "$LOGS/ue_consola.log" 2>/dev/null

  # Keep only the newest $KEEP sessions
  ls -1d "$ARCHIVE"/*/ 2>/dev/null | sort | head -n -"$KEEP" | xargs -r rm -rf
  green "Session logs saved: $dest ($saved logs, $(du -sh "$dest" | cut -f1))"
}

# --- start ---------------------------------------------------------------------------------------

start_core() {
  require ocudu "OCUDU docker folder (with docker-compose.yml)" NEMOTEL_OCUDU_DOCKER "$OCUDU" "[[ -f '$OCUDU/docker-compose.yml' ]]"
  sudo -v || fail "sudo is needed"

  step "Starting the 5G core (Open5GS)"
  (cd "$OCUDU" && sudo docker compose up -d "$CORE_SERVICE") || fail "docker compose up $CORE_SERVICE failed in $OCUDU (service name: NEMOTEL_CORE_SERVICE)"
  wait_for 30 "[[ \$(sudo docker inspect -f '{{.State.Running}}' $CORE) == true ]]" \
    || fail "the core container $CORE is not running (container name: NEMOTEL_CORE_CONTAINER)"
  # Give the AMF time to open N2 (38412) before the gNB tries to connect
  sleep 10
  green "Core up"

  step "Starting monitoring (Telegraf, InfluxDB, Grafana)"
  if [[ -f "$OCUDU/$UI_COMPOSE" ]]; then
    (cd "$OCUDU" && sudo docker compose -f "$UI_COMPOSE" up -d) || fail "docker compose -f $UI_COMPOSE up failed"
    wait_for 30 "ip -4 -o addr show | grep -qw $METRICS_IP" \
      && green "Metrics network $METRICS_IP ready" \
      || fail "the $METRICS_IP network did not appear (the gNB metrics WebSocket needs it)"
  else
    yellow "No $UI_COMPOSE in $OCUDU: monitoring not started (set NEMOTEL_UI_COMPOSE if it has another name)"
  fi

  step "Host route to the UEs and UE namespace"
  sudo ip route replace "$UE_SUBNET" via "$CORE_IP" && green "Route $UE_SUBNET via $CORE_IP"
  ip netns list | grep -qw "$NETNS" || sudo ip netns add "$NETNS"
  green "Namespace $NETNS ready"
}

start_ran() {
  require gnb_cfg "gNB config (gnb_zmq.yaml)" NEMOTEL_GNB_CONFIG "$GNB_CFG" "[[ -f '$GNB_CFG' ]]"
  require ue_cfg "UE config (ue_zmq.conf)" NEMOTEL_UE_CONFIG "$UE_CFG" "[[ -f '$UE_CFG' ]]"
  require gnb "gNB binary" NEMOTEL_GNB_BIN "$GNB_BIN" "bin_ok '$GNB_BIN'"
  require srsue "srsUE binary" NEMOTEL_SRSUE_BIN "$UE_BIN" "bin_ok '$UE_BIN'"
  mkdir -p "$LOGS"
  if pgrep -x "$GNB_PROC" >/dev/null || pgrep -x "$UE_PROC" >/dev/null; then
    fail "$GNB_PROC or $UE_PROC is already running: run $0 stop first"
  fi

  save_session   # logs of a previous session that was not stopped with ./lab.sh stop

  step "Starting the gNB"
  local glog="$LOGS/gnb_consola.log"
  : > "$glog"
  start_bg gnb "'$GNB_BIN' -c '$GNB_CFG'" "$glog"
  # N2 is up when the gNB has an SCTP association on port 38412 (or it prints "Connected to AMF")
  if wait_for 60 "sudo ss -Sn | grep -q 38412 || grep -q 'Connected to AMF' '$glog'"; then
    green "gNB connected to the AMF (N2 up)"
  else
    red "The gNB did not connect to the AMF in 60 s. gNB running: $(pgrep -x "$GNB_PROC" >/dev/null && echo yes || echo no)"
    red "Last lines of $glog:"
    tail -n 15 "$glog"
    exit 1
  fi

  # Telegraf does not reconnect by itself to the gNB WebSocket: restart it now that the gNB is up
  local telegraf
  telegraf=$(sudo docker ps --format '{{.Names}}' | grep -i telegraf | head -n1)
  if [[ -n "$telegraf" ]]; then
    sudo docker restart "$telegraf" >/dev/null && green "Telegraf restarted ($telegraf)"
  fi

  step "Starting the UE"
  local ulog="$LOGS/ue_consola.log"
  : > "$ulog"
  start_bg ue "'$UE_BIN' '$UE_CFG'" "$ulog"
  if wait_for 60 '[[ -n "$(ue_ip)" ]]'; then
    green "UE registered, IP $(ue_ip)"
  else
    red "The UE got no IP in 60 s. Last lines of $ulog:"
    tail -n 15 "$ulog"
    exit 1
  fi

  step "UE default route and Internet access"
  sudo ip netns exec "$NETNS" ip route replace default via "$UE_GW" dev tun_srsue \
    && green "UE default route via $UE_GW"
  sudo sysctl -qw net.ipv4.ip_forward=1
  local wan
  wan=$(wan_if)
  if [[ -n "$wan" ]]; then
    sudo iptables -t nat -C POSTROUTING -o "$wan" -j MASQUERADE 2>/dev/null \
      || sudo iptables -t nat -A POSTROUTING -o "$wan" -j MASQUERADE
    echo "$wan" > "$RUN/nat_if"
    green "NAT on $wan"
  fi

  step "Quick test: UE -> core"
  if sudo ip netns exec "$NETNS" ping -c 2 -W 2 "$CORE_IP" >/dev/null; then
    green "Ping UE -> $CORE_IP OK"
  else
    red "Ping UE -> $CORE_IP failed"
  fi
}

# --- stop ----------------------------------------------------------------------------------------

stop_all() {
  sudo -v || fail "sudo is needed"
  step "Stopping UE and gNB"
  stop_proc "$UE_PROC"
  stop_proc "$GNB_PROC"
  stop_bg ue
  stop_bg gnb
  pgrep -f '[i]perf3' >/dev/null && sudo pkill -f '[i]perf3' && green "iperf3 stopped"

  step "Saving the session's logs"
  save_session

  step "Stopping containers"
  if [[ -f "$OCUDU/docker-compose.yml" ]]; then
    [[ -f "$OCUDU/$UI_COMPOSE" ]] && (cd "$OCUDU" && sudo docker compose -f "$UI_COMPOSE" down) && green "Monitoring stopped"
    (cd "$OCUDU" && sudo docker compose down) && green "Core stopped"
  else
    explain_missing ocudu "OCUDU docker folder (containers not stopped)" NEMOTEL_OCUDU_DOCKER "$OCUDU"
    sudo docker stop "$CORE" >/dev/null 2>&1 && green "Core container $CORE stopped"
  fi

  step "Removing routes, namespace and NAT"
  ip netns list | grep -qw "$NETNS" && sudo ip netns del "$NETNS" && green "Namespace $NETNS removed"
  sudo ip route del "$UE_SUBNET" 2>/dev/null && green "Route $UE_SUBNET removed"
  local wan
  wan=$(cat "$RUN/nat_if" 2>/dev/null || wan_if)
  if [[ -n "$wan" ]] && sudo iptables -t nat -C POSTROUTING -o "$wan" -j MASQUERADE 2>/dev/null; then
    sudo iptables -t nat -D POSTROUTING -o "$wan" -j MASQUERADE && green "NAT on $wan removed"
  fi
  rm -rf "$RUN"
  echo
  status
}

# --- status and config ---------------------------------------------------------------------------

status() {
  step "Status"
  local ok="\033[32mrunning\033[0m" no="\033[31mstopped\033[0m"
  printf 'gNB:        %b\n' "$(pgrep -x "$GNB_PROC" >/dev/null && echo "$ok" || echo "$no")"
  printf 'UE:         %b\n' "$(pgrep -x "$UE_PROC" >/dev/null && echo "$ok" || echo "$no")"
  local ip
  ip=$(ue_ip)
  printf 'UE IP:      %s\n' "${ip:-—}"
  printf 'N2 (SCTP):  %b\n' "$(sudo ss -Sn 2>/dev/null | grep -q 38412 && echo "\033[32mconnected\033[0m" || echo "$no")"
  printf 'Namespace:  %s\n' "$(ip netns list | grep -qw "$NETNS" && echo "$NETNS" || echo —)"
  printf 'Route:      %s\n' "$(ip route show "$UE_SUBNET" | head -n1 || true)"
  echo "Containers:"
  local c
  c=$(sudo docker ps --format '  {{.Names}}  ({{.Status}})')
  echo "${c:-  none}"
}

show_config() {
  step "Settings"
  echo "nemotel.env:  ${ENV_FILE:-none found (looked in \$NEMOTEL_ENV, $SCRIPT_DIR, ${REPO_ROOT:-?}, $USER_HOME/.config/nemotel)}"
  echo "Lab user:     $LAB_USER ($USER_HOME)"
  echo "Lab folder:   $LAB"
  local missing=0
  line() {  # line NAME LABEL VARIABLE VALUE TEST
    local name=$1 label=$2 var=$3 value=$4 test=$5 mark
    if eval "$test" >/dev/null 2>&1; then mark="\033[32mok\033[0m"; else mark="\033[31mNOT FOUND\033[0m"; missing=1; fi
    printf '%-14s %b  %s  [%s]\n' "$label" "$mark" "$value" "${FROM[$name]:-$var}"
    if ! eval "$test" >/dev/null 2>&1 && [[ "${FROM[$name]:-}" == "searched" ]]; then
      echo "               searched in: ${SEARCHED[$name]} -> set $var in nemotel.env"
    fi
  }
  line gnb_cfg "gNB config" NEMOTEL_GNB_CONFIG "$GNB_CFG" "[[ -f '$GNB_CFG' ]]"
  line ue_cfg "UE config" NEMOTEL_UE_CONFIG "$UE_CFG" "[[ -f '$UE_CFG' ]]"
  line ocudu "OCUDU docker" NEMOTEL_OCUDU_DOCKER "$OCUDU" "[[ -f '$OCUDU/docker-compose.yml' ]]"
  line gnb "gNB binary" NEMOTEL_GNB_BIN "$GNB_BIN" "bin_ok '$GNB_BIN'"
  line srsue "srsUE binary" NEMOTEL_SRSUE_BIN "$UE_BIN" "bin_ok '$UE_BIN'"
  printf '%-14s %s\n' "Logs" "$LOGS" "UE log" "$(ue_log_path)" "gNB log" "$(gnb_log_path)" "Saved sessions" "$ARCHIVE" \
    "Core" "container $CORE, compose service $CORE_SERVICE" "Monitoring" "$UI_COMPOSE" "UE namespace" "$NETNS" \
    "Addresses" "core $CORE_IP, UEs $UE_SUBNET via $UE_GW, metrics $METRICS_IP"
  return $missing
}

CMD="${1:-}"
case "$CMD" in
  start)  start_core; start_ran; status
          echo; green "Lab up. Grafana: http://127.0.0.1:3300   Logs: $LOGS/gnb_consola.log, $LOGS/ue_consola.log" ;;
  core)   start_core; status
          echo; green "Core and Grafana up, no gNB/UE (start them from NEMOTEL or with $0 start)." ;;
  stop)   stop_all ;;
  status) status ;;
  config) show_config ;;
  *)      echo "Usage: $0 start | core | stop | status | config"; exit 1 ;;
esac
