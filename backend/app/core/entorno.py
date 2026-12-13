"""Carga nemotel.env en el entorno: la misma configuración que lee scripts/nemotel-env.sh.

scripts/arrancar.sh y scripts/lab.sh cargan nemotel.env con scripts/nemotel-env.sh. Este módulo hace lo
mismo desde el backend, para que valga igual si se arranca uvicorn directamente o se lanza la
evaluación del asistente (scripts/evaluar_asistente.sh). Plantilla: nemotel.env.example. Las mismas reglas:

  - Se busca en $NEMOTEL_ENV, en la raíz del repositorio (nemotel.env) y en ~/.config/nemotel/nemotel.env;
    se carga el primero que exista. NEMOTEL_ENV=ninguno no carga nada (lo usan las pruebas).
  - Solo líneas NEMOTEL_VARIABLE=valor (también con `export`); el resto se ignora. Un `#` empieza un
    comentario; el valor puede ir entre comillas.
  - «~» es la carpeta personal del usuario, también con sudo (la de quien lanzó sudo, nunca la de root).
  - **Lo que ya está en el entorno manda**: `NEMOTEL_X=1 scripts/arrancar.sh` gana al fichero.
  - NEMOTEL_ENV_FILE queda con la ruta del fichero cargado (lo enseña Seguridad UE).

Compatibilidad: si no hay ningún nemotel.env, se lee el `.env` de la raíz, el fichero que usaba antes el
asistente. Sin dependencias: no hace falta python-dotenv para esto.
"""

import os
import pwd
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]  # nemotel/
_LINEA = re.compile(r"^\s*(?:export\s+)?(NEMOTEL_[A-Z0-9_]*)\s*=\s*(.*?)\s*$")


def carpeta_personal() -> Path:
    """La carpeta personal de quien lanzó el backend, también si lo hizo con sudo."""
    usuario = os.environ.get("NEMOTEL_USER") or os.environ.get("SUDO_USER")
    if usuario:
        try:
            return Path(pwd.getpwnam(usuario).pw_dir)
        except KeyError:
            pass
    return Path.home()


def _valor(crudo: str, casa: Path) -> str:
    if len(crudo) >= 2 and crudo[0] == crudo[-1] and crudo[0] in "\"'":
        valor = crudo[1:-1]
    else:
        valor = crudo.split("#", 1)[0].strip()
    if valor == "~" or valor.startswith("~/"):
        valor = str(casa) + valor[1:]
    return valor


def leer_env(ruta: Path, casa: Path | None = None) -> dict[str, str]:
    """Las variables NEMOTEL_* de un fichero (sin aplicarlas)."""
    casa = casa or carpeta_personal()
    variables = {}
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        if not linea.strip() or linea.lstrip().startswith("#"):
            continue
        m = _LINEA.match(linea)
        if m:
            variables[m.group(1)] = _valor(m.group(2), casa)
    return variables


def candidatos() -> list[Path]:
    """Dónde se busca la configuración, en orden (el primero que exista)."""
    elegido = os.environ.get("NEMOTEL_ENV")
    rutas = [Path(elegido).expanduser()] if elegido else []
    rutas += [RAIZ / "nemotel.env", carpeta_personal() / ".config" / "nemotel" / "nemotel.env"]
    return rutas + [RAIZ / ".env"]  # el fichero de antes del asistente, por compatibilidad


def cargar_env(ruta: Path | None = None) -> Path | None:
    """Aplica la configuración al entorno sin pisar lo que ya hay. Devuelve el fichero cargado, o None."""
    if ruta is None:
        if os.environ.get("NEMOTEL_ENV") == "ninguno":
            return None
        ruta = next((r for r in candidatos() if r.is_file()), None)
    if ruta is None or not ruta.is_file():
        return None
    for clave, valor in leer_env(ruta).items():
        os.environ.setdefault(clave, valor)
    os.environ.setdefault("NEMOTEL_ENV_FILE", str(ruta))
    return ruta
