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
    {"tipo": "verificacion", "propuesta": {Propuesta}}       comprobación del efecto de la acción aprobada
                                                             (primero «verificando», después el resultado)
    {"tipo": "plan", "propuesta": {Propuesta}}               un plan aprobado en ejecución: el estado de cada paso
                                                             (después, «resultado» con el plan terminado)
    {"tipo": "nivel", "nivel": "fog", "etiqueta": "Fog", "modelo": "…"}
                                                             nivel del continuo Edge-Cloud que ha respondido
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
    en_curso = "en_curso"      # aprobada y ejecutándose (un plan de varios pasos)
    revertida = "revertida"    # aplicada y deshecha después (cambio de configuración)
    rechazada = "rechazada"
    aplicada = "aplicada"      # aprobada y ejecutada con éxito
    fallida = "fallida"        # aprobada, pero la ejecución devolvió error


class MensajeChat(BaseModel):
    texto: str = Field(min_length=1, max_length=4000)
    hilo_id: str | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class PasoPlan(BaseModel):
    """Un paso de un plan de varias acciones (herramienta plan_de_acciones)."""

    herramienta: str
    titulo: str
    parametros: dict[str, Any]
    # pendiente | en_curso | verificada | sin_verificar | no_verificada | error | fallida | omitido
    estado: str = "pendiente"
    detalle: str | None = None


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
    # Tras ejecutarla: si se ve su efecto (verificacion.py)
    verificacion: str | None = None  # verificando | verificada | no_verificada | error | sin_verificar
    verificacion_detalle: str | None = None
    pasos: list[PasoPlan] | None = None  # solo en un plan: sus acciones, en orden, con su estado
    diff: str | None = None  # solo en un cambio de configuración: el diff unificado exacto que se aplicará


class Decision(BaseModel):
    propuesta_id: str


class EstadoNivel(BaseModel):
    """Un nivel del continuo Edge-Cloud (continuum.py)."""

    nombre: str                      # cloud | fog | edge
    etiqueta: str                    # Cloud | Fog | Edge
    url: str                         # sin credenciales
    modelo: str
    token: bool = False              # si se envía token (nunca el token en sí)
    disponible: bool
    motivo: str | None = None        # por qué no está disponible
    perfil: str = "basico"           # basico | avanzado: qué funciones ofrece este nivel
    razonar: bool = False            # el modelo razona antes de responder
    precarga: str | None = None      # solo Edge local: pendiente | cargando | lista | error | desactivada
    precarga_motivo: str | None = None


class EstadoAsistente(BaseModel):
    """GET /api/asistente/estado: si el asistente puede contestar y, si no, por qué y qué hacer.
    `modelo`, `ollama_url` y `token` son los del nivel activo (o los del inferior si no hay ninguno)."""

    disponible: bool
    modelo: str
    ollama_url: str                  # sin credenciales
    token: bool = False              # si se envía token a Ollama (nunca el token en sí)
    ollama_ok: bool                  # algún Ollama responde
    modelo_ok: bool                  # algún nivel está disponible (responde y tiene el modelo)
    dependencias_ok: bool
    motivo: str | None = None
    nivel: str | None = None         # nivel activo: el más potente disponible
    niveles: list[EstadoNivel] = Field(default_factory=list)  # de Cloud a Edge, solo los configurados
    perfil: str | None = None        # perfil del nivel activo (basico | avanzado)
    superior: str | None = None      # el primer nivel configurado (el que se intenta antes)
    inferior: str | None = None      # el último (el último recurso); con uno solo, el mismo


class MensajeHilo(BaseModel):
    rol: str                         # usuario | asistente | herramienta
    texto: str
    nombre: str | None = None        # herramienta consultada
    estado: dict[str, Any] | None = None  # tarjeta de estado (consulta de salud)
    propuesta: Propuesta | None = None    # tarjeta de una acción ya decidida
    nivel: str | None = None              # nivel del continuo que dio la respuesta (cloud, fog, edge)


class Hilo(BaseModel):
    hilo_id: str
    mensajes: list[MensajeHilo]
    pendiente: Propuesta | None = None


class Herramienta(BaseModel):
    nombre: str
    tipo: str                        # lectura | accion
    descripcion: str
    perfil: str = "basico"           # perfil mínimo del nivel que puede usarla


class Auditoria(BaseModel):
    disponible: bool
    motivo: str | None = None
    propuestas: list[Propuesta] = Field(default_factory=list)
