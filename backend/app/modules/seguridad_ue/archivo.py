"""Sesiones guardadas por lab.sh, para analizarlas desde la pantalla. Solo lectura.

Al parar el laboratorio, `lab.sh stop` guarda cada sesión en una carpeta con la fecha y hora en
que terminó (hora local del equipo):

    ~/ARM/Logs/old/2026-12-03_203612/
        ue.log.gz            log de srsue (de aquí salen los intentos de registro)
        gnb.log.gz           log del gNB, si su configuración lo escribe en un fichero
        ue_consola.log.gz    lo que srsue y el gNB sacaron por pantalla
        gnb_consola.log.gz
        ue_zmq.conf          copia de la configuración usada en la sesión
        gnb_zmq.yaml

Así el historial no pierde registros aunque NEMOTEL no estuviera abierto durante la sesión:
los intentos de cada ue.log guardado se pasan al historial (sin duplicar los que ya estaban).
"""

import gzip
import os
import re
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .collectors import registros_ue

SESION = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{6}$")
NOMBRE = re.compile(r"^[A-Za-z0-9_.-]+$")
# Líneas que merece la pena mirar primero: errores y avisos de srsRAN ([E], [W]) y fallos típicos
PROBLEMA = re.compile(r"\[[EW]\]|error|fail|reject|could not|timeout|unable", re.IGNORECASE)
MAX_BYTES = 50_000_000  # como mucho se leen 50 MB (ya descomprimidos) de cada fichero


def leer(ruta: Path) -> list[str]:
    """Líneas de un fichero, comprimido (.gz) o no."""
    try:
        abrir = gzip.open if ruta.suffix == ".gz" else open
        with abrir(ruta, "rb") as f:
            return f.read(MAX_BYTES).decode("utf-8", "replace").splitlines()
    except (OSError, EOFError):
        return []


def fin_de_sesion(nombre: str) -> datetime:
    """«2026-12-03_203612» (hora local del equipo) → fecha con zona."""
    return datetime.strptime(nombre, "%Y-%m-%d_%H%M%S").astimezone()


@dataclass
class Resumen:
    intentos: list
    problemas: int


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

    def ficheros(self, sesion: str) -> list[tuple[str, int]]:
        carpeta = self._sesion(sesion)
        if carpeta is None:
            return []
        return sorted(
            (f.name, f.stat().st_size) for f in carpeta.iterdir() if f.is_file() and NOMBRE.match(f.name)
        )

    def _log_ue(self, sesion: str) -> Path | None:
        carpeta = self._sesion(sesion)
        if carpeta is None:
            return None
        for nombre in ("ue.log.gz", "ue.log"):
            if (carpeta / nombre).is_file():
                return carpeta / nombre
        return None

    def resumen(self, sesion: str) -> Resumen:
        """Intentos de registro y número de líneas problemáticas del ue.log de la sesión
        (se guarda en memoria mientras el fichero no cambie)."""
        ruta = self._log_ue(sesion)
        if ruta is None:
            return Resumen(intentos=[], problemas=0)
        estado = ruta.stat()
        clave = (estado.st_mtime, estado.st_size)
        guardado = self._cache.get(sesion)
        if guardado and guardado[0] == clave:
            return guardado[1]
        lineas = leer(ruta)
        # El final de la sesión es la última marca de tiempo del log: un intento abierto más de
        # 2 minutos antes de esa marca cuenta como «sin respuesta», como en directo
        marcas = [marca for marca, _mensaje in registros_ue._mensajes(lineas)]
        intentos = registros_ue.intentos(lineas, marcas[-1]) if marcas else []
        resumen = Resumen(intentos=intentos, problemas=sum(1 for l in lineas if PROBLEMA.search(l)))
        self._cache[sesion] = (clave, resumen)
        return resumen

    def imsi(self, sesion: str) -> str | None:
        carpeta = self._sesion(sesion)
        return registros_ue.imsi_de_config(carpeta / "ue_zmq.conf") if carpeta else None

    def lineas(
        self, sesion: str, nombre: str, buscar: str = "", solo_problemas: bool = False, limite: int = 500
    ) -> tuple[list[str], int] | None:
        """Las últimas `limite` líneas del fichero que cumplen el filtro, y cuántas lo cumplen.
        None si la sesión o el fichero no existen (o el nombre no es válido)."""
        carpeta = self._sesion(sesion)
        if carpeta is None or not NOMBRE.match(nombre):
            return None
        ruta = carpeta / nombre
        if not ruta.is_file() or ruta.resolve().parent != carpeta.resolve():
            return None
        buscar = buscar.strip().lower()
        coinciden = [
            linea
            for linea in leer(ruta)
            if (not solo_problemas or PROBLEMA.search(linea)) and (not buscar or buscar in linea.lower())
        ]
        return coinciden[-limite:], len(coinciden)


def _devolver_al_usuario(ruta: Path) -> None:
    """Con sudo, lo crea root: se le devuelve al usuario que lanzó sudo (como hace lab.sh)."""
    uid, gid = os.environ.get("SUDO_UID"), os.environ.get("SUDO_GID")
    if not uid or not gid or os.geteuid() != 0:
        return
    try:
        os.chown(ruta, int(uid), int(gid))
    except (OSError, ValueError):
        pass


def guardar_sesion(
    archivo: Path, logs: Path, ficheros: list[tuple[Path, str]], configs: list[Path], conservar: int | None = None
) -> Path | None:
    """Guarda los logs de la sesión que acaba como lo hace `lab.sh stop`, en el mismo formato y con
    la misma marca (`Logs/.last_saved`), así que una sesión no se guarda dos veces aunque se pare
    una vez desde el portal y otra con lab.sh. Devuelve la carpeta creada, o None si no había nada nuevo.

    `ficheros` son (ruta del log, nombre dentro de la sesión): ue.log, gnb.log y las dos consolas.
    Las consolas se vacían después, como hace lab.sh."""
    conservar = conservar or int(os.environ.get("NEMOTEL_LAB_KEEP", "50"))
    referencia = next((r for r, _n in ficheros if r.is_file() and r.stat().st_size > 0), None)
    if referencia is None:
        return None
    marca = str(int(referencia.stat().st_mtime))
    ultima = Path(logs) / ".last_saved"
    try:
        if ultima.read_text(encoding="utf-8").strip() == marca:
            return None  # ya guardada
    except OSError:
        pass
    # Nombre: cuándo terminó la sesión (última escritura en su log), en hora local, como lab.sh
    destino = Path(archivo) / datetime.fromtimestamp(int(marca)).strftime("%Y-%m-%d_%H%M%S")
    destino.mkdir(parents=True, exist_ok=True)
    for ruta, nombre in ficheros:
        if not ruta.is_file() or ruta.stat().st_size == 0:
            continue
        with open(ruta, "rb") as origen, gzip.open(destino / f"{nombre}.gz", "wb") as comprimido:
            shutil.copyfileobj(origen, comprimido)
        _devolver_al_usuario(destino / f"{nombre}.gz")
    for config in configs:
        if config.is_file():
            shutil.copy2(config, destino / config.name)
            _devolver_al_usuario(destino / config.name)
    _devolver_al_usuario(destino)
    ultima.parent.mkdir(parents=True, exist_ok=True)
    ultima.write_text(marca + "\n", encoding="utf-8")
    for ruta, nombre in ficheros:
        if nombre.endswith("_consola.log") and ruta.is_file():
            ruta.write_bytes(b"")
    # Solo se conservan las `conservar` más recientes (las carpetas se llaman por fecha)
    sesiones = sorted(d for d in Path(archivo).iterdir() if d.is_dir() and SESION.match(d.name))
    for vieja in sesiones[:-conservar]:
        shutil.rmtree(vieja, ignore_errors=True)
    return destino
