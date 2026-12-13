"""Lee cómo está el laboratorio sin privilegios: ¿corre el core? ¿y el gNB, el UE? ¿hay asociación N2?

Solo pregunta (docker inspect, pgrep, ss); nunca cambia nada. Lo que no se puede comprobar devuelve None.
"""

import subprocess
from collections.abc import Callable

Sh = Callable[[list[str]], tuple[int, str]]


def sh_real(orden: list[str], timeout: float = 10) -> tuple[int, str]:
    """Ejecuta una orden SIN shell (lista de argumentos). Devuelve (código, salida)."""
    try:
        r = subprocess.run(orden, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return 127, ""
    return r.returncode, (r.stdout + r.stderr).strip()


def core_en_marcha(contenedor: str, sh: Sh = sh_real) -> bool | None:
    codigo, salida = sh(["docker", "inspect", "-f", "{{.State.Running}}", contenedor])
    if codigo == 0:
        return salida.strip() == "true"
    return False if "no such" in salida.lower() else None  # None: no se pudo preguntar a docker


def proceso_vivo(nombre: str, sh: Sh = sh_real) -> bool | None:
    """pgrep -x compara el nombre exacto (Linux lo corta a 15 caracteres)."""
    codigo, _salida = sh(["pgrep", "-x", nombre[:15]])
    if codigo == 127:
        return None  # no existe pgrep o no se pudo ejecutar
    return codigo == 0


def n2_conectado(sh: Sh = sh_real) -> bool | None:
    codigo, salida = sh(["ss", "-Sn"])
    if codigo == 127:
        return None
    return "38412" in salida


def linea_viva(linea: str, sh: Sh = sh_real) -> bool | None:
    """¿Hay un proceso cuya línea de órdenes completa es exactamente esta? Así cada srsue se reconoce por su
    configuración («srsue /ruta/ue.conf») y no se confunde con otro."""
    codigo, _salida = sh(["pgrep", "-f", "-x", linea])
    if codigo == 127:
        return None
    return codigo == 0
