"""Módulo Asistente. Rutas montadas bajo /api/asistente.

    GET  /estado                      ¿Puede contestar? (dependencias, niveles del continuo) y, si no, qué hacer
    GET  /herramientas                Qué puede consultar y qué puede proponer el modelo (con su perfil)
    POST /chat                        Mensaje del operador → respuesta en streaming (text/event-stream)
    GET  /hilos/{hilo_id}             Mensajes de una conversación y la propuesta pendiente
    POST /hilos/{hilo_id}/aprobar     El operador aprueba la propuesta: se ejecuta, se verifica y el modelo lo explica
    POST /hilos/{hilo_id}/rechazar    El operador la rechaza: no se ejecuta nada
    GET  /propuestas                  Registro de auditoría
    GET  /configuracion               Parámetros de configuración que se pueden cambiar y su valor actual
    POST /propuestas/{id}/revertir    Deshace un cambio de configuración aplicado

Seguridad:
  - El modelo nunca ejecuta nada: aprobar es la única forma de que una propuesta tenga efecto, y
    lo hace este router: llamando a la ruta protegida de Seguridad UE que ya existe (con sus
    comprobaciones: sudo, NEMOTEL_SEGURIDAD_CONTROL=1, acción recomendada…) o, en un cambio de
    configuración, escribiendo exactamente el diff aprobado.
  - aprobar, rechazar y revertir usan proteger() (este equipo + cabecera X-Nemotel), igual que Seguridad UE.
  - /chat exige la cabecera X-Nemotel: obliga al navegador a pedir permiso (CORS) y así otra web no
    puede poner a trabajar al modelo.

LangGraph y langchain-ollama/langchain-openai se importan al usar el chat: sin ellos, el resto del backend arranca
igual y /estado explica qué falta.
"""

import asyncio
import importlib.util
import json
import os
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from ...core.config import get_settings
from ...core.seguridad import proteger
from .ajustes import get_ajustes
from .auditoria import Auditoria as BaseDeDatos
from .herramientas import HERRAMIENTAS, ErrorHerramienta, cliente_interno, ejecutar, pasos_de, validar
from . import configuracion as cfg
from .plan import ResultadoPlan, ejecutar_plan, resumir
from .verificacion import verificar
from .schemas import (
    Auditoria,
    Decision,
    EstadoAsistente,
    EstadoNivel,
    EstadoPropuesta,
    Herramienta,
    Hilo,
    MensajeChat,
    PasoPlan,
    Propuesta,
)

_precarga = None  # estado de la precarga del modelo de Edge local (continuum.EstadoPrecarga)


@asynccontextmanager
async def ciclo_de_vida(app):
    """Al arrancar el backend, precarga en segundo plano el modelo de Edge si es local, para que esté
    listo cuando caigan los niveles superiores. Al pararlo, cancela la tarea."""
    tarea = asyncio.create_task(_precargar_edge())
    try:
        yield
    finally:
        tarea.cancel()


async def _precargar_edge() -> None:
    global _precarga
    from .continuum import EstadoPrecarga, es_local, leer_niveles, mantener_precargado

    ajustes = get_ajustes()
    try:
        edge = next((n for n in leer_niveles(ajustes) if n.nombre == "edge"), None)
    except ValueError:
        return  # configuración errónea: /estado lo explica
    if edge is None or not es_local(edge):
        return
    _precarga = EstadoPrecarga()
    if not ajustes.precarga:
        _precarga.estado = "desactivada"
        return
    await mantener_precargado(edge, _precarga)


router = APIRouter(lifespan=ciclo_de_vida)

DEPENDENCIAS = ("langgraph", "langchain_core", "langchain_ollama")

# --- Estado del módulo (uno por proceso) ------------------------------------------------------

_asistente = None
_auditoria: BaseDeDatos | None = None
_en_curso: set[str] = set()  # propuestas que se están aprobando o rechazando ahora (evita la doble pulsación)


def auditoria() -> BaseDeDatos:
    """Con datos reales se guarda en SQLite; con datos de ejemplo, en memoria."""
    global _auditoria
    if _auditoria is None:
        _auditoria = BaseDeDatos(get_ajustes().db if get_settings().source == "real" else None)
    return _auditoria


def faltan_dependencias() -> list[str]:
    return [d for d in DEPENDENCIAS if importlib.util.find_spec(d) is None]


_disponibilidad = None  # qué niveles del continuo están disponibles (compartido por agente, filtro y /estado)


def disponibilidad():
    global _disponibilidad
    if _disponibilidad is None:
        from .continuum import Disponibilidad

        ajustes = get_ajustes()
        _disponibilidad = Disponibilidad(ajustes.continuum_ttl, ajustes.continuum_sondeo)
    return _disponibilidad


def fabrica_modelo(ajustes):
    """El LLM que usa el agente: el continuo Edge-Cloud. Las pruebas lo sustituyen por uno falso."""
    from .agente import modelo_continuo

    return modelo_continuo(ajustes, disponibilidad())


def fabrica_clasificador(ajustes, llm=None):
    """El filtro de alcance (None si está desactivado), sobre el mismo continuo que el agente."""
    if not ajustes.filtro:
        return None
    from .agente import clasificador_ollama

    return clasificador_ollama(ajustes, llm)


def obtener_asistente(request: Request):
    global _asistente
    if _asistente is None:
        faltan = faltan_dependencias()
        if faltan:
            raise HTTPException(
                status_code=503,
                detail=f"Faltan dependencias del asistente ({', '.join(faltan)}): pip install -r requirements.txt",
            )
        from .agente import Asistente

        ajustes = get_ajustes()
        llm = fabrica_modelo(ajustes)
        _asistente = Asistente(
            request.app, llm, ajustes, auditoria(), clasificador=fabrica_clasificador(ajustes, llm)
        )
    return _asistente


def reiniciar() -> None:
    """Olvida el agente y la auditoría en memoria (para las pruebas)."""
    global _asistente, _auditoria, _disponibilidad, _precarga
    _asistente, _auditoria, _disponibilidad, _precarga = None, None, None, None
    _en_curso.clear()


# --- Streaming -------------------------------------------------------------------------------


def _sse(eventos: AsyncIterator[dict], primero: dict | None = None) -> StreamingResponse:
    async def cuerpo():
        if primero is not None:
            yield f"data: {json.dumps(primero, ensure_ascii=False)}\n\n"
        async for evento in eventos:
            yield f"data: {json.dumps(evento, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        cuerpo(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


# --- Rutas ----------------------------------------------------------------------------------


@router.get("/estado", response_model=EstadoAsistente)
async def estado() -> EstadoAsistente:
    """Comprueba de nuevo cada nivel del continuo (Cloud → Fog → Edge) y dice cuál se usaría."""
    from .continuum import SIN_NIVELES, leer_niveles, superior_e_inferior

    ajustes = get_ajustes()
    faltan = faltan_dependencias()
    niveles = leer_niveles(ajustes)
    disp = disponibilidad()
    await asyncio.gather(*(disp.estado(n, forzar=True) for n in niveles))
    estados = []
    responde = False
    for n in niveles:
        sonda = disp.ultima(n)
        responde = responde or bool(sonda and sonda.responde)
        estados.append(
            EstadoNivel(
                nombre=n.nombre,
                etiqueta=n.etiqueta,
                url=n.url_visible,
                modelo=n.modelo,
                token=n.token is not None,
                disponible=bool(sonda and sonda.disponible),
                motivo=sonda.motivo if sonda else None,
                perfil=n.perfil,
                razonar=n.razonar,
                precarga=_precarga.estado if n.nombre == "edge" and _precarga else None,
                precarga_motivo=_precarga.motivo if n.nombre == "edge" and _precarga else None,
            )
        )
    activo = next((e for e in estados if e.disponible), None)
    principal = activo or (estados[-1] if estados else None)  # sin ninguno disponible, el inferior
    superior, inferior = superior_e_inferior(niveles)
    if faltan:
        motivo = f"Faltan dependencias del asistente ({', '.join(faltan)}): pip install -r requirements.txt"
    elif not estados:
        motivo = SIN_NIVELES
    elif activo is None:
        motivo = "Ningún nivel del continuo Edge-Cloud está disponible. " + "; ".join(
            f"{e.etiqueta}: {e.motivo}" for e in estados
        )
    else:
        motivo = None
    return EstadoAsistente(
        disponible=not faltan and activo is not None,
        modelo=principal.modelo if principal else ajustes.modelo,
        ollama_url=principal.url if principal else "",
        token=principal.token if principal else False,
        ollama_ok=responde,
        modelo_ok=activo is not None,
        dependencias_ok=not faltan,
        motivo=motivo,
        nivel=activo.nombre if activo else None,
        perfil=activo.perfil if activo else None,
        niveles=estados,
        superior=superior.nombre if superior else None,
        inferior=inferior.nombre if inferior else None,
    )


@router.get("/herramientas", response_model=list[Herramienta])
def herramientas() -> list[Herramienta]:
    return [Herramienta(nombre=h.nombre, tipo=h.tipo, descripcion=h.descripcion, perfil=h.perfil) for h in HERRAMIENTAS]


@router.post("/chat")
async def chat(mensaje: MensajeChat, request: Request, asistente=Depends(obtener_asistente)) -> StreamingResponse:
    if request.headers.get("x-nemotel") != "1":
        raise HTTPException(status_code=403, detail="Falta la cabecera «X-Nemotel: 1» de la interfaz de NEMOTEL.")
    hilo_id = mensaje.hilo_id or uuid.uuid4().hex[:16]
    if await asistente.pendiente(hilo_id) is not None:
        raise HTTPException(status_code=409, detail="Hay una acción pendiente: apruébala o recházala antes de seguir.")
    return _sse(asistente.conversar(hilo_id, mensaje.texto), primero={"tipo": "hilo", "hilo_id": hilo_id})


@router.get("/hilos/{hilo_id}", response_model=Hilo)
async def hilo(hilo_id: str, asistente=Depends(obtener_asistente)) -> Hilo:
    return Hilo(hilo_id=hilo_id, mensajes=await asistente.mensajes(hilo_id), pendiente=await asistente.pendiente(hilo_id))


async def _pendiente_o_409(asistente, hilo_id: str, propuesta_id: str):
    pendiente = await asistente.pendiente(hilo_id)
    if pendiente is None or pendiente.id != propuesta_id:
        raise HTTPException(
            status_code=409,
            detail="Esa propuesta ya no está pendiente (ya se decidió o el backend se reinició y se perdió la conversación).",
        )
    if propuesta_id in _en_curso:
        raise HTTPException(status_code=409, detail="Esa propuesta ya se está procesando.")
    return pendiente


@router.post("/hilos/{hilo_id}/aprobar")
async def aprobar(
    hilo_id: str, decision: Decision, request: Request, asistente=Depends(obtener_asistente)
) -> StreamingResponse:
    """La aprobación del operador: aquí, y solo aquí, se ejecuta la acción propuesta. Después se
    comprueba su efecto (verificacion.py) y el modelo lo explica."""
    proteger(request)
    pendiente = await _pendiente_o_409(asistente, hilo_id, decision.propuesta_id)
    _en_curso.add(pendiente.id)
    if pendiente.herramienta == "plan_de_acciones":
        return _aprobar_plan(hilo_id, pendiente, request, asistente)
    try:
        previa = asistente.auditoria.obtener(pendiente.id)
        if previa and previa.estado in (EstadoPropuesta.aplicada, EstadoPropuesta.fallida):
            # Ya se ejecutó (p. ej. se cortó la conexión mientras se verificaba): no se repite
            ok, resultado, herramienta, args = previa.estado is EstadoPropuesta.aplicada, previa.resultado, None, None
        else:
            try:
                # Se vuelve a validar: lo guardado en el grafo no se da por bueno sin más
                herramienta, args = validar(pendiente.herramienta, pendiente.parametros)
            except ErrorHerramienta as error:
                ok, resultado, herramienta, args = False, str(error), None, None
            else:
                if herramienta.nombre == "cambiar_configuracion":
                    ok, resultado = _aplicar_configuracion(pendiente, args)
                else:
                    async with cliente_interno(request.app) as cliente:
                        ok, resultado = await ejecutar(cliente, herramienta, args)
            asistente.auditoria.guardar(pendiente)
            asistente.auditoria.decidir(
                pendiente.id, EstadoPropuesta.aplicada if ok else EstadoPropuesta.fallida, resultado
            )
    except BaseException:
        _en_curso.discard(pendiente.id)
        raise
    actualizada = pendiente.model_copy(
        update={"estado": EstadoPropuesta.aplicada if ok else EstadoPropuesta.fallida, "resultado": resultado}
    )

    async def eventos():
        try:
            yield {"tipo": "resultado", "propuesta": actualizada.model_dump(mode="json")}
            decision_operador = {"aprobada": True, "ok": ok, "resultado": resultado}
            if ok:
                verificada = previa if previa and previa.verificacion else None
                if verificada is None and herramienta is not None:
                    en_curso = actualizada.model_copy(update={"verificacion": "verificando"})
                    yield {"tipo": "verificacion", "propuesta": en_curso.model_dump(mode="json")}
                    async with cliente_interno(request.app) as cliente:
                        v = await verificar(cliente, herramienta.nombre, args.model_dump())
                    asistente.auditoria.verificar(pendiente.id, v.estado, v.detalle)
                    cambios = {"verificacion": v.estado, "verificacion_detalle": v.detalle}
                    if v.estado == "error":  # el laboratorio terminó con error: la acción ha fallado
                        asistente.auditoria.decidir(pendiente.id, EstadoPropuesta.fallida, resultado)
                        cambios["estado"] = EstadoPropuesta.fallida
                    verificada = actualizada.model_copy(update=cambios)
                if verificada is not None:
                    final = actualizada.model_copy(
                        update={
                            "estado": verificada.estado,
                            "verificacion": verificada.verificacion,
                            "verificacion_detalle": verificada.verificacion_detalle,
                        }
                    )
                    yield {"tipo": "verificacion", "propuesta": final.model_dump(mode="json")}
                    decision_operador.update(
                        verificacion=verificada.verificacion, verificacion_detalle=verificada.verificacion_detalle
                    )
            _en_curso.discard(pendiente.id)
            async for evento in asistente.reanudar(hilo_id, decision_operador):
                yield evento
        finally:
            _en_curso.discard(pendiente.id)

    return _sse(eventos())


def carpeta_respaldos() -> Path:
    """Dónde se guardan las copias de los ficheros antes de cambiarlos (para revertir)."""
    valor = os.getenv("NEMOTEL_ASISTENTE_RESPALDOS")
    return Path(valor).expanduser() if valor else get_ajustes().db.parent / "config_respaldo"


def _aplicar_configuracion(pendiente: Propuesta, args) -> tuple[bool, str]:
    """Escribe el cambio aprobado: exactamente el diff de la tarjeta, o nada."""
    try:
        return True, cfg.aplicar(
            pendiente.id, args.elemento, args.parametro, args.valor, pendiente.diff, carpeta_respaldos()
        )
    except cfg.ErrorConfiguracion as error:
        return False, str(error)


@router.get("/configuracion")
def configuracion() -> dict:
    """Los parámetros que el asistente puede cambiar, con su valor actual en cada fichero."""
    return {
        "parametros": [
            {"elemento": p.elementos, "nombre": p.nombre, "descripcion": p.descripcion, "valores": p.rango(), "riesgo": p.riesgo}
            for p in cfg.PARAMETROS
        ],
        "elementos": cfg.valores(),
        "nota": "Un cambio no tiene efecto hasta reiniciar el elemento.",
    }


@router.post("/propuestas/{propuesta_id}/revertir")
def revertir(propuesta_id: str, request: Request) -> dict:
    """Deshace un cambio de configuración aplicado (restaura la copia), si nadie ha tocado el fichero después."""
    proteger(request)
    datos = auditoria()
    propuesta = datos.obtener(propuesta_id)
    if propuesta is None or propuesta.herramienta != "cambiar_configuracion":
        raise HTTPException(status_code=404, detail="No hay ningún cambio de configuración con ese identificador.")
    if propuesta.estado is not EstadoPropuesta.aplicada:
        raise HTTPException(status_code=409, detail=f"Solo se revierte un cambio aplicado (este está {propuesta.estado.value}).")
    try:
        reversion = cfg.revertir(propuesta_id, carpeta_respaldos())
    except cfg.ErrorConfiguracion as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    datos.decidir(propuesta_id, EstadoPropuesta.revertida, reversion.mensaje)
    # La comprobación de ahora (el valor de antes), no la del cambio que se ha deshecho
    datos.verificar(propuesta_id, "verificada" if reversion.verificada else "no_verificada", reversion.detalle)
    return datos.obtener(propuesta_id).model_dump(mode="json")


_tareas: set[asyncio.Task] = set()  # planes en ejecución (siguen aunque se corte la conexión)


def _aprobar_plan(hilo_id: str, pendiente: Propuesta, request: Request, asistente) -> StreamingResponse:
    """Un plan de varias acciones: los pasos se ejecutan en orden, verificando cada uno (plan.py).

    Se ejecuta en una tarea aparte y no dentro de la respuesta: si se corta la conexión a mitad, el plan
    no se queda a medias. Al aprobar otra vez, se usa el resultado guardado en la auditoría."""
    previa = asistente.auditoria.obtener(pendiente.id)
    en_curso = pendiente.model_copy(update={"estado": EstadoPropuesta.en_curso, "verificacion": "verificando"})
    cola: asyncio.Queue = asyncio.Queue()

    async def correr() -> Propuesta:
        try:
            if previa and previa.estado in (EstadoPropuesta.aplicada, EstadoPropuesta.fallida):
                return previa  # ya se ejecutó: no se repite
            asistente.auditoria.guardar(pendiente)
            asistente.auditoria.decidir(pendiente.id, EstadoPropuesta.en_curso, None)
            try:
                _, args = validar(pendiente.herramienta, pendiente.parametros)
            except ErrorHerramienta as error:
                pasos, res = [], ResultadoPlan(False, str(error), "error", str(error))
            else:
                pasos = [PasoPlan(herramienta=h.nombre, titulo=h.titulo(a), parametros=a.model_dump()) for h, a in pasos_de(args)]
                try:
                    async with cliente_interno(request.app) as cliente:
                        # ejecutar y verificar se buscan aquí (en las pruebas se sustituyen)
                        async for estado in ejecutar_plan(cliente, args, pasos, ejecutar, verificar):
                            asistente.auditoria.actualizar_pasos(pendiente.id, estado)
                            await cola.put([p.model_copy() for p in estado])
                except Exception as error:  # nunca deja el plan «en curso» para siempre
                    for p in pasos:
                        if p.estado in ("pendiente", "en_curso"):
                            p.estado, p.detalle = "fallida", f"error inesperado: {error}"
                res = resumir(pasos)
            estado_final = EstadoPropuesta.aplicada if res.ok else EstadoPropuesta.fallida
            asistente.auditoria.decidir(pendiente.id, estado_final, res.resultado)
            asistente.auditoria.verificar(pendiente.id, res.verificacion, res.detalle)
            asistente.auditoria.actualizar_pasos(pendiente.id, pasos)
            return pendiente.model_copy(
                update={
                    "estado": estado_final,
                    "resultado": res.resultado,
                    "verificacion": res.verificacion,
                    "verificacion_detalle": res.detalle,
                    "pasos": pasos,
                }
            )
        finally:
            await cola.put(None)

    tarea = asyncio.create_task(correr())
    _tareas.add(tarea)
    tarea.add_done_callback(_tareas.discard)
    tarea.add_done_callback(lambda _t: _en_curso.discard(pendiente.id))

    async def eventos():
        yield {"tipo": "plan", "propuesta": en_curso.model_dump(mode="json")}
        while (pasos := await cola.get()) is not None:
            yield {"tipo": "plan", "propuesta": en_curso.model_copy(update={"pasos": pasos}).model_dump(mode="json")}
        final = await tarea
        yield {"tipo": "resultado", "propuesta": final.model_dump(mode="json")}
        decision_operador = {
            "aprobada": True,
            "ok": final.estado is EstadoPropuesta.aplicada,
            "resultado": final.resultado,
            "verificacion": final.verificacion,
            "verificacion_detalle": final.verificacion_detalle,
        }
        async for evento in asistente.reanudar(hilo_id, decision_operador):
            yield evento

    return _sse(eventos())


@router.post("/hilos/{hilo_id}/rechazar")
async def rechazar(
    hilo_id: str, decision: Decision, request: Request, asistente=Depends(obtener_asistente)
) -> StreamingResponse:
    proteger(request)
    pendiente = await _pendiente_o_409(asistente, hilo_id, decision.propuesta_id)
    asistente.auditoria.guardar(pendiente)
    asistente.auditoria.decidir(pendiente.id, EstadoPropuesta.rechazada, "rechazada por el operador")
    actualizada = pendiente.model_copy(update={"estado": EstadoPropuesta.rechazada, "resultado": "rechazada por el operador"})
    return _sse(
        asistente.reanudar(hilo_id, {"aprobada": False}),
        primero={"tipo": "resultado", "propuesta": actualizada.model_dump(mode="json")},
    )


@router.get("/propuestas", response_model=Auditoria)
def propuestas(limite: int = 50) -> Auditoria:
    datos = auditoria()
    if not datos.disponible:
        return Auditoria(disponible=False, motivo=datos.motivo)
    return Auditoria(disponible=True, propuestas=datos.listar(max(1, min(limite, 200))))

