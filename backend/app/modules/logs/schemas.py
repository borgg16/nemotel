"""Contrato del módulo Logs: la forma de lo que devuelve la API.

Tres cosas:
  - Las **fuentes**: los registros de texto (gNB, core, cada UE, el control de NEMOTEL) y las capturas PCAP.
  - Los **eventos**: cada línea de un registro, ya interpretada (fecha, nivel, capa, mensaje), y agrupada
    con sus repeticiones si se pide.
  - Los **paquetes**: lo que tshark decodifica de una captura, con los mismos ajustes de Wireshark que se
    usaron al instalar el laboratorio (DLT de usuario, MAC-NR por UDP).

El nivel de un evento no es un estado de telemetría (`app.core.estado`): es la gravedad que escribió el
programa. Usa los nombres de los estados que coinciden (critical, serious, warning) para que la interfaz los
pinte con el mismo color e icono, y añade «info» y «debug», que no son alarmas.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from ...core.estado import Estado

Nivel = Literal["critical", "serious", "warning", "info", "debug"]
Bloque = Literal["gnb", "core", "ue", "control"]
TipoFuente = Literal["log", "consola", "contenedor", "captura"]
Origen = Literal["mock", "real"]

# Orden de gravedad: sirve para «nivel mínimo».
ORDEN_NIVEL: dict[str, int] = {"debug": 0, "info": 1, "warning": 2, "serious": 3, "critical": 4}


class Fuente(BaseModel):
    id: str  # gnb, gnb.consola, core, ue.ue1, ue.ue1.consola, control, gnb.mac, ue.ue1.nas…
    nombre: str
    bloque: Bloque
    tipo: TipoFuente
    ue: str | None = None  # el UE al que pertenece (su netns), si es de un UE
    ruta: str | None = None
    disponible: bool
    estado: Estado  # ok: se puede leer; nodata: debería existir y no está; na: desactivado en la configuración
    detalle: str | None = None
    tamano_bytes: int | None = None
    modificado: datetime | None = None
    protocolos: str | None = None  # solo capturas: qué decodifica Wireshark (p. ej. «MAC-NR · RRC · NAS-5GS»)


class Hito(BaseModel):
    ts: datetime | None = None
    texto: str
    estado: Estado


class ResumenUE(BaseModel):
    """Lo que dice la consola de un UE sobre su conexión: para revisar un UE sin leer su registro entero."""

    id: str
    imsi: str | None = None
    ip: str | None = None
    estado: Estado
    resumen: str
    hitos: list[Hito]


class Fuentes(BaseModel):
    ts: datetime
    source: Origen
    registros: list[Fuente]
    capturas: list[Fuente]
    ues: list[ResumenUE]
    tshark: str | None = None  # versión de tshark, o None si no está instalado


class Evento(BaseModel):
    id: str
    ts: datetime | None = None
    fuente: str
    bloque: Bloque
    nivel: Nivel
    capa: str | None = None  # capa del gNB o del UE (PHY, MAC, RRC, NGAP…) o función del core (amf, smf, upf…)
    mensaje: str
    crudo: str  # la línea tal cual (con sus líneas de continuación)
    repeticiones: int = 1
    primera: datetime | None = None  # con agrupación: la primera vez que apareció


class EstadoLectura(BaseModel):
    fuente: str
    estado: Estado
    detalle: str | None = None
    leidos_bytes: int = 0
    desde: datetime | None = None  # el evento más antiguo leído


class Eventos(BaseModel):
    ts: datetime
    source: Origen
    filtro: str | None = None  # id del filtro rápido aplicado
    eventos: list[Evento]
    recuento: dict[str, int]  # por nivel, sobre lo leído y antes de filtrar por nivel o texto
    capas: list[str]  # las capas que aparecen en lo leído (para el selector)
    coincidencias: int  # eventos que cumplen los filtros (antes de recortar a `limite`)
    truncado: bool
    lecturas: list[EstadoLectura]


class Paquete(BaseModel):
    numero: int
    ts: datetime | None = None
    longitud: int | None = None
    protocolo: str
    info: str
    direccion: Literal["UL", "DL"] | None = None
    rnti: str | None = None
    aviso: Estado | None = None  # warning/serious si Wireshark marca el paquete (malformado, aviso experto)


class Paquetes(BaseModel):
    ts: datetime
    source: Origen
    captura: Fuente
    filtro: str | None = None  # id del filtro rápido
    filtro_wireshark: str | None = None  # el filtro de visualización que se aplicó
    paquetes: list[Paquete]
    truncado: bool
    aviso: str | None = None  # p. ej. «la captura se está escribiendo»
    orden_wireshark: str | None = None  # la misma vista en Wireshark, lista para copiar


class DetallePaquete(BaseModel):
    captura: str
    numero: int
    texto: str  # árbol de protocolos (tshark -V)


class FiltroLogs(BaseModel):
    bloques: list[Bloque] | None = None
    nivel_min: Nivel | None = None
    capas: list[str] | None = None
    excluir_capas: list[str] | None = None
    patron: str | None = None  # expresión regular (sin distinguir mayúsculas)


class FiltroRapido(BaseModel):
    id: str
    nombre: str
    descripcion: str
    grupo: Literal["diagnostico", "procedimiento", "radio"]
    logs: FiltroLogs | None = None
    wireshark: str | None = None  # filtro de visualización de Wireshark
    capturas: list[str] | None = None  # tipos de captura donde tiene sentido (mac, ngap, nas)


class Filtros(BaseModel):
    filtros: list[FiltroRapido]


class FicheroSesion(BaseModel):
    nombre: str
    bytes: int


class SesionGuardada(BaseModel):
    id: str                # 2026-12-10_183012
    fin: datetime          # cuándo se guardó (hora local con zona)
    ficheros: list[FicheroSesion]
    problemas: int         # líneas con errores o avisos en sus logs


class SesionesGuardadas(BaseModel):
    carpeta: str
    existe: bool
    sesiones: list[SesionGuardada]


class LineaSesion(BaseModel):
    n: int                 # número de línea en el fichero (desde 1)
    texto: str


class LineasSesion(BaseModel):
    sesion: str
    fichero: str
    total: int             # líneas que cumplen el filtro (se devuelven las últimas `limite`)
    lineas: list[LineaSesion]
