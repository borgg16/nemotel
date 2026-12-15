"""Abre una terminal en el equipo que ejecuta scripts/lab.sh, donde se escribe la contraseña de sudo.

Por qué una terminal: arrancar y parar gnb, srsue y el core exige privilegios. En vez de ejecutar toda la
API como root, la API no tiene ninguno y cada acción abre una terminal que pide la contraseña de sudo (el
script la pide siempre). Quien solo tiene acceso a la página no puede actuar, y la contraseña nunca pasa por la API.

Seguridad de lo que se lanza: es una lista de argumentos (sin shell), el script es el del repositorio (no
viene de la petición) y la acción es un valor de una lista cerrada (`Accion`).
"""

import os
import shutil
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .schemas import Accion

TITULO = "NEMOTEL · control del laboratorio"

# Cada emulador de terminal pasa de una forma distinta el comando que debe ejecutar
EMULADORES: list[tuple[str, Callable[[str, list[str]], list[str]]]] = [
    ("gnome-terminal", lambda exe, cmd: [exe, f"--title={TITULO}", "--", *cmd]),
    # La terminal por defecto de Fedora desde la 41 (y de GNOME): a veces es la única instalada
    ("ptyxis", lambda exe, cmd: [exe, "--new-window", "-T", TITULO, "--", *cmd]),
    ("konsole", lambda exe, cmd: [exe, "-e", *cmd]),
    ("xfce4-terminal", lambda exe, cmd: [exe, f"--title={TITULO}", "-x", *cmd]),
    ("xterm", lambda exe, cmd: [exe, "-T", TITULO, "-e", *cmd]),
    ("x-terminal-emulator", lambda exe, cmd: [exe, "-e", *cmd]),
]


def script_lab() -> Path:
    """scripts/lab.sh del repositorio."""
    return Path(__file__).resolve().parents[4] / "scripts" / "lab.sh"


def hay_pantalla(env: dict[str, str] | None = None) -> bool:
    env = os.environ if env is None else env
    return bool(env.get("DISPLAY") or env.get("WAYLAND_DISPLAY"))


@dataclass(frozen=True)
class Lanzamiento:
    ok: bool
    mensaje: str


def comando_manual(script: Path, argumentos: list[str]) -> str:
    return " ".join([str(script), *argumentos])


def motivo_no_disponible(
    script: Path | None = None, buscar: Callable[[str], str | None] | None = None, env: dict[str, str] | None = None
) -> str | None:
    """Por qué no se puede abrir una terminal, o None si se puede."""
    buscar = buscar or shutil.which  # al llamar (no al definir): así las pruebas pueden sustituir shutil.which
    script = script or script_lab()
    if not script.is_file() or not os.access(script, os.X_OK):
        return f"Falta scripts/{script.name} o no es ejecutable ({script})."
    if not hay_pantalla(env):
        return "No hay sesión gráfica en el equipo donde corre el backend: abre una terminal tú y ejecuta " f"scripts/{script.name}."
    if not any(buscar(nombre) for nombre, _ in EMULADORES):
        return "No se encuentra ninguna terminal gráfica (gnome-terminal, ptyxis, konsole, xfce4-terminal o xterm)."
    return None


def abrir_terminal(
    accion: Accion,
    script: Path | None = None,
    buscar: Callable[[str], str | None] | None = None,
    lanzar: Callable[..., subprocess.Popen] = subprocess.Popen,
    env: dict[str, str] | None = None,
    espera_fallo_s: float = 1.0,
    reloj: Callable[[], float] = time.monotonic,
    dormir: Callable[[float], None] = time.sleep,
    ue: str | None = None,
) -> Lanzamiento:
    """Lanza la terminal con `scripts/lab.sh <acción> [ue]`. No espera a que termine: el progreso lo lee la API."""
    return abrir_script(script or script_lab(), [accion.value, *([ue] if ue else [])], buscar=buscar, lanzar=lanzar,
                        env=env, espera_fallo_s=espera_fallo_s, reloj=reloj, dormir=dormir)


def abrir_script(
    script: Path,
    argumentos: list[str],
    buscar: Callable[[str], str | None] | None = None,
    lanzar: Callable[..., subprocess.Popen] = subprocess.Popen,
    env: dict[str, str] | None = None,
    espera_fallo_s: float = 1.0,
    reloj: Callable[[], float] = time.monotonic,
    dormir: Callable[[float], None] = time.sleep,
) -> Lanzamiento:
    """Lanza la terminal con un script del repositorio y argumentos ya validados (lista, sin shell)."""
    buscar = buscar or shutil.which
    motivo = motivo_no_disponible(script, buscar, env)
    if motivo:
        return Lanzamiento(False, f"{motivo} Para hacerlo a mano: {comando_manual(script, argumentos)}")
    comando = [str(script), *argumentos]
    for nombre, construir in EMULADORES:
        ruta = buscar(nombre)
        if not ruta:
            continue
        try:
            proceso = lanzar(
                construir(ruta, comando),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,  # la terminal sigue viva aunque se reinicie el backend
                env=env,
            )
        except OSError:
            continue
        fin = reloj() + espera_fallo_s
        while reloj() < fin:  # si el emulador falla nada más arrancar, se prueba el siguiente
            codigo = proceso.poll()
            if codigo is not None:
                break
            dormir(0.05)
        else:
            codigo = None
        if codigo not in (None, 0):
            continue
        return Lanzamiento(True, "Se ha abierto una terminal en el equipo: introduce tu contraseña de sudo para continuar.")
    return Lanzamiento(False, f"No se pudo abrir ninguna terminal. Para hacerlo a mano: {comando_manual(script, argumentos)}")
