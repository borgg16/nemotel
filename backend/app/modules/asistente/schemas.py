"""Contrato de la API del Asistente (/api/asistente/...).

El chat responde en streaming (text/event-stream). Cada evento es una línea `data: {json}`
con un campo `tipo`:

    {"tipo": "hilo", "hilo_id": "…"}                         primer evento: el hilo de la conversación
    {"tipo": "texto", "texto": "…"}                         trozo de la respuesta del modelo
    {"tipo": "herramienta", "nombre": "…", "args": {…}}      el modelo consulta una herramienta
    {"tipo": "estado", "estado": {…}}                        resumen de estado de Salud para la tarjeta del chat
                                                             (estado global, titular, detalle y elementos)
    {"tipo": "propuesta", "propuesta": {Propuesta}}          acción en espera de aprobación
    {"tipo": "resultado", "propuesta": {Propuesta}}          decisión del operador y resultado (aprobar/rechazar)
    {"tipo": "aviso", "detalle": "…"}                        nota del sistema (p. ej. se corrige al modelo)
    {"tipo": "error", "detalle": "…"}                        algo falló (Ollama caído…)
    {"tipo": "fin", "hilo_id": "…"}                          fin de la respuesta

Los campos de `Propuesta` siguen la propuesta del servicio de acciones compartido
(docs/MODULOS.md, sección 10) para poder migrar a él sin cambiar la interfaz.
"""

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class Riesgo(str, Enum):
    bajo = "bajo"
    medio = "medio"
    alto = "alto"


class EstadoPropuesta(str, Enum):
    propuesta = "propuesta"    # esperando al operador
    rechazada = "rechazada"
    aplicada = "aplicada"      # aprobada y ejecutada con éxito
    fallida = "fallida"        # aprobada, pero la ejecución devolvió error


class MensajeChat(BaseModel):
    texto: str = Field(min_length=1, max_length=4000)
    hilo_id: str | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class Propuesta(BaseModel):
    id: str                          # el id de la llamada a la herramienta: único y estable
    hilo_id: str
    modulo: str = "asistente"
    herramienta: str
    titulo: str                      # «Parar el gNB», «Simular UDP de subida a 50 Mb/s…»
    parametros: dict[str, Any]
    riesgo: Riesgo
    revertible: bool
    estado: EstadoPropuesta = EstadoPropuesta.propuesta
    ts: datetime
    resultado: str | None = None
    aviso: str | None = None         # p. ej. acción forzada que las reglas no recomiendan


class Decision(BaseModel):
    propuesta_id: str


class EstadoAsistente(BaseModel):
    """GET /api/asistente/estado: si el asistente puede contestar y, si no, por qué y qué hacer."""

    disponible: bool
    modelo: str
    ollama_url: str                  # sin credenciales
    token: bool = False              # si se envía token a Ollama (nunca el token en sí)
    ollama_ok: bool
    modelo_ok: bool
    dependencias_ok: bool
    motivo: str | None = None


class MensajeHilo(BaseModel):
    rol: str                         # usuario | asistente | herramienta
    texto: str
    nombre: str | None = None        # herramienta consultada
    estado: dict[str, Any] | None = None  # tarjeta de estado (consulta de salud)
    propuesta: Propuesta | None = None    # tarjeta de una acción ya decidida


class Hilo(BaseModel):
    hilo_id: str
    mensajes: list[MensajeHilo]
    pendiente: Propuesta | None = None


class Herramienta(BaseModel):
    nombre: str
    tipo: str                        # lectura | accion
    descripcion: str


class Auditoria(BaseModel):
    disponible: bool
    motivo: str | None = None
    propuestas: list[Propuesta] = Field(default_factory=list)
