"""Módulo Laboratorio: arrancar, parar y reiniciar el core, el gNB y el UE. Rutas bajo /api/laboratorio.

    GET  /estado               cómo está cada pieza, si se puede actuar y el progreso de la última acción
                               (con su secuencia paso a paso, tiempos y evidencias: T24)
    GET  /secuencias           las últimas acciones terminadas, paso a paso
    POST /acciones/{accion}    abre una terminal en el equipo donde se escribe la contraseña de sudo

Cómo se protege:
  - La API NO tiene privilegios. Solo lee el estado (docker inspect, pgrep, ss) y abre una terminal con
    scripts/lab.sh, que pide la contraseña de sudo SIEMPRE: sin ella no se hace nada y la contraseña no
    pasa nunca por la API. Quien solo tiene acceso a la página no puede arrancar ni parar nada.
  - Las rutas que actúan usan proteger() (solo desde este equipo y con la cabecera X-Nemotel).
  - Solo se acepta una acción de una lista cerrada, una cada vez, y solo con datos reales.
  - Cada acción queda registrada en Logs/nemotel_control.log con el usuario que la ejecutó.
"""

import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request

from ...core.config import get_settings
from ...core.rutas import carpeta_logs
from ...core.seguridad import proteger
from . import lectura, progreso, terminal, ues as descubrimiento
from .schemas import ACCIONES_DE_UN_UE, Accion, EstadoLab, Progreso, Respuesta, Secuencias, UEEstado

router = APIRouter()

SH = lectura.sh_real  # se puede sustituir en las pruebas
HUECO_S = 15  # lo que se espera a que el script escriba su estado tras abrir la terminal

_cerrojo = threading.Lock()
_peticion: dict = {"accion": None, "t": 0.0, "iso": ""}


def _proceso(variable: str, por_defecto: str) -> str:
    return Path(os.getenv(variable, por_defecto)).name


def _alguno(lista: list[UEEstado]) -> bool | None:
    """¿Hay algún UE en marcha? None si no se pudo comprobar ninguno."""
    estados = [u.en_marcha for u in lista]
    if any(e is True for e in estados):
        return True
    return None if estados and all(e is None for e in estados) else False


def _comprobar_ue(accion: Accion, ue: str | None) -> None:
    """El parámetro `ue` solo vale para las acciones de un UE, y debe ser uno de los que hay."""
    ids = [u.id for u in descubrimiento.descubrir()]
    if accion not in ACCIONES_DE_UN_UE:
        if ue:
            raise HTTPException(status_code=422, detail=f"La acción «{accion.value}» no admite el parámetro ue.")
        return
    if not ids:
        raise HTTPException(status_code=422, detail="No se encontró ninguna configuración de UE (ue_zmq*.conf).")
    if ue is None:
        if len(ids) > 1:
            raise HTTPException(status_code=422, detail=f"Hay varios UEs ({', '.join(ids)}): indica cuál con ?ue=")
    elif ue not in ids:
        raise HTTPException(status_code=422, detail=f"No existe el UE «{ue}» (los hay: {', '.join(ids)}).")


def _motivo_desactivado() -> str | None:
    if get_settings().source != "real":
        return "Estás viendo datos de ejemplo, así que no hay laboratorio que controlar. Para usar el real, arranca el portal con scripts/arrancar.sh (sin --mock)."
    return terminal.motivo_no_disponible()


def _recien_pedida(datos: dict | None) -> bool:
    """¿Se acaba de pedir una acción cuyo estado el script aún no ha escrito? (entre abrir la terminal y
    que el script escriba su primer estado pasa un momento)"""
    if not _peticion["accion"] or time.monotonic() - _peticion["t"] >= HUECO_S:
        return False
    return datos is None or datos.get("accion") != _peticion["accion"] or datos.get("inicio", "") < _peticion["iso"]


def _progreso_visible() -> tuple[dict | None, Progreso | None, str | None, str | None]:
    """(datos, progreso, acción, mensaje) de la última acción, o de la recién pedida si aún no ha empezado."""
    datos = progreso.leer()
    if _recien_pedida(datos):
        return datos or {}, Progreso.esperando_clave, _peticion["accion"], "Abriendo la terminal…"
    actual = Progreso(datos["estado"]) if datos else None
    return datos, actual, (datos or {}).get("accion"), (datos or {}).get("mensaje")


def _ues_en_marcha() -> list[UEEstado]:
    ue_bin = os.getenv("NEMOTEL_SRSUE_BIN", "srsue")
    return [
        UEEstado(id=u.id, imsi=u.imsi, en_marcha=lectura.linea_viva(f"{ue_bin} {u.config}", SH))
        for u in descubrimiento.descubrir()
    ]


def _campo(datos: dict | None, clave: str, *, vacio_es_none: bool = False):
    if not datos:
        return None
    valor = datos.get(clave)
    return (valor or None) if vacio_es_none else valor


def _estado() -> EstadoLab:
    motivo = _motivo_desactivado()
    datos, actual, accion, mensaje = _progreso_visible()
    gnb_vivo = lectura.proceso_vivo(_proceso("NEMOTEL_GNB_BIN", "gnb"), SH)
    lista = _ues_en_marcha()
    return EstadoLab(
        habilitado=motivo is None,
        motivo=motivo,
        ocupado=actual in progreso.PENDIENTES,
        core=lectura.core_en_marcha(get_settings().core_container, SH),
        gnb=gnb_vivo,
        n2=lectura.n2_conectado(SH) if gnb_vivo else False,
        ue=_alguno(lista),
        ues=lista,
        accion=accion,
        accion_ue=_campo(datos, "ue", vacio_es_none=True),
        progreso=actual,
        mensaje=mensaje,
        usuario=_campo(datos, "usuario"),
        inicio=_campo(datos, "inicio"),
        fin=_campo(datos, "fin", vacio_es_none=True),
        secuencia=_secuencia(datos),
    )


def _secuencia(datos: dict | None):
    """La acción en curso o la última; tras reiniciar el equipo (estado.json vive en /run), la última guardada."""
    actual = progreso.secuencia_actual(datos)
    if actual is not None:
        return actual
    anteriores = progreso.historial(carpeta_logs(), limite=1)
    return anteriores[0] if anteriores else None


@router.get("/estado", response_model=EstadoLab)
def estado() -> EstadoLab:
    return _estado()


@router.get("/secuencias", response_model=Secuencias)
def secuencias(limite: int = Query(20, ge=1, le=progreso.MAX_SECUENCIAS)) -> Secuencias:
    """Las últimas acciones terminadas (de la más reciente a la más antigua), paso a paso."""
    return Secuencias(secuencias=progreso.historial(carpeta_logs(), limite=limite))


@router.post("/acciones/{accion}", response_model=Respuesta)
def accionar(
    accion: Accion, request: Request, ue: str | None = Query(None, pattern=descubrimiento.ID_VALIDO.pattern, max_length=40)
) -> Respuesta:
    """Abre la terminal donde el administrador escribe su contraseña de sudo. No ejecuta nada por sí misma.

    Con varios UEs, las acciones de un UE (iniciar, parar, reiniciar) llevan `?ue=<id>`."""
    proteger(request)
    motivo = _motivo_desactivado()
    if motivo:
        raise HTTPException(status_code=403, detail=motivo)
    _comprobar_ue(accion, ue)
    if ue is None and accion in ACCIONES_DE_UN_UE:
        ue = descubrimiento.descubrir()[0].id  # solo hay uno: es ese
    with _cerrojo:
        if _estado().ocupado:
            raise HTTPException(status_code=409, detail="Hay otra acción en curso: espera a que termine.")
        iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        resultado = terminal.abrir_terminal(accion, ue=ue)
        if not resultado.ok:
            raise HTTPException(status_code=503, detail=resultado.mensaje)
        _peticion.update(accion=accion.value, t=time.monotonic(), iso=iso)
    return Respuesta(ok=True, mensaje=resultado.mensaje)
