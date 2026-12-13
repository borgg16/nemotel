"""Eventos de un fichero que crece, interpretados una sola vez.

La primera consulta lee los últimos `max_bytes` del fichero y los interpreta. Las siguientes solo leen lo
que se ha añadido desde entonces y descartan los eventos que quedan fuera de la ventana. Se empieza de
nuevo si el fichero se ha cambiado por otro (otro inodo), si ha encogido o si se ha truncado y reescrito
en el mismo sitio (srsRAN lo hace al arrancar): para eso se guarda una huella de los primeros bytes leídos.

El estado se guarda por (fichero, forma de interpretarlo, ventana, capas descartadas), porque con el ruido
de PHY oculto se guardan muchos menos eventos y la ventana puede ser mucho mayor. Hay un límite de eventos
por fichero y otro para todo el módulo, para que variar la ventana no llene la memoria.

FastAPI atiende las rutas síncronas en varios hilos: un cerrojo protege el estado (dos pestañas que
consultan a la vez no duplican líneas).

Límite: si un evento con líneas de continuación queda partido entre dos lecturas, las continuaciones de la
segunda se pierden (en el gNB solo pasa con la configuración que vuelca al arrancar).
"""

import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .schemas import Evento

# (líneas, posición en bytes de cada línea) → eventos con id «fuente:posición»
Constructor = Callable[[list[str], list[int]], list[Evento]]

EVENTOS_MAX = 60_000  # por fichero: con el ruido visible, la ventana se recorta también por número
EVENTOS_TOTAL_MAX = 200_000  # entre todos los ficheros y ventanas
HUELLA = 64  # bytes del principio de lo leído que identifican «este» fichero


@dataclass
class _Estado:
    ino: int
    fin: int  # hasta dónde se ha leído (siempre justo detrás de un salto de línea)
    inicio: int  # desde dónde se conservan eventos
    huella_pos: int
    huella: bytes
    eventos: list[Evento] = field(default_factory=list)


_ESTADOS: "OrderedDict[tuple, _Estado]" = OrderedDict()
_ESTADOS_MAX = 24
_CERROJO = threading.Lock()


def _pos(e: Evento) -> int:
    return int(e.id.rsplit(":", 1)[1])


def _trocear(datos: bytes, base: int) -> tuple[list[str], list[int], int]:
    """Líneas completas de un bloque de bytes, su posición y cuántos bytes ocupan (sin la línea a medias)."""
    corte = datos.rfind(b"\n")
    if corte < 0:
        return [], [], 0
    completas = datos[: corte + 1]
    lineas: list[str] = []
    posiciones: list[int] = []
    pos = base
    for trozo in completas.split(b"\n")[:-1]:
        lineas.append(trozo.decode("utf-8", errors="replace"))
        posiciones.append(pos)
        pos += len(trozo) + 1
    return lineas, posiciones, len(completas)


def _leer_bytes(ruta: Path, desde: int, hasta: int) -> bytes:
    with ruta.open("rb") as f:
        f.seek(desde)
        return f.read(max(0, hasta - desde))


def _nuevo(ruta: Path, st, max_bytes: int) -> tuple["_Estado", bytes]:
    inicio = max(0, st.st_size - max_bytes)
    datos = _leer_bytes(ruta, inicio, st.st_size)
    if inicio > 0:  # la primera línea puede estar cortada: se descarta
        salto = datos.find(b"\n")
        descartados = salto + 1 if salto >= 0 else len(datos)
        datos = datos[descartados:]
        inicio += descartados
    estado = _Estado(ino=st.st_ino, fin=inicio, inicio=inicio, huella_pos=inicio, huella=datos[:HUELLA])
    return estado, datos


def _sigue_siendo_el_mismo(ruta: Path, st, estado: "_Estado") -> bool:
    if estado.ino != st.st_ino or st.st_size < estado.fin:
        return False
    if not estado.huella:
        return True
    return _leer_bytes(ruta, estado.huella_pos, estado.huella_pos + len(estado.huella)) == estado.huella


def _recortar(estado: "_Estado", limite: int) -> None:
    eventos = estado.eventos
    if not eventos or (_pos(eventos[0]) >= limite and len(eventos) <= EVENTOS_MAX):
        return
    primero = 0
    while primero < len(eventos) and _pos(eventos[primero]) < limite:
        primero += 1
    primero = max(primero, len(eventos) - EVENTOS_MAX)
    estado.eventos = eventos[primero:]
    estado.inicio = _pos(estado.eventos[0]) if estado.eventos else estado.fin


def _respetar_total() -> None:
    """Olvida los estados menos usados hasta quedar por debajo del límite de eventos del módulo."""
    while len(_ESTADOS) > _ESTADOS_MAX or (
        len(_ESTADOS) > 1 and sum(len(e.eventos) for e in _ESTADOS.values()) > EVENTOS_TOTAL_MAX
    ):
        _ESTADOS.popitem(last=False)


def leer(ruta: Path, max_bytes: int, clave: tuple, construir: Constructor) -> tuple[list[Evento], int, bool]:
    """Eventos de la ventana [tamaño - max_bytes, tamaño). Devuelve (eventos, bytes en la ventana, desde el inicio).
    Lanza OSError si el fichero no se puede leer."""
    k = (str(ruta), max_bytes, *clave)
    with _CERROJO:
        st = ruta.stat()
        estado = _ESTADOS.get(k)
        if estado is None or not _sigue_siendo_el_mismo(ruta, st, estado):
            estado, datos = _nuevo(ruta, st, max_bytes)
        elif st.st_size > estado.fin:
            datos = _leer_bytes(ruta, estado.fin, st.st_size)
        else:
            datos = b""

        if datos:
            lineas, posiciones, usados = _trocear(datos, estado.fin)
            if lineas:
                estado.eventos = estado.eventos + construir(lineas, posiciones)
            estado.fin += usados

        _recortar(estado, max(0, st.st_size - max_bytes))
        _ESTADOS[k] = estado
        _ESTADOS.move_to_end(k)
        _respetar_total()
        return list(estado.eventos), estado.fin - estado.inicio, estado.inicio == 0


def olvidar() -> None:
    """Vacía el estado (para las pruebas)."""
    with _CERROJO:
        _ESTADOS.clear()
