"""Contrato del módulo Resumen: el plan de direcciones e interfaces del laboratorio."""

from pydantic import BaseModel


class Nodo(BaseModel):
    id: str               # host, amf, upf, ogstun, ue.<netns>, metricas, grafana
    nombre: str
    ip: str | None = None
    detalle: str | None = None


class Interfaz(BaseModel):
    id: str               # n2, n3, n6, zmq_dl, zmq_ul, metricas
    nombre: str           # «N2 (NGAP)», «ZMQ bajada»…
    desde: str            # id del nodo
    hasta: str
    protocolo: str        # SCTP, GTP-U/UDP, IP, ZMQ/TCP, WebSocket
    puerto: str | None = None
    detalle: str | None = None


class Direcciones(BaseModel):
    """Respuesta de GET /api/resumen/direcciones. Sale de nemotel.env y de las configuraciones del gNB y
    de los UEs (lo configurado; si está en marcha lo dice el módulo Laboratorio)."""

    nodos: list[Nodo]
    interfaces: list[Interfaz]
    fuentes: list[str]    # de dónde ha salido cada dato (ficheros leídos)
