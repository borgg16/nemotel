# shellcheck shell=bash
# Carga nemotel.env: líneas NEMOTEL_VARIABLE=valor que se leen como texto (no se ejecuta nada). Lo usan
# scripts/arrancar.sh y scripts/lab.sh, así que el portal y el control del laboratorio ven la misma
# configuración en nativo y en una máquina virtual.
#
# Se busca en $NEMOTEL_ENV, en la raíz del repositorio y en ~/.config/nemotel/nemotel.env (el primero que
# exista). Una variable ya definida al lanzar el script gana a la del fichero. NEMOTEL_ENV=ninguno no carga nada.
#
#   RAIZ=<raíz del repositorio> CASA=<carpeta personal> source scripts/nemotel-env.sh

cargar_env() {
  local f linea clave valor
  [ "${NEMOTEL_ENV:-}" = ninguno ] && return 0 # las pruebas no leen el nemotel.env del equipo
  for f in "${NEMOTEL_ENV:-}" "$RAIZ/nemotel.env" "$CASA/.config/nemotel/nemotel.env"; do
    [ -n "$f" ] && [ -f "$f" ] || continue
    while IFS= read -r linea || [ -n "$linea" ]; do
      linea="${linea%%#*}"
      linea="${linea#"${linea%%[![:space:]]*}"}"
      linea="${linea%"${linea##*[![:space:]]}"}"
      # Solo variables NEMOTEL_*: así el fichero no puede fijar PATH, LD_PRELOAD o BASH_ENV (con sudo, como root)
      [[ "$linea" =~ ^(export[[:space:]]+)?(NEMOTEL_[A-Z0-9_]*)=(.*)$ ]] || continue
      clave=${BASH_REMATCH[2]}
      valor=${BASH_REMATCH[3]}
      valor="${valor%\"}"; valor="${valor#\"}"; valor="${valor%\'}"; valor="${valor#\'}"
      [[ "$valor" == "~" || "$valor" == "~/"* ]] && valor="$CASA${valor:1}" # «~» es la carpeta del usuario, también con sudo
      [ -z "${!clave+x}" ] && export "$clave=$valor"
    done < "$f"
    export NEMOTEL_ENV_FILE="$f"
    return 0
  done
  return 0
}
cargar_env
