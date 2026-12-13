"""Escenario del mapa: lo lee de escenario.yaml (o de NEMOTEL_MAPA) y calcula dónde está el UE.

La posición depende solo del reloj: el UE recorre la ruta en bucle a velocidad constante desde el
instante cero (epoch de Unix), así que todas las pantallas abiertas lo ven en el mismo sitio y la
pantalla puede animarlo sin preguntar al backend en cada fotograma.
"""

import math
import os
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .schemas import Escenario, Posicion, Punto

POR_DEFECTO = Path(__file__).resolve().parent / "escenario.yaml"


class ErrorEscenario(Exception):
    """El fichero del escenario no existe o no es válido (con el motivo)."""


def fichero() -> Path:
    valor = os.getenv("NEMOTEL_MAPA")
    return Path(valor).expanduser() if valor else POR_DEFECTO


def _tramos(ruta: list[Punto]) -> list[tuple[Punto, Punto, float]]:
    """Los tramos de la ruta en bucle (el último vuelve al primero), con su longitud."""
    puntos = ruta + [ruta[0]]
    return [(a, b, math.dist((a.x, a.y), (b.x, b.y))) for a, b in zip(puntos, puntos[1:])]


def cargar(ruta: Path | None = None) -> Escenario:
    ruta = ruta or fichero()
    try:
        datos = yaml.safe_load(ruta.read_text(encoding="utf-8"))
    except OSError as error:
        raise ErrorEscenario(f"No se puede leer el escenario {ruta}: {error}. Revisa NEMOTEL_MAPA.") from error
    except yaml.YAMLError as error:
        raise ErrorEscenario(f"{ruta} no es un YAML válido: {error}") from error
    try:
        escenario = Escenario.model_validate(datos or {})
    except ValueError as error:
        raise ErrorEscenario(f"El escenario {ruta} no es válido: {error}") from error
    longitud = sum(l for _a, _b, l in _tramos(escenario.ue.ruta))
    if longitud <= 0:
        raise ErrorEscenario(f"La ruta del UE en {ruta} no tiene longitud: todos sus puntos son el mismo")
    escenario.longitud_m = round(longitud, 2)
    escenario.periodo_s = round(longitud / escenario.ue.velocidad_m_s, 2)
    escenario.fichero = str(ruta)
    return escenario


def posicion(escenario: Escenario, ts: datetime | None = None) -> Posicion:
    ts = ts or datetime.now(timezone.utc)
    recorrido = ts.timestamp() * escenario.ue.velocidad_m_s
    tramos = _tramos(escenario.ue.ruta)
    longitud = sum(l for _a, _b, l in tramos)  # la exacta (longitud_m va redondeada), como la pantalla
    dentro = recorrido % longitud
    for a, b, l in tramos:
        if dentro <= l or l == 0 and dentro == 0:
            f = dentro / l if l else 0
            x, y = a.x + (b.x - a.x) * f, a.y + (b.y - a.y) * f
            break
        dentro -= l
    else:  # redondeo al final de la vuelta
        a = b = escenario.ue.ruta[0]
        x, y = a.x, a.y
    g = escenario.gnb
    return Posicion(
        ts=ts,
        x=round(x, 3),
        y=round(y, 3),
        distancia_m=round(math.dist((x, y), (g.x, g.y)), 2),
        desde=a.nombre,
        hacia=b.nombre,
        progreso=round((recorrido % longitud) / longitud, 4),
    )
