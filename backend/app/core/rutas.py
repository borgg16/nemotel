"""Dónde está el laboratorio en este equipo: las mismas variables y valores por defecto que `scripts/lab.sh`.

    NEMOTEL_LAB_DIR     carpeta del laboratorio (por defecto ~/arm si existe; si no, la carpeta personal)
    NEMOTEL_LAB_CONFIG  configuraciones (por defecto <lab>/Config)
    NEMOTEL_LAB_LOGS    registros (por defecto <lab>/Logs)

Se ponen en nemotel.env (ver nemotel.env.example): así funciona igual en nativo y en una máquina virtual.
"""

import os
from pathlib import Path


def _primera(*rutas: Path) -> Path:
    return next((r for r in rutas if r.is_dir()), rutas[0])


def carpeta_lab(env: dict[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    if env.get("NEMOTEL_LAB_DIR"):
        return Path(os.path.expanduser(env["NEMOTEL_LAB_DIR"]))
    casa = Path(env.get("HOME") or Path.home())
    return _primera(casa / "arm", casa / "ARM", casa)


def carpeta_config(env: dict[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    return Path(os.path.expanduser(env["NEMOTEL_LAB_CONFIG"])) if env.get("NEMOTEL_LAB_CONFIG") else carpeta_lab(env) / "Config"


def carpeta_logs(env: dict[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    return Path(os.path.expanduser(env["NEMOTEL_LAB_LOGS"])) if env.get("NEMOTEL_LAB_LOGS") else carpeta_lab(env) / "Logs"
