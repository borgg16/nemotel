"""Contrato de la API de control del laboratorio (/api/laboratorio)."""

from enum import Enum

from datetime import datetime

from pydantic import BaseModel, Field

from ...core.evidencia import Evidencia


class Accion(str, Enum):
    """Las acciones permitidas. Es una lista cerrada: la API no acepta nada más y el script scripts/lab.sh
    las vuelve a comprobar."""

    iniciar_core = "iniciar_core"
    parar_core = "parar_core"
    reiniciar_core = "reiniciar_core"
    iniciar_gnb = "iniciar_gnb"
    parar_gnb = "parar_gnb"
    reiniciar_gnb = "reiniciar_gnb"
    iniciar_ue = "iniciar_ue"
    parar_ue = "parar_ue"
    reiniciar_ue = "reiniciar_ue"
    iniciar_ues = "iniciar_ues"  # todos los UEs
    parar_ues = "parar_ues"
    iniciar_todo = "iniciar_todo"
    parar_todo = "parar_todo"
    reiniciar_todo = "reiniciar_todo"


class Progreso(str, Enum):
    esperando_clave = "esperando_clave"  # la terminal está abierta y pide la contraseña de sudo
    en_curso = "en_curso"
    ok = "ok"
    error = "error"


# Las acciones que se aplican a un UE concreto (el resto no admiten el parámetro `ue`)
ACCIONES_DE_UN_UE = {Accion.iniciar_ue, Accion.parar_ue, Accion.reiniciar_ue}


class UEEstado(BaseModel):
    """Un UE: cada configuración de srsue es uno, identificado por el netns de su sección [gw]."""

    id: str
    imsi: str | None = None
    en_marcha: bool | None = None


class Paso(BaseModel):
    """Un paso de la secuencia de una acción (T24), con su hora de inicio y de fin y sus evidencias."""

    n: int
    texto: str
    inicio: datetime
    fin: datetime | None = None
    duracion_s: float | None = None          # lo que tardó (o lo que lleva, si sigue en curso)
    desde_inicio_s: float | None = None      # cuándo terminó, contado desde el principio de la acción
    estado: str                              # en_curso | ok | aviso | error
    evidencias: list[Evidencia] = Field(default_factory=list)


class Secuencia(BaseModel):
    """Una acción del laboratorio paso a paso. La última se conserva hasta la siguiente."""

    accion: str
    ue: str | None = None
    usuario: str | None = None
    inicio: datetime
    fin: datetime | None = None
    estado: str                              # en_curso | ok | error
    mensaje: str | None = None
    total_s: float | None = None             # tiempo total (o el que lleva)
    pasos: list[Paso]


class Secuencias(BaseModel):
    secuencias: list[Secuencia]              # de la más reciente a la más antigua


class EstadoLab(BaseModel):
    """Respuesta de GET /api/laboratorio/estado. Lo que no se puede comprobar llega como None."""

    habilitado: bool
    motivo: str | None = None          # por qué no se puede actuar (datos de ejemplo, sin terminal…)
    ocupado: bool = False              # hay una acción esperando la contraseña o ejecutándose
    core: bool | None = None
    gnb: bool | None = None
    n2: bool | None = None             # asociación SCTP del gNB con el AMF
    ue: bool | None = None             # algún UE en marcha
    ues: list[UEEstado] = []           # cada UE por separado
    accion: str | None = None          # la última acción pedida desde la terminal
    accion_ue: str | None = None       # a qué UE se aplicó, si la acción era de un UE
    progreso: Progreso | None = None
    mensaje: str | None = None         # el paso en curso o el resultado
    usuario: str | None = None         # quién la ejecutó (el usuario de la terminal)
    inicio: str | None = None
    fin: str | None = None
    secuencia: Secuencia | None = None   # la acción en curso o la última, paso a paso (T24)


class Respuesta(BaseModel):
    ok: bool
    mensaje: str
