"""Carga el fichero `.env` de la raíz del repositorio en el entorno.

Así los ajustes (NEMOTEL_*) se escriben una vez en un fichero y valen igual con scripts/arrancar.sh,
con uvicorn directamente y con `sudo` (que no pasa las variables de la sesión). Plantilla:
`.env.example`. El `.env` no se sube al repositorio (puede llevar tokens).

Reglas:
  - Líneas `CLAVE=valor`; también `export CLAVE=valor`. Las vacías y las que empiezan por `#` se ignoran.
  - El valor puede ir entre comillas simples o dobles; sin comillas, un ` #` empieza un comentario.
  - **Lo que ya está en el entorno manda**: `NEMOTEL_X=1 scripts/arrancar.sh` gana al `.env`.
  - NEMOTEL_ENV_FILE elige otro fichero; vacío, no se carga ninguno (lo usan las pruebas).

Sin dependencias: no hace falta python-dotenv para esto.
"""

import os
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]  # nemotel/
_LINEA = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$")


def _valor(crudo: str) -> str:
    if len(crudo) >= 2 and crudo[0] == crudo[-1] and crudo[0] in "\"'":
        return crudo[1:-1]
    return re.split(r"\s+#", crudo, maxsplit=1)[0].strip()


def leer_env(ruta: Path) -> dict[str, str]:
    """Las variables de un fichero .env (sin aplicarlas)."""
    variables = {}
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        if not linea.strip() or linea.lstrip().startswith("#"):
            continue
        m = _LINEA.match(linea)
        if m:
            variables[m.group(1)] = _valor(m.group(2))
    return variables


def cargar_env(ruta: Path | None = None) -> Path | None:
    """Aplica el .env al entorno sin pisar lo que ya hay. Devuelve el fichero cargado, o None."""
    if ruta is None:
        elegido = os.environ.get("NEMOTEL_ENV_FILE")
        if elegido == "":
            return None
        ruta = Path(elegido).expanduser() if elegido else RAIZ / ".env"
    if not ruta.is_file():
        return None
    for clave, valor in leer_env(ruta).items():
        os.environ.setdefault(clave, valor)
    return ruta
