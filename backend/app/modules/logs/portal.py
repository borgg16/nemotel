"""El log del propio portal (T25): lo que escriben uvicorn y los módulos, en un fichero que la pestaña Logs
lee como cualquier otro registro.

Se escribe con el mismo formato que srsRAN («fecha [CAPA] [I] mensaje»), así que el lector de registros lo
interpreta igual que el del gNB o el del UE (nivel, capa y fecha) sin un formato nuevo. La capa es el
registrador (uvicorn, nemotel.laboratorio…).

Las peticiones GET correctas no se escriben: son el sondeo de las pantallas (varias por segundo) y
taparían todo lo demás. Sí se escriben las acciones (POST), los errores y los rechazos (403, 404, 409…).

Dónde: NEMOTEL_PORTAL_LOG, o <carpeta de logs del laboratorio>/nemotel_portal.log si existe esa carpeta,
o la carpeta temporal del sistema (por ejemplo, con datos de ejemplo en un equipo sin laboratorio).
"""

import logging
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import fuentes as fu

REGISTRADORES = ("uvicorn.error", "uvicorn.access", "nemotel")
NIVEL_SRSRAN = {"CRITICAL": "E", "ERROR": "E", "WARNING": "W", "INFO": "I", "DEBUG": "D"}
NOMBRE = "nemotel-logs-portal"
MAX_BYTES = 5 * 1024 * 1024  # se rota a los 5 MB (se conserva uno anterior)


def ruta(env: dict[str, str] | None = None) -> Path:
    """Dónde se escribe el log del portal. Lo decide fuentes.py, que es quien sabe dónde está cada
    registro; así fuentes.py no necesita importar este módulo."""
    return fu.ruta_portal(env)


class Formato(logging.Formatter):
    # En UTC, como el gNB y el UE: el lector de registros lee las fechas sin zona como UTC, y con la hora
    # local el log del portal salía adelantado (una hora en invierno, dos en verano)
    converter = time.gmtime

    def format(self, record: logging.LogRecord) -> str:
        ts = self.formatTime(record, "%Y-%m-%dT%H:%M:%S") + f".{int(record.msecs):03d}"
        capa = record.name.removeprefix("uvicorn.").removeprefix("nemotel.")[:12]
        try:
            mensaje = record.getMessage()
        except Exception:  # un mensaje mal formado no debe tumbar nada
            mensaje = str(record.msg)
        if record.exc_info:
            mensaje += "\n" + self.formatException(record.exc_info)
        return f"{ts} [{capa:<7}] [{NIVEL_SRSRAN.get(record.levelname, 'I')}] {mensaje}"


def sin_sondeo(record: logging.LogRecord) -> bool:
    """Descarta los GET correctos de uvicorn.access (args: cliente, método, ruta, versión, código)."""
    if record.name != "uvicorn.access" or not isinstance(record.args, tuple) or len(record.args) < 5:
        return True
    metodo, codigo = record.args[1], record.args[4]
    return not (metodo == "GET" and isinstance(codigo, int) and codigo < 400)


def instalar(destino: Path | None = None) -> Path | None:
    """Engancha el manejador una sola vez (aunque el módulo se importe varias veces). Devuelve la ruta,
    o None si no se puede escribir (el portal sigue funcionando sin su log)."""
    destino = destino or ruta()
    for nombre in REGISTRADORES:
        if any(h.get_name() == NOMBRE for h in logging.getLogger(nombre).handlers):
            return destino
    try:
        destino.parent.mkdir(parents=True, exist_ok=True)
        manejador = RotatingFileHandler(destino, maxBytes=MAX_BYTES, backupCount=1, encoding="utf-8", delay=True)
    except OSError:
        return None
    manejador.set_name(NOMBRE)
    manejador.setFormatter(Formato())
    manejador.addFilter(sin_sondeo)
    manejador.setLevel(logging.INFO)
    for nombre in REGISTRADORES:
        registrador = logging.getLogger(nombre)
        registrador.addHandler(manejador)
        if registrador.level == logging.NOTSET or registrador.level > logging.INFO:
            registrador.setLevel(logging.INFO)
    return destino
