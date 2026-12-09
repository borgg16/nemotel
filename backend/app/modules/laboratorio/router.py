"""Módulo Laboratorio: arrancar, parar y reiniciar el core, el gNB y el UE. Rutas bajo /api/laboratorio.

    GET  /estado               cómo está cada pieza, si se puede actuar y el progreso de la última acción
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

from fastapi import APIRouter, HTTPException, Request

from ...core.config import get_settings
from ...core.seguridad import proteger
from . import lectura, progreso, terminal
from .schemas import Accion, EstadoLab, Progreso, Respuesta

router = APIRouter()

SH = lectura.sh_real  # se puede sustituir en las pruebas
HUECO_S = 15  # lo que se espera a que el script escriba su estado tras abrir la terminal

_cerrojo = threading.Lock()
_peticion: dict = {"accion": None, "t": 0.0, "iso": ""}


def _proceso(variable: str, por_defecto: str) -> str:
    return Path(os.getenv(variable, por_defecto)).name


def _motivo_desactivado() -> str | None:
    if get_settings().source != "real":
        return "Con datos de ejemplo no se controla el laboratorio: arranca el backend con NEMOTEL_SOURCE=real."
    return terminal.motivo_no_disponible()


def _estado() -> EstadoLab:
    motivo = _motivo_desactivado()
    datos = progreso.leer()
    actual = Progreso(datos["estado"]) if datos else None
    accion, mensaje = (datos or {}).get("accion"), (datos or {}).get("mensaje")

    # Entre abrir la terminal y que el script escriba su primer estado pasa un momento
    reciente = _peticion["accion"] and time.monotonic() - _peticion["t"] < HUECO_S
    if reciente and (datos is None or datos.get("accion") != _peticion["accion"] or datos.get("inicio", "") < _peticion["iso"]):
        actual, accion, mensaje, datos = Progreso.esperando_clave, _peticion["accion"], "Abriendo la terminal…", datos or {}

    s = get_settings()
    gnb = _proceso("NEMOTEL_GNB_BIN", "gnb")
    ue = _proceso("NEMOTEL_SRSUE_BIN", "srsue")
    gnb_vivo = lectura.proceso_vivo(gnb, SH)
    return EstadoLab(
        habilitado=motivo is None,
        motivo=motivo,
        ocupado=actual in progreso.PENDIENTES,
        core=lectura.core_en_marcha(s.core_container, SH),
        gnb=gnb_vivo,
        n2=lectura.n2_conectado(SH) if gnb_vivo else False,
        ue=lectura.proceso_vivo(ue, SH),
        accion=accion,
        progreso=actual,
        mensaje=mensaje,
        usuario=datos.get("usuario") if datos else None,
        inicio=datos.get("inicio") if datos else None,
        fin=datos.get("fin") or None if datos else None,
    )


@router.get("/estado", response_model=EstadoLab)
def estado() -> EstadoLab:
    return _estado()


@router.post("/acciones/{accion}", response_model=Respuesta)
def accionar(accion: Accion, request: Request) -> Respuesta:
    """Abre la terminal donde el administrador escribe su contraseña de sudo. No ejecuta nada por sí misma."""
    proteger(request)
    motivo = _motivo_desactivado()
    if motivo:
        raise HTTPException(status_code=403, detail=motivo)
    with _cerrojo:
        if _estado().ocupado:
            raise HTTPException(status_code=409, detail="Hay otra acción en curso: espera a que termine.")
        iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        resultado = terminal.abrir_terminal(accion)
        if not resultado.ok:
            raise HTTPException(status_code=503, detail=resultado.mensaje)
        _peticion.update(accion=accion.value, t=time.monotonic(), iso=iso)
    return Respuesta(ok=True, mensaje=resultado.mensaje)
