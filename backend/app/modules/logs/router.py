"""Módulo Logs. Rutas montadas bajo /api/logs.

  GET /fuentes                       registros, capturas y resumen de cada UE
  GET /filtros                       filtros rápidos (registros y Wireshark)
  GET /eventos                       eventos de los registros, filtrados y agrupados
  GET /paquetes                      paquetes de una captura, decodificados con tshark
  GET /paquetes/{captura}/{numero}   árbol de protocolos de un paquete

Solo lectura: ninguna ruta cambia nada en el laboratorio. Los datos salen de la fuente de ejemplo o de la
real según NEMOTEL_SOURCE, como en Salud.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request

from ...core.config import get_settings
from ...core.seguridad import HOSTS_LOCALES, _nombre_host
from . import capturas as cap
from . import filtros as fl
from .collectors import mock, real
from .fuentes import Desconocida
from .schemas import DetallePaquete, Eventos, Filtros, Fuentes, Nivel, Paquetes



def _solo_local(request: Request) -> None:
    """Los registros dicen mucho del laboratorio (IMSI, IPs, claves de configuración): solo se sirven a quien
    abre NEMOTEL por 127.0.0.1, localhost o ::1. Comprobar la cabecera Host frena el «DNS rebinding» (una web
    ajena que hace que su dominio apunte a 127.0.0.1 para leer la API)."""
    if _nombre_host(request.headers.get("host", "")) not in HOSTS_LOCALES:
        raise HTTPException(status_code=403, detail="Los logs solo se sirven en este equipo: abre NEMOTEL en http://127.0.0.1:8000.")


router = APIRouter(dependencies=[Depends(_solo_local)])

MB = 1024 * 1024
PROFUNDIDADES = (8, 16, 32, 48, 64)  # MB: valores fijos, para no crear un estado de lectura por cada número


def _fuente():
    return real if get_settings().source == "real" else mock


def _rapido(filtro: str | None) -> fl.FiltroRapido | None:
    if not filtro:
        return None
    try:
        return fl.filtro(filtro)
    except KeyError:
        raise HTTPException(status_code=422, detail=f"No existe el filtro rápido '{filtro}'") from None


def _profundidad(criterio: fl.Criterio) -> int:
    """Sin el ruido de PHY se guardan pocos eventos y se puede mirar mucho más atrás (el arranque del gNB)."""
    return 48 if criterio.descartables() else 8


@router.get("/fuentes", response_model=Fuentes)
def fuentes() -> Fuentes:
    return _fuente().fuentes()


@router.get("/filtros", response_model=Filtros)
def filtros() -> Filtros:
    return Filtros(filtros=fl.FILTROS)


@router.get("/eventos", response_model=Eventos)
def eventos(
    fuentes: Annotated[str | None, Query(description="Ids separados por comas (por defecto, todos menos las consolas)")] = None,
    filtro: Annotated[str | None, Query(description="Id de un filtro rápido")] = None,
    nivel: Annotated[Nivel | None, Query(description="Nivel mínimo")] = None,
    capas: Annotated[str | None, Query(description="Capas separadas por comas")] = None,
    q: Annotated[str | None, Query(max_length=200, description="Texto a buscar")] = None,
    ocultar_ruido: bool = True,
    agrupar: bool = True,
    limite: Annotated[int, Query(ge=1, le=2000)] = 300,
    profundidad_mb: Annotated[
        int | None, Query(description="MB que se leen del final de cada registro: 8, 16, 32, 48 o 64 (por defecto 48 sin ruido, 8 con él)")
    ] = None,
) -> Eventos:
    if profundidad_mb is not None and profundidad_mb not in PROFUNDIDADES:
        raise HTTPException(status_code=422, detail="profundidad_mb debe ser 8, 16, 32, 48 o 64")
    rapido = _rapido(filtro)
    if rapido is not None and rapido.logs is None:
        raise HTTPException(status_code=422, detail=f"El filtro '{filtro}' solo se aplica a las capturas")
    criterio = fl.Criterio(
        rapido=rapido.logs if rapido else None,
        nivel_min=nivel,
        capas=[c for c in (capas or "").split(",") if c.strip()] or None,
        texto=q,
        ocultar_ruido=ocultar_ruido,
    )
    ids = [i.strip() for i in (fuentes or "").split(",") if i.strip()] or None
    try:
        return _fuente().eventos(ids, criterio, limite=limite, max_bytes=(profundidad_mb or _profundidad(criterio)) * MB, agrupar=agrupar, filtro_id=filtro)
    except Desconocida as exc:
        raise HTTPException(status_code=404, detail=f"Fuente desconocida: {exc.args[0]}") from None


@router.get("/paquetes", response_model=Paquetes)
def paquetes(
    captura: str,
    filtro: Annotated[str | None, Query(description="Id de un filtro rápido")] = None,
    wireshark: Annotated[str | None, Query(max_length=400, description="Filtro de visualización de Wireshark")] = None,
    limite: Annotated[int, Query(ge=1, le=5000)] = 500,
) -> Paquetes:
    rapido = _rapido(filtro)
    if rapido is not None and not rapido.wireshark:
        raise HTTPException(status_code=422, detail=f"El filtro '{filtro}' solo se aplica a los registros")
    filtro_ws = wireshark.strip() if wireshark and wireshark.strip() else (rapido.wireshark if rapido else None)
    try:
        if filtro_ws:
            filtro_ws = cap.validar_filtro(filtro_ws)
        return _fuente().paquetes(captura, filtro_ws, limite=limite, filtro_id=filtro if not wireshark else None)
    except Desconocida:
        raise HTTPException(status_code=404, detail=f"Captura desconocida: {captura}") from None
    except cap.ErrorFiltro as exc:
        raise HTTPException(status_code=422, detail=f"Filtro de Wireshark no válido: {exc}") from None
    except cap.ErrorCaptura as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None


@router.get("/paquetes/{captura}/{numero}", response_model=DetallePaquete)
def paquete(captura: str, numero: Annotated[int, Path(ge=1)]) -> DetallePaquete:
    try:
        return _fuente().detalle(captura, numero)
    except LookupError:  # Desconocida o un número que no está en la captura
        raise HTTPException(status_code=404, detail=f"No existe el paquete {numero} en {captura}") from None
    except cap.ErrorCaptura as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None
