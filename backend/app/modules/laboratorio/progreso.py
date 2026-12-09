"""Lee el progreso que escribe scripts/lab.sh en $NEMOTEL_CONTROL_DIR/estado.json.

El script lo actualiza en cada paso (esperando la contraseña, en curso, ok o error). Aquí solo se lee, y se
detecta una acción que quedó a medias porque la terminal se cerró (el proceso del script ya no existe).
"""

import json
import os
from pathlib import Path

from .schemas import Progreso

PENDIENTES = {Progreso.esperando_clave, Progreso.en_curso}


def carpeta_control(env: dict[str, str] | None = None) -> Path:
    """La misma carpeta que usa el script (privada del usuario)."""
    env = os.environ if env is None else env
    if env.get("NEMOTEL_CONTROL_DIR"):
        return Path(env["NEMOTEL_CONTROL_DIR"])
    base = env.get("XDG_RUNTIME_DIR") or "/tmp"
    return Path(base) / f"nemotel-control-{os.getuid()}"


def script_vivo(pid: int, proc: Path = Path("/proc")) -> bool:
    """¿Sigue en marcha ese proceso y es el script de control? (el PID podría haberse reutilizado)"""
    try:
        return b"lab.sh" in (proc / str(pid) / "cmdline").read_bytes()
    except OSError:
        return False


def leer(carpeta: Path | None = None, vivo=script_vivo) -> dict | None:
    """El estado de la última acción, o None si no hay ninguno. Una acción que quedó a medias sin
    proceso se devuelve como error (la terminal se cerró)."""
    ruta = (carpeta or carpeta_control()) / "estado.json"
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        progreso = Progreso(datos["estado"])
    except (OSError, ValueError, KeyError):
        return None
    if progreso in PENDIENTES and not vivo(int(datos.get("pid", 0))):
        cancelada = progreso is Progreso.esperando_clave
        datos["estado"] = Progreso.error.value
        datos["mensaje"] = (
            "Se cerró la terminal sin introducir la contraseña: no se ha hecho nada"
            if cancelada
            else "Se cerró la terminal antes de terminar: revisa cómo ha quedado el laboratorio"
        )
    return datos
