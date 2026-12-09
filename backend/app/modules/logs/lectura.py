"""Lectura de los registros sin cargarlos enteros.

El registro del gNB crece muy deprisa (con la capa PHY en «info», más de 100.000 líneas en un cuarto de
hora), así que nunca se lee entero: se leen los últimos `max_bytes` desde el final. Lo leído se guarda en una
caché pequeña por fichero y tamaño, para que varias peticiones seguidas sobre un fichero que no ha cambiado
no lo vuelvan a leer.
"""

import subprocess
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Cola:
    lineas: list[str]
    leidos: int  # bytes leídos
    desde_inicio: bool  # True si se leyó el fichero desde el principio
    base: int  # posición (en bytes) de la primera línea: sirve para dar un id estable a cada evento


_CACHE: "OrderedDict[tuple, Cola]" = OrderedDict()
_CACHE_MAX = 16
_CERROJO = threading.Lock()
_DOCKER: dict[tuple, tuple[float, list[str]]] = {}
DOCKER_TTL = 2.0  # segundos: varias peticiones seguidas (dos pestañas, un cambio de filtro) comparten la lectura


def leer_cola(ruta: Path, max_bytes: int) -> Cola:
    """Las últimas líneas completas de un fichero, hasta `max_bytes`. Lanza OSError si no se puede leer."""
    st = ruta.stat()
    clave = (str(ruta), st.st_ino, st.st_size, st.st_mtime_ns, max_bytes)
    with _CERROJO:
        guardada = _CACHE.get(clave)
        if guardada is not None:
            _CACHE.move_to_end(clave)
            return guardada
    with ruta.open("rb") as f:
        inicio = max(0, st.st_size - max_bytes)
        f.seek(inicio)
        datos = f.read(st.st_size - inicio)
    base = inicio
    if inicio > 0:
        # La primera línea puede estar cortada por la mitad: se descarta.
        corte = datos.find(b"\n")
        datos = datos[corte + 1 :] if corte >= 0 else b""
        base = inicio + corte + 1
    texto = datos.decode("utf-8", errors="replace")
    lineas = texto.split("\n")
    if lineas and lineas[-1] == "":
        lineas.pop()
    cola = Cola(lineas=lineas, leidos=len(datos), desde_inicio=inicio == 0, base=base)
    with _CERROJO:
        _CACHE[clave] = cola
        while len(_CACHE) > _CACHE_MAX:
            _CACHE.popitem(last=False)
    return cola


def logs_contenedor(contenedor: str, lineas: int, ejecutar=subprocess.run, timeout: float = 6.0, reloj=time.monotonic) -> list[str]:
    """Las últimas líneas de un contenedor (`docker logs --tail`), guardadas DOCKER_TTL segundos. Lanza
    RuntimeError con un motivo legible si Docker no responde o el contenedor no existe."""
    clave = (contenedor, lineas, id(ejecutar))
    ahora = reloj()
    with _CERROJO:
        guardada = _DOCKER.get(clave)
        if guardada is not None and ahora - guardada[0] < DOCKER_TTL:
            return guardada[1]
    salida = _docker_logs(contenedor, lineas, ejecutar, timeout)
    with _CERROJO:
        _DOCKER.clear()  # una sola entrada: la última lectura
        _DOCKER[clave] = (ahora, salida)
    return salida


def _docker_logs(contenedor: str, lineas: int, ejecutar, timeout: float) -> list[str]:
    try:
        r = ejecutar(
            ["docker", "logs", "--tail", str(lineas), contenedor],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,  # Open5GS escribe en stderr: así se conserva el orden de las líneas
            text=True,
            errors="replace",
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("Docker no está instalado en este equipo") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Docker no respondió a tiempo") from exc
    salida = (r.stdout or "").splitlines()
    if r.returncode != 0:
        raise RuntimeError(salida[-1].strip() if salida else f"docker logs terminó con código {r.returncode}")
    return salida
