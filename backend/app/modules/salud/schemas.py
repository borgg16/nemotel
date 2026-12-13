"""Contrato de datos del módulo Salud: la forma de lo que devuelve la API."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from ...core.estado import Estado  # los seis estados son comunes a todos los módulos


class Umbrales(BaseModel):
    warn: float | None = None
    crit: float | None = None


class Metrica(BaseModel):
    value: float | str | None
    unit: str | None = None
    state: Estado
    thresholds: Umbrales | None = None
    ts: datetime
    source: str


# --- Bloques de la pantalla de Salud (Fase 1.2) ---


class Indicador(Metrica):
    """Una métrica con nombre: lo que pinta una celda de la pantalla."""

    id: str
    label: str
    note: str | None = None  # línea de apoyo bajo la cifra, p. ej. «Sin pérdida IQ»


class Punto(BaseModel):
    ts: datetime
    value: float


class Serie(BaseModel):
    """Datos de una mini-gráfica (sparkline)."""

    title: str
    summary: str | None = None  # p. ej. "Estable", "Óptimo"
    unit: str | None = None  # p. ej. "Mb/s": el frontend dibuja el tráfico con la escala anclada en 0
    points: list[Punto]


class ResumenGlobal(BaseModel):
    """Aviso global de la parte superior: estado, motivo y recuento de subsistemas."""

    state: Estado
    headline: str
    detail: str | None = None
    evaluated: int
    total: int
    counts: dict[Estado, int]


class Direccion(BaseModel):
    """Una dirección IP o puerto de un componente (T21), comprobada en vivo: ok si se ve, nodata si no."""

    label: str                  # p. ej. «AMF · N2»
    value: str                  # p. ej. «10.53.1.2:38412/SCTP»
    state: Estado
    detail: str | None = None   # interfaz, contenedor o por qué no se ve


class Tarjeta(BaseModel):
    """Una de las cuatro tarjetas: gNB, Core, UEs y Host."""

    id: Literal["gnb", "core", "ues", "host"]
    title: str
    subtitle: str | None = None
    state: Estado
    indicators: list[Indicador]
    trend: Serie | None = None
    addresses: list[Direccion] | None = None  # T21: IPs y puertos del componente


class Overview(BaseModel):
    """Respuesta de GET /api/salud/overview."""

    ts: datetime
    global_status: ResumenGlobal
    cards: list[Tarjeta]


class Proceso(BaseModel):
    """Inspección de un proceso (p. ej. gnb). Respuesta de GET /api/salud/process/{nombre}."""

    name: str
    pid: int | None = None
    threads: int | None = None
    policy: str | None = None  # p. ej. "SCHED_FIFO (prioridad 98)"
    indicators: list[Indicador]


class Comprobacion(Indicador):
    """Una fila de la tabla de comprobaciones de salud."""

    detail: str | None = None


class TablaComprobaciones(BaseModel):
    probes: int
    rows: list[Comprobacion]
    note: str | None = None


class UEConectado(BaseModel):
    """Una fila de la tabla de UEs. El IMSI es opcional: puede no estar disponible."""

    ue_id: int
    rnti: str
    imsi: str | None = None
    snr_db: float | None  # None si el gNB no tiene medida (UE en reposo)
    bler_pct: float | None  # None si aún no ha habido transmisiones
    mcs: int
    dl_mbps: float
    ul_mbps: float
    state: Estado
    reason: str | None = None


class TablaUEs(BaseModel):
    """Respuesta de GET /api/salud/ues."""

    band: str | None = None
    mimo: str | None = None
    ues: list[UEConectado]
    total_dl_mbps: float
    total_ul_mbps: float


class Meta(BaseModel):
    """Respuesta de GET /api/salud/meta."""

    lab_name: str
    node_name: str
    plmn: str
    gnbs: list[str]
    telemetry_interval_ms: int
    version: str


class Snapshot(BaseModel):
    """Respuesta de GET /api/salud/snapshot: todo lo que pinta la pantalla, en una sola petición.

    Solo `overview` es imprescindible. Si otro bloque falla, llega a None y su motivo en `errors`,
    para que la interfaz pueda mostrar el resto.
    """

    ts: datetime
    source: str  # «mock» o «real»
    meta: Meta | None = None
    overview: Overview
    ues: TablaUEs | None = None
    comprobaciones: TablaComprobaciones | None = None
    proceso: Proceso | None = None
    errors: dict[str, str] = Field(default_factory=dict)
