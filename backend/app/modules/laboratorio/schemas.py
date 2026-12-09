"""Contrato de la API de control del laboratorio (/api/laboratorio)."""

from enum import Enum

from pydantic import BaseModel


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
    iniciar_todo = "iniciar_todo"
    parar_todo = "parar_todo"
    reiniciar_todo = "reiniciar_todo"


class Progreso(str, Enum):
    esperando_clave = "esperando_clave"  # la terminal está abierta y pide la contraseña de sudo
    en_curso = "en_curso"
    ok = "ok"
    error = "error"


class EstadoLab(BaseModel):
    """Respuesta de GET /api/laboratorio/estado. Lo que no se puede comprobar llega como None."""

    habilitado: bool
    motivo: str | None = None          # por qué no se puede actuar (datos de ejemplo, sin terminal…)
    ocupado: bool = False              # hay una acción esperando la contraseña o ejecutándose
    core: bool | None = None
    gnb: bool | None = None
    n2: bool | None = None             # asociación SCTP del gNB con el AMF
    ue: bool | None = None
    accion: str | None = None          # la última acción pedida desde la terminal
    progreso: Progreso | None = None
    mensaje: str | None = None         # el paso en curso o el resultado
    usuario: str | None = None         # quién la ejecutó (el usuario de la terminal)
    inicio: str | None = None
    fin: str | None = None


class Respuesta(BaseModel):
    ok: bool
    mensaje: str
