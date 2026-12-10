"""Sesiones guardadas: sus intentos de registro pasan al historial de Seguridad UE. Solo lectura.

`scripts/lab.sh` guarda cada sesión al parar el gNB o todo el laboratorio (módulo Laboratorio), y la pestaña
Logs las enseña («Sesiones guardadas»). Aquí solo se leen sus logs del UE para que el historial no pierda
registros aunque NEMOTEL no estuviera abierto durante la sesión:

    <Logs>/old/2026-12-10_183012/
        ue_ue1.log.gz         log de srsue de cada UE (ue.log.gz en las sesiones guardadas antes)
        ue_zmq.conf           su configuración (de aquí sale el IMSI)

Cada intento lleva como evidencia sus líneas en el fichero guardado (con su número de línea).
"""

import gzip
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .collectors import registros_ue

SESION = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{6}$")
LOG_UE = re.compile(r"^ue(_[A-Za-z0-9_-]+)?\.log(\.gz)?$")
MAX_BYTES = 50_000_000  # como mucho se leen 50 MB (ya descomprimidos) de cada fichero


def leer(ruta: Path) -> registros_ue.Lineas:
    """Líneas de un fichero, comprimido (.gz) o no, numeradas desde la primera."""
    try:
        abrir = gzip.open if ruta.suffix == ".gz" else open
        with abrir(ruta, "rb") as f:
            return registros_ue.Lineas(f.read(MAX_BYTES).decode("utf-8", "replace").splitlines(), ruta=ruta, primera=1)
    except (OSError, EOFError):
        return registros_ue.Lineas(ruta=ruta)


def fin_de_sesion(nombre: str) -> datetime:
    """«2026-12-10_183012» (hora local del equipo) → fecha con zona."""
    return datetime.strptime(nombre, "%Y-%m-%d_%H%M%S").astimezone()


@dataclass
class Resumen:
    intentos: list


class Archivo:
    def __init__(self, carpeta: Path):
        self.carpeta = Path(carpeta)
        self._cache: dict[str, tuple[tuple, Resumen]] = {}

    def _sesion(self, sesion: str) -> Path | None:
        if not SESION.match(sesion):
            return None
        ruta = self.carpeta / sesion
        return ruta if ruta.is_dir() else None

    def ids(self) -> list[str]:
        """Las sesiones guardadas, de la más reciente a la más antigua."""
        try:
            return sorted((d.name for d in self.carpeta.iterdir() if d.is_dir() and SESION.match(d.name)), reverse=True)
        except OSError:
            return []

    def _logs_ue(self, sesion: str) -> list[Path]:
        carpeta = self._sesion(sesion)
        if carpeta is None:
            return []
        return sorted(f for f in carpeta.iterdir() if f.is_file() and LOG_UE.match(f.name))

    def resumen(self, sesion: str) -> Resumen:
        """Los intentos de registro de los logs del UE de la sesión (se recuerda mientras no cambien)."""
        rutas = self._logs_ue(sesion)
        clave = tuple((r.name, r.stat().st_mtime, r.stat().st_size) for r in rutas)
        guardado = self._cache.get(sesion)
        if guardado and guardado[0] == clave:
            return guardado[1]
        intentos = []
        for ruta in rutas:
            lineas = leer(ruta)
            # El final de la sesión es la última marca de tiempo del log: un intento abierto más de 2 minutos
            # antes de esa marca cuenta como «sin respuesta», como en directo
            marcas = [m[0] for m in registros_ue._mensajes(lineas)]
            if marcas:
                intentos += registros_ue.intentos(lineas, marcas[-1])
        resumen = Resumen(intentos=sorted(intentos, key=lambda i: i.inicio))
        self._cache[sesion] = (clave, resumen)
        return resumen

    def imsi(self, sesion: str) -> str | None:
        carpeta = self._sesion(sesion)
        if carpeta is None:
            return None
        for conf in sorted(carpeta.glob("ue_zmq*.conf")):
            imsi = registros_ue.imsi_de_config(conf)
            if imsi:
                return imsi
        return None
