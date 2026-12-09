"""Módulo Asistente. Rutas montadas bajo /api/asistente.

    GET  /estado                      ¿Puede contestar? (dependencias, Ollama y modelo) y, si no, qué hacer
    GET  /herramientas                Qué puede consultar y qué puede proponer el modelo
    POST /chat                        Mensaje del operador → respuesta en streaming (text/event-stream)
    GET  /hilos/{hilo_id}             Mensajes de una conversación y la propuesta pendiente
    POST /hilos/{hilo_id}/aprobar     El operador aprueba la propuesta: se ejecuta y el modelo lo explica
    POST /hilos/{hilo_id}/rechazar    El operador la rechaza: no se ejecuta nada
    GET  /propuestas                  Registro de auditoría

Seguridad:
  - El modelo nunca ejecuta nada: aprobar es la única forma de que una propuesta tenga efecto, y
    lo hace este router llamando a la ruta protegida de Seguridad UE que ya existe (con sus
    comprobaciones: sudo, NEMOTEL_SEGURIDAD_CONTROL=1, acción recomendada…).
  - aprobar y rechazar usan proteger() (este equipo + cabecera X-Nemotel), igual que Seguridad UE.
  - /chat exige la cabecera X-Nemotel: obliga al navegador a pedir permiso (CORS) y así otra web no
    puede poner a trabajar al modelo.

LangGraph y langchain-ollama se importan al usar el chat: sin ellos, el resto del backend arranca
igual y /estado explica qué falta.
"""

import importlib.util
import json
import uuid
from collections.abc import AsyncIterator

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from ...core.config import get_settings
from ...core.seguridad import proteger
from .ajustes import get_ajustes
from .auditoria import Auditoria as BaseDeDatos
from .herramientas import HERRAMIENTAS, ErrorHerramienta, cliente_interno, ejecutar, validar
from .schemas import Auditoria, Decision, EstadoAsistente, EstadoPropuesta, Herramienta, Hilo, MensajeChat

router = APIRouter()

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


def fabrica_modelo(ajustes):
    """El LLM que usa el agente. Las pruebas lo sustituyen por uno falso."""
    from .agente import modelo_ollama

    return modelo_ollama(ajustes)


def fabrica_clasificador(ajustes):
    """El filtro de alcance (None si está desactivado). Las pruebas lo sustituyen."""
    if not ajustes.filtro:
        return None
    from .agente import clasificador_ollama

    return clasificador_ollama(ajustes)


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
        _asistente = Asistente(
            request.app, fabrica_modelo(ajustes), ajustes, auditoria(), clasificador=fabrica_clasificador(ajustes)
        )
    return _asistente


def reiniciar() -> None:
    """Olvida el agente y la auditoría en memoria (para las pruebas)."""
    global _asistente, _auditoria
    _asistente, _auditoria = None, None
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
    ajustes = get_ajustes()
    faltan = faltan_dependencias()
    ollama_ok = modelo_ok = False
    motivo = None
    url = ajustes.ollama_url_visible
    try:
        async with httpx.AsyncClient(timeout=5, headers=ajustes.cabeceras_ollama) as cliente:
            respuesta = await cliente.get(f"{ajustes.ollama_url}/api/tags")
        if respuesta.status_code in (401, 403):
            raise PermissionError
        respuesta.raise_for_status()
        ollama_ok = True
        nombres = {m.get("name", "") for m in respuesta.json().get("models", [])}
        buscado = ajustes.modelo if ":" in ajustes.modelo else f"{ajustes.modelo}:latest"
        modelo_ok = buscado in nombres
        if not modelo_ok:
            motivo = f"Ollama no tiene el modelo «{ajustes.modelo}». Descárgalo con «ollama pull {ajustes.modelo}»."
    except PermissionError:
        motivo = f"Ollama ({url}) rechaza la autenticación (HTTP {respuesta.status_code}): revisa NEMOTEL_OLLAMA_TOKEN."
    except (httpx.HTTPError, ValueError):
        motivo = f"No se puede conectar con Ollama en {url}. Comprueba que está en marcha («ollama serve») y NEMOTEL_OLLAMA_URL."
    if faltan:
        motivo = f"Faltan dependencias del asistente ({', '.join(faltan)}): pip install -r requirements.txt"
    return EstadoAsistente(
        disponible=not faltan and ollama_ok and modelo_ok,
        modelo=ajustes.modelo,
        ollama_url=url,
        token=ajustes.ollama_token is not None,
        ollama_ok=ollama_ok,
        modelo_ok=modelo_ok,
        dependencias_ok=not faltan,
        motivo=motivo,
    )


@router.get("/herramientas", response_model=list[Herramienta])
def herramientas() -> list[Herramienta]:
    return [Herramienta(nombre=h.nombre, tipo=h.tipo, descripcion=h.descripcion) for h in HERRAMIENTAS]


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
    """La aprobación del operador: aquí, y solo aquí, se ejecuta la acción propuesta."""
    proteger(request)
    pendiente = await _pendiente_o_409(asistente, hilo_id, decision.propuesta_id)
    _en_curso.add(pendiente.id)
    try:
        try:
            # Se vuelve a validar: lo guardado en el grafo no se da por bueno sin más
            herramienta, args = validar(pendiente.herramienta, pendiente.parametros)
        except ErrorHerramienta as error:
            ok, resultado = False, str(error)
        else:
            async with cliente_interno(request.app) as cliente:
                ok, resultado = await ejecutar(cliente, herramienta, args)
        estado_final = EstadoPropuesta.aplicada if ok else EstadoPropuesta.fallida
        asistente.auditoria.guardar(pendiente)
        asistente.auditoria.decidir(pendiente.id, estado_final, resultado)
    finally:
        _en_curso.discard(pendiente.id)
    actualizada = pendiente.model_copy(update={"estado": estado_final, "resultado": resultado})
    return _sse(
        asistente.reanudar(hilo_id, {"aprobada": True, "ok": ok, "resultado": resultado}),
        primero={"tipo": "resultado", "propuesta": actualizada.model_dump(mode="json")},
    )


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

