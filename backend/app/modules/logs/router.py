"""Módulo Logs. Rutas montadas bajo /api/logs.

  GET /fuentes                       registros, capturas y resumen de cada UE
  GET /filtros                       filtros rápidos (registros y Wireshark)
  GET /eventos                       eventos de los registros, filtrados y agrupados
  GET /paquetes                      paquetes de una captura, decodificados con tshark
  GET /paquetes/{captura}/{numero}   árbol de protocolos de un paquete
  GET /sesiones                      sesiones guardadas al parar el laboratorio
  GET /sesiones/{sesion}/{fichero}   líneas de un fichero de una sesión (con su número de línea)
  GET /fragmento?ruta=&linea=        las líneas alrededor de una evidencia (core/evidencia.py)

Solo lectura: ninguna ruta cambia nada en el laboratorio. Los datos salen de la fuente de ejemplo o de la
real según NEMOTEL_SOURCE, como en Salud.
"""

import hashlib
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from fastapi.responses import FileResponse

from pathlib import Path as Ruta

from ...core.config import get_settings
from ...core.evidencia import Fragmento, dentro_de, fragmento as leer_fragmento
from ...core.seguridad import HOSTS_LOCALES, _nombre_host
from . import capturas as cap
from . import filtros as fl
from . import fuentes as fu
from . import portal
from .collectors import mock, real
from .fuentes import Desconocida
from .schemas import (
    DetallePaquete, Eventos, FicheroSesion, Filtros, Fuentes, LineaSesion, LineasSesion, Nivel, Paquetes,
    SesionesGuardadas, SesionGuardada,
)
from .sesiones import Sesiones, fin_de_sesion



def _solo_local(request: Request) -> None:
    """Los registros dicen mucho del laboratorio (IMSI, IPs, claves de configuración): solo se sirven a quien
    abre NEMOTEL por 127.0.0.1, localhost o ::1. Comprobar la cabecera Host frena el «DNS rebinding» (una web
    ajena que hace que su dominio apunte a 127.0.0.1 para leer la API)."""
    if _nombre_host(request.headers.get("host", "")) not in HOSTS_LOCALES:
        raise HTTPException(status_code=403, detail="Los logs solo se sirven en este equipo: abre NEMOTEL en http://127.0.0.1:8000.")


router = APIRouter(dependencies=[Depends(_solo_local)])
portal.instalar()  # el log del portal empieza a escribirse en cuanto arranca el backend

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


def _lista(texto: str | None, *, recortar: bool = True) -> list[str] | None:
    """«a, b,,c» → ["a", "b", "c"]; None si no queda nada. Con recortar=False se dejan los espacios
    (así se han tratado siempre las capas)."""
    partes = [x for x in (texto or "").split(",") if x.strip()]
    return [x.strip() if recortar else x for x in partes] or None


def _rapido_de_registros(filtro: str | None) -> fl.FiltroLogs | None:
    """La parte de registros de un filtro rápido (422 si ese filtro solo vale para las capturas)."""
    rapido = _rapido(filtro)
    if rapido is None:
        return None
    if rapido.logs is None:
        raise HTTPException(status_code=422, detail=f"El filtro '{filtro}' solo se aplica a las capturas")
    return rapido.logs


def _con_zona(ts: datetime | None) -> datetime | None:
    """Una fecha sin zona se toma como UTC, como las de los logs."""
    return ts.replace(tzinfo=timezone.utc) if ts is not None and ts.tzinfo is None else ts


@router.get("/eventos", response_model=Eventos)
def eventos(
    request: Request,
    response: Response,
    fuentes: Annotated[str | None, Query(description="Ids separados por comas (por defecto, todos menos las consolas)")] = None,
    filtro: Annotated[str | None, Query(description="Id de un filtro rápido")] = None,
    nivel: Annotated[Nivel | None, Query(description="Nivel mínimo")] = None,
    capas: Annotated[str | None, Query(description="Capas separadas por comas")] = None,
    q: Annotated[str | None, Query(max_length=200, description="Texto a buscar")] = None,
    ocultar_ruido: bool = True,
    agrupar: bool = True,
    desde: Annotated[datetime | None, Query(description="Solo lo escrito desde este instante (ISO 8601)")] = None,
    limite: Annotated[int, Query(ge=1, le=2000)] = 300,
    profundidad_mb: Annotated[
        int | None, Query(description="MB que se leen del final de cada registro: 8, 16, 32, 48 o 64 (por defecto 48 sin ruido, 8 con él)")
    ] = None,
) -> Eventos | Response:
    if profundidad_mb is not None and profundidad_mb not in PROFUNDIDADES:
        raise HTTPException(status_code=422, detail="profundidad_mb debe ser 8, 16, 32, 48 o 64")
    criterio = fl.Criterio(
        rapido=_rapido_de_registros(filtro), nivel_min=nivel, capas=_lista(capas, recortar=False), texto=q, ocultar_ruido=ocultar_ruido,
        desde=_con_zona(desde),
    )
    max_bytes = (profundidad_mb or _profundidad(criterio)) * MB
    try:
        resultado = _fuente().eventos(_lista(fuentes), criterio, limite=limite, max_bytes=max_bytes, agrupar=agrupar, filtro_id=filtro)
    except Desconocida as exc:
        raise HTTPException(status_code=404, detail=f"Fuente desconocida: {exc.args[0]}") from None
    items = [(e.id, e.repeticiones) if resultado.source == "mock" else (e.id, e.repeticiones, str(e.ts)) for e in resultado.eventos]
    huella = hashlib.sha1(f"{resultado.coincidencias}|{resultado.recuento}|{items}".encode("utf-8")).hexdigest()[:16]
    etag = f'W/"{huella}"'
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag})
    response.headers["ETag"] = etag
    return resultado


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


@router.get("/sesiones", response_model=SesionesGuardadas)
def sesiones() -> SesionesGuardadas:
    """Las sesiones guardadas, de la más reciente a la más antigua."""
    s = Sesiones(fu.archivo())
    lista = [
        SesionGuardada(
            id=sesion,
            fin=fin_de_sesion(sesion),
            ficheros=[FicheroSesion(nombre=n, bytes=b) for n, b in s.ficheros(sesion)],
            problemas=s.problemas(sesion),
        )
        for sesion in s.ids()
    ]
    return SesionesGuardadas(carpeta=str(s.carpeta), existe=s.carpeta.is_dir(), sesiones=lista)


@router.get("/sesiones/{sesion}/{fichero}", response_model=LineasSesion)
def lineas_sesion(
    sesion: str,
    fichero: str,
    buscar: Annotated[str, Query(max_length=200)] = "",
    problemas: bool = False,
    limite: Annotated[int, Query(ge=1, le=5000)] = 500,
) -> LineasSesion:
    """Las últimas líneas de un fichero de una sesión: todas, las que contienen `buscar` o solo errores y avisos."""
    resultado = Sesiones(fu.archivo()).lineas(sesion, fichero, buscar, problemas, limite)
    if resultado is None:
        raise HTTPException(status_code=404, detail=f"No existe el fichero «{fichero}» en la sesión «{sesion}»")
    lineas, total = resultado
    return LineasSesion(sesion=sesion, fichero=fichero, total=total, lineas=[LineaSesion(n=n, texto=t) for n, t in lineas])


@router.get("/sesiones/{sesion}/{fichero}/descargar")
def descargar_sesion(sesion: str, fichero: str) -> FileResponse:
    """Descarga un fichero archivado de una sesión guardada (sin salir de su carpeta ni seguir enlaces)."""
    ruta = Sesiones(fu.archivo()).fichero(sesion, fichero)
    if ruta is None or ruta.is_symlink():
        raise HTTPException(status_code=404, detail=f"No existe el fichero «{fichero}» en la sesión «{sesion}»")
    return FileResponse(ruta, filename=f"{sesion}_{fichero}", media_type="application/octet-stream")


@router.get("/fragmento", response_model=Fragmento)
def fragmento(
    ruta: Annotated[str, Query(max_length=1024)],
    linea: Annotated[int, Query(ge=1)],
    contexto: Annotated[int, Query(ge=0, le=50)] = 5,
) -> Fragmento:
    """Las líneas alrededor de la línea de una evidencia. Solo ficheros del laboratorio: la carpeta de logs,
    las sesiones guardadas y los registros conocidos (nunca cualquier fichero del equipo)."""
    destino = Ruta(ruta)
    if not destino.is_absolute() or not dentro_de(destino, fu.raices()):
        raise HTTPException(status_code=404, detail="Ese fichero no es un log del laboratorio o ya no existe")
    try:
        return leer_fragmento(destino.resolve(), linea, antes=contexto, despues=contexto)
    except PermissionError:
        raise HTTPException(status_code=403, detail=f"Sin permiso para leer {ruta}: lo escribe root") from None
    except OSError as exc:
        raise HTTPException(status_code=404, detail=f"No se pudo leer {ruta}: {exc.strerror or exc}") from None
