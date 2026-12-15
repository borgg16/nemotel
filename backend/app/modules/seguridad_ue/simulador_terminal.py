"""El simulador de ataques cuando el portal no tiene sudo: scripts/simular.sh en una terminal.

Igual que el módulo Laboratorio: la API no tiene privilegios. Al pulsar «Iniciar simulación» abre en el equipo
una terminal con los valores elegidos en la página, y es ahí donde se escribe la contraseña de sudo (nunca pasa
por la API). El script escribe su progreso en la carpeta de control y aquí solo se lee.

Para pararla basta con dejar el fichero `simulador.parar`: lo recoge el propio script, que es quien la lanzó.
"""

import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from ..laboratorio import terminal
from ..laboratorio.progreso import carpeta_control, script_vivo

HUECO_S = 15  # lo que se espera a que el script escriba su estado tras abrir la terminal
PENDIENTES = ("esperando_clave", "en_curso")


def script_simular() -> Path:
    """scripts/simular.sh del repositorio."""
    return Path(__file__).resolve().parents[4] / "scripts" / "simular.sh"


class SimuladorTerminal:
    def __init__(self, carpeta: Path | None = None, abrir=terminal.abrir_script,
                 no_disponible=terminal.motivo_no_disponible,
                 vivo=lambda pid: script_vivo(pid, nombre=b"simular.sh"), reloj=time.monotonic):
        self._carpeta = carpeta
        self._abrir = abrir
        self._no_disponible = no_disponible
        self._vivo = vivo
        self._reloj = reloj
        self._peticion: tuple[float, str] | None = None  # (reloj, hora ISO) de la última petición
        self._cerrojo = threading.Lock()

    def _ruta(self, nombre: str) -> Path:
        return (self._carpeta or carpeta_control()) / nombre

    def motivo(self) -> str | None:
        """Por qué no se puede abrir la terminal, o None si se puede."""
        return self._no_disponible(script_simular())

    def estado(self) -> dict:
        """{estado, mensaje, …} de la simulación en curso o de la última; {} si no ha habido ninguna."""
        datos = self._leer()
        if self._peticion and (not datos or datos.get("inicio", "") < self._peticion[1]):
            if self._reloj() - self._peticion[0] < HUECO_S:  # el script aún no ha escrito nada
                return {"estado": "esperando_clave", "mensaje": "Abriendo la terminal…"}
            return {"estado": "error", "mensaje": "La terminal no llegó a lanzar la simulación: no se ha hecho nada"}
        return datos

    def _leer(self) -> dict:
        try:
            datos = json.loads(self._ruta("simulador.json").read_text(encoding="utf-8"))
            estado, pid = datos["estado"], int(datos.get("pid", 0))
        except (OSError, ValueError, KeyError, TypeError):
            return {}
        if estado in PENDIENTES and not self._vivo(pid):
            datos["estado"] = "error"
            datos["mensaje"] = (
                "Se cerró la terminal sin introducir la contraseña: no se ha hecho nada"
                if estado == "esperando_clave"
                else "Se cerró la terminal antes de terminar: la simulación se ha interrumpido"
            )
        return datos

    @property
    def activo(self) -> bool:
        return self.estado().get("estado") in PENDIENTES

    def salida(self) -> str:
        """Lo que escribió iperf3 (evidencia del resultado)."""
        try:
            return self._ruta("simulador.salida").read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            return ""

    def lanzar(self, argumentos: list[str]) -> terminal.Lanzamiento | None:
        """Abre la terminal. None si ya hay una simulación en curso."""
        with self._cerrojo:
            if self.activo:
                return None
            iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            resultado = self._abrir(script_simular(), argumentos)
            if resultado.ok:
                self._peticion = (self._reloj(), iso)
            return resultado

    def parar(self) -> bool:
        """Pide al script que detenga la simulación. False si no hay ninguna."""
        if not self.activo:
            return False
        self._ruta("simulador.parar").touch()
        return True
