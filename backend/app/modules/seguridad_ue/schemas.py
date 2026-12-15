"""Contrato de datos del módulo Seguridad UE: la forma de lo que devuelve la API.

Hay dos niveles:
  - `Observacion`: lo que una fuente (mock hoy, laboratorio después) sabe de un UE, sin juicio.
  - `UE`: la misma información ya evaluada por las reglas (reglas.py): factores, riesgo,
    estado y recomendación. El juicio lo hace siempre el backend; el frontend solo pinta.
"""

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field

from ...core.estado import Estado  # los seis estados comunes (ok, warning, serious, critical, nodata, na)
from ...core.evidencia import Evidencia  # de dónde sale cada dato (línea de log, muestra del gNB u orden)


class Modo(str, Enum):
    """Política de mitigación elegida por el operador."""

    avisar = "avisar"                  # solo se avisa; no se proponen acciones con efecto
    semiautomatico = "semiautomatico"  # las acciones se proponen y el operador debe aprobarlas
    automatico = "automatico"          # las acciones se aplicarían solas (visibles y reversibles)


class EstadoSeguridad(str, Enum):
    normal = "normal"
    observacion = "observacion"  # algún factor de riesgo, sin llegar a sospechoso
    sospechoso = "sospechoso"
    bloqueado = "bloqueado"
    sin_datos = "sin_datos"      # la fuente no tiene ninguna medida del UE


class Accion(str, Enum):
    vigilar = "vigilar"
    limitar = "limitar"
    bloquear = "bloquear"
    liberar = "liberar"


class Tramite(str, Enum):
    """Qué pasaría con la acción recomendada según el modo elegido."""

    solo_aviso = "solo_aviso"
    requiere_aprobacion = "requiere_aprobacion"
    automatica = "automatica"


class Punto(BaseModel):
    ts: datetime
    value: float


class Observacion(BaseModel):
    """Datos de un UE tal como llegan de la fuente. Lo que puede no existir es opcional."""

    id: str                                   # identificador estable del UE en esta pantalla
    rnti: str | None = None
    imsi: str | None = None
    ip: str | None = None
    dnn: str | None = None
    ul_mbps: float | None = None              # tráfico de subida actual
    dl_mbps: float | None = None              # tráfico de bajada actual
    serie_ul: list[Punto] = Field(default_factory=list)  # subida de los últimos minutos, de antigua a reciente
    registros_ultimo_min: int | None = None   # intentos de registro en el último minuto
    fallos_registro_ultimo_min: int | None = None  # intentos fallidos en el último minuto
    bloqueado: bool = False                   # bloqueado desde este módulo (historial.py)
    limitado: bool = False                    # con la subida limitada desde este módulo (acciones.py)
    controlable: bool = False                 # el módulo puede actuar sobre él (el UE que lanza el laboratorio)
    # Evidencias: la muestra del WebSocket del gNB del tráfico actual y las líneas de ue.log contadas
    evidencias_ul: list[Evidencia] = Field(default_factory=list)
    evidencias_registros: list[Evidencia] = Field(default_factory=list)
    evidencias_fallos: list[Evidencia] = Field(default_factory=list)


class Factor(BaseModel):
    """Un motivo de riesgo detectado por una regla, explicado para el operador."""

    id: str           # id de la regla que lo detectó (ver GET /reglas)
    titulo: str
    detalle: str
    puntos: int       # lo que suma a la puntuación de riesgo
    estado: Estado    # gravedad de este factor por sí solo
    evidencias: list[Evidencia] = Field(default_factory=list)  # de dónde sale (muestra del gNB, líneas de ue.log)


class Recomendacion(BaseModel):
    accion: Accion
    motivo: str
    tramite: Tramite
    # Solo se ejecuta con datos reales y el control del laboratorio activado (ajustes.py).
    ejecutable: bool = False
    nota: str | None = None  # por qué no se puede ejecutar, o qué pasará al ejecutarla


class UE(BaseModel):
    """Un UE evaluado. Respuesta de GET /api/seguridad_ue/ues/{id} y fila de la tabla."""

    id: str
    rnti: str | None = None
    imsi: str | None = None
    ip: str | None = None
    dnn: str | None = None
    ul_mbps: float | None = None
    dl_mbps: float | None = None
    linea_base_ul_mbps: float | None = None   # subida habitual del UE (percentil 95); None si no hay historial
    ratio_ul: float | None = None             # subida actual / línea base; None si no se puede calcular
    serie_ul: list[Punto] = Field(default_factory=list)
    registros_ultimo_min: int | None = None
    fallos_registro_ultimo_min: int | None = None
    riesgo: int | None = None                 # 0 a 100; None si no hay datos para evaluar
    estado: Estado                            # color de la fila: ok, warning, serious, critical o nodata
    seguridad: EstadoSeguridad
    factores: list[Factor] = Field(default_factory=list)
    recomendacion: Recomendacion | None = None
    limitado: bool = False                    # tiene la subida limitada (acción «limitar»)
    source: str                               # «mock» o «real»


class Resumen(BaseModel):
    total: int
    normales: int
    observacion: int
    sospechosos: int
    bloqueados: int
    sin_datos: int


class Panorama(BaseModel):
    """Respuesta de GET /api/seguridad_ue/panorama: todo lo que necesita la pantalla."""

    ts: datetime
    source: str
    metodo: str = "reglas"   # «reglas» hoy; «ml» cuando exista el modelo
    modo: Modo
    resumen: Resumen
    ues: list[UE]            # ordenados de mayor a menor riesgo; los que no tienen datos, al final
    acciones_disponibles: list[Accion] = Field(default_factory=list)  # las que se pueden ejecutar ahora
    avisos: list[str] = Field(default_factory=list)  # por qué faltan datos (fuente real)


class Regla(BaseModel):
    """Una regla de detección y sus umbrales, para que el operador sepa qué se vigila."""

    id: str
    titulo: str
    descripcion: str
    umbrales: dict[str, float]  # nombre legible del umbral → valor


class EstadoModo(BaseModel):
    """Respuesta de GET y POST /api/seguridad_ue/modo."""

    modo: Modo
    descripcion: str


# --- Acciones sobre el UE y simulador de ataques (acciones.py) ----------------------------------


class Direccion(str, Enum):
    subida = "subida"   # el UE envía (uplink)
    bajada = "bajada"   # el UE recibe (downlink)


class Protocolo(str, Enum):
    udp = "udp"   # caudal fijo: inunda aunque la celda no dé más
    tcp = "tcp"   # se adapta a la celda


class EstadoControl(BaseModel):
    """Respuesta de GET /api/seguridad_ue/control: si se pueden ejecutar acciones sobre el UE y el simulador, y
    qué está en marcha (solo lectura; arrancar y parar el laboratorio es del módulo Laboratorio). Lo que no se
    puede comprobar llega como None."""

    habilitado: bool
    motivo: str | None = None           # por qué está desactivado
    terminal: bool = False              # cada acción pide la contraseña de sudo en una terminal del equipo
    ocupado: bool = False
    accion_en_curso: str | None = None
    mensaje: str | None = None          # resultado o progreso de la última acción
    core: bool | None = None
    gnb: bool | None = None
    n2: bool | None = None              # asociación SCTP del gNB con el AMF
    ue: bool | None = None
    ue_ip: str | None = None
    simulador_habilitado: bool = False
    simulador_motivo: str | None = None # por qué no se puede simular
    simulador_terminal: bool = False    # la contraseña de sudo se pide en una terminal del equipo
    simulador_activo: bool = False      # en curso, o esperando la contraseña
    simulador_fase: str | None = None   # esperando_clave | en_curso | ok | error
    simulador_mensaje: str | None = None
    limitado: bool = False              # el UE del laboratorio tiene la subida limitada


class Respuesta(BaseModel):
    ok: bool
    mensaje: str


class FaseRegistro(BaseModel):
    nombre: str
    segundos: float


class RegistroHist(BaseModel):
    inicio: datetime
    ok: bool
    causa: str | None = None
    rnti: str | None = None
    ip: str | None = None
    imsi: str | None = None
    duracion_s: float
    fases: list[FaseRegistro]
    evidencias: list[Evidencia] = Field(default_factory=list)  # la línea de ue.log de cada hito del intento


class EventoHist(BaseModel):
    ts: datetime
    tipo: str                 # estado | accion | simulador | control
    ue: str | None = None
    detalle: str
    resultado: str            # ok | error | info
    evidencias: list[Evidencia] = Field(default_factory=list)  # lo que lo provocó: factores, órdenes y su salida


class Historial(BaseModel):
    """Respuesta de GET /api/seguridad_ue/historial."""

    disponible: bool
    motivo: str | None = None
    registros: list[RegistroHist] = Field(default_factory=list)
    eventos: list[EventoHist] = Field(default_factory=list)


class AjusteLab(BaseModel):
    """Un ajuste del laboratorio: su valor, de dónde sale y, si falta, qué hacer."""

    clave: str
    titulo: str
    valor: str
    variable: str | None = None    # la variable NEMOTEL_* que lo fija
    origen: str                    # «nemotel.env o variable», «buscado» o «fijo»
    estado: Estado                 # ok, warning (aún no existe), critical (falta) o na (no se comprueba)
    mensaje: str | None = None     # dónde se buscó y qué variable fijar


class ConfiguracionLab(BaseModel):
    """Respuesta de GET /api/seguridad_ue/configuracion."""

    fichero_env: str | None        # el nemotel.env que cargó el script de arranque, si cargó alguno
    faltan: int                    # ajustes en rojo
    ajustes: list[AjusteLab]
