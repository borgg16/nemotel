"""Pestaña Mapa (T23, T35). Rutas montadas bajo /api/mapa.

El gNB está en un punto fijo y el UE recorre una ruta simulada (escenario.yaml, o el fichero de
NEMOTEL_MAPA). Es solo visual: igual con datos de ejemplo que con el laboratorio, y no cambia nada
de la radio real.
"""

from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from . import escenario as esc
from .schemas import Escenario, Posicion

router = APIRouter()


def _escenario() -> Escenario:
    try:
        return esc.cargar()
    except esc.ErrorEscenario as error:
        raise HTTPException(status_code=500, detail=str(error)) from error


@router.get("/escenario", response_model=Escenario)
def escenario() -> Escenario:
    """El plano, la posición fija del gNB y la ruta del UE, con su longitud y lo que dura una vuelta."""
    datos = _escenario()
    nombre = Path(datos.fichero).name if datos.fichero else None
    return datos.model_copy(update={"fichero": nombre})


# Hasta el año 9999 (lo último que admite datetime); nan e inf no son instantes
_INSTANTE = Query(ge=0, le=253402300799, allow_inf_nan=False)


@router.get("/posicion", response_model=Posicion)
def posicion(t: Annotated[float | None, _INSTANTE] = None) -> Posicion:
    """Dónde está el UE simulado ahora (o en el instante `t`, segundos de Unix) y a qué distancia
    del gNB. La pantalla calcula lo mismo para animarlo; esto sirve para comprobarlo o para otros usos."""
    ts = datetime.fromtimestamp(t, timezone.utc) if t is not None else None
    return esc.posicion(_escenario(), ts)
