"""Sesiones guardadas: los logs que `scripts/lab.sh` archiva al parar el gNB o todo el laboratorio. Solo lectura.

    <Logs>/old/2026-12-10_183012/          fecha y hora local en que se guardó
        gnb.log.gz  gnb_consola.log.gz     registro y consola del gNB
        ue_ue1.log.gz  ue_ue1_consola.log.gz   los de cada UE (ue.log.gz en sesiones antiguas)
        gnb_zmq.yaml  ue_zmq.conf          las configuraciones que se usaron

Así un fallo se puede estudiar después aunque el log se haya sobrescrito al volver a arrancar. Seguridad UE
pasa además los intentos de registro de cada ue*.log guardado a su historial.
"""

import gzip
import re
from datetime import datetime
from pathlib import Path

SESION = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{6}$")
NOMBRE = re.compile(r"^[A-Za-z0-9_.-]+$")
_NIVEL_INFO = re.compile(r"\s\[[ID]\]\s")
_FALLO_PROTOCOLO = re.compile(
    r"Registration Reject|Authentication (?:Reject|failure)|Completed with failure|"
    r"Could not finish setup request|PDU Session Establishment Reject",
    re.IGNORECASE,
)
# Lo que merece la pena mirar primero: errores y avisos de srsRAN ([E], [W]) y fallos típicos
PROBLEMA = re.compile(r"\[[EW]\]|\berror\b|\bfail|reject|could not|timeout|unable", re.IGNORECASE)
MAX_BYTES = 50_000_000  # como mucho se leen 50 MB (ya descomprimidos) de cada fichero


def leer(ruta: Path) -> list[str]:
    """Líneas de un fichero, comprimido (.gz) o no."""
    try:
        abrir = gzip.open if ruta.suffix == ".gz" else open
        with abrir(ruta, "rb") as f:
            return f.read(MAX_BYTES).decode("utf-8", "replace").splitlines()
    except (OSError, EOFError):
        return []


def es_problema(linea: str) -> bool:
    if _NIVEL_INFO.search(linea):
        return bool(_FALLO_PROTOCOLO.search(linea))
    return bool(PROBLEMA.search(linea))


def fin_de_sesion(nombre: str) -> datetime:
    """«2026-12-10_183012» (hora local del equipo) → fecha con zona."""
    return datetime.strptime(nombre, "%Y-%m-%d_%H%M%S").astimezone()


class Sesiones:
    def __init__(self, carpeta: Path):
        self.carpeta = Path(carpeta)
        self._problemas: dict[tuple, int] = {}

    def carpeta_de(self, sesion: str) -> Path | None:
        if not SESION.match(sesion):
            return None
        ruta = self.carpeta / sesion
        return ruta if ruta.is_dir() else None

    def ids(self) -> list[str]:
        """De la más reciente a la más antigua."""
        try:
            return sorted((d.name for d in self.carpeta.iterdir() if d.is_dir() and SESION.match(d.name)), reverse=True)
        except OSError:
            return []

    def ficheros(self, sesion: str) -> list[tuple[str, int]]:
        carpeta = self.carpeta_de(sesion)
        if carpeta is None:
            return []
        return sorted((f.name, f.stat().st_size) for f in carpeta.iterdir() if f.is_file() and NOMBRE.match(f.name))

    def problemas(self, sesion: str) -> int:
        """Líneas con errores o avisos en los logs de la sesión (se recuerda mientras el fichero no cambie)."""
        total = 0
        for nombre, tam in self.ficheros(sesion):
            if ".log" not in nombre or "_consola.log" in nombre:
                continue
            clave = (sesion, nombre, tam)
            if clave not in self._problemas:
                self._problemas[clave] = sum(1 for linea in leer(self.carpeta / sesion / nombre) if es_problema(linea))
            total += self._problemas[clave]
        return total

    def fichero(self, sesion: str, nombre: str) -> Path | None:
        """La ruta de un fichero de la sesión, o None si no existe o el nombre no es válido."""
        carpeta = self.carpeta_de(sesion)
        if carpeta is None or not NOMBRE.match(nombre):
            return None
        ruta = carpeta / nombre
        if not ruta.is_file() or ruta.resolve().parent != carpeta.resolve():
            return None
        return ruta

    def lineas(
        self, sesion: str, nombre: str, buscar: str = "", solo_problemas: bool = False, limite: int = 500
    ) -> tuple[list[tuple[int, str]], int] | None:
        """Las últimas `limite` líneas que cumplen el filtro, con su número de línea, y cuántas lo cumplen."""
        ruta = self.fichero(sesion, nombre)
        if ruta is None:
            return None
        buscar = buscar.strip().lower()
        coinciden = [
            (n, linea)
            for n, linea in enumerate(leer(ruta), start=1)
            if (not solo_problemas or es_problema(linea)) and (not buscar or buscar in linea.lower())
        ]
        return coinciden[-limite:], len(coinciden)
