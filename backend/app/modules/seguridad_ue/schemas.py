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
    limitado: bool = False                    # con la subida limitada desde este módulo (laboratorio.py)
    controlable: bool = False                 # el módulo puede actuar sobre él (el UE que lanza el laboratorio)


class Factor(BaseModel):
    """Un motivo de riesgo detectado por una regla, explicado para el operador."""

    id: str           # id de la regla que lo detectó (ver GET /reglas)
    titulo: str
    detalle: str
    puntos: int       # lo que suma a la puntuación de riesgo
    estado: Estado    # gravedad de este factor por sí solo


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


# --- Laboratorio: control, simulador de ataques y acciones --------------------------------------


class AccionLab(str, Enum):
    """Acciones de control del laboratorio (la secuencia del portal de Edison)."""

    preparar_red = "preparar_red"    # ruta del equipo a los UEs y espacio de nombres del UE
    iniciar_core = "iniciar_core"
    parar_core = "parar_core"
    iniciar_gnb = "iniciar_gnb"
    parar_gnb = "parar_gnb"          # para también el UE
    reiniciar_gnb = "reiniciar_gnb"  # y vuelve a lanzar el UE si estaba en marcha
    iniciar_ue = "iniciar_ue"        # reinicia el gNB si hace falta (con ZMQ el UE necesita un gNB recién arrancado)
    parar_ue = "parar_ue"
    reiniciar_ue = "reiniciar_ue"
    # T15: todo de una vez (lo que hace lab.sh start / stop)
    levantar_todo = "levantar_todo"              # core si hace falta, red de métricas, gNB, UE, túnel y NAT
    detener_todo = "detener_todo"                # simulador, UE y gNB, y guarda los logs de la sesión
    detener_todo_y_core = "detener_todo_y_core"  # lo anterior y además core, Grafana, rutas, netns y NAT


class Direccion(str, Enum):
    subida = "subida"   # el UE envía (uplink)
    bajada = "bajada"   # el UE recibe (downlink)


class Protocolo(str, Enum):
    udp = "udp"   # caudal fijo: inunda aunque la celda no dé más
    tcp = "tcp"   # se adapta a la celda


class PasoSecuencia(BaseModel):
    """Un paso de la secuencia de arranque (T24)."""

    id: str
    nombre: str
    estado: str                      # pendiente | en_curso | ok | aviso | error | omitido
    inicio: datetime | None = None
    fin: datetime | None = None
    duracion_s: float | None = None  # lo que tardó (o lleva, si está en curso)
    desde_inicio_s: float | None = None  # cuándo terminó, contado desde el inicio de la secuencia
    detalle: str | None = None


class Secuencia(BaseModel):
    """La secuencia de arranque del laboratorio: gNB → «gNB started» → N2 → UE → IP → túnel."""

    accion: str                      # iniciar_ue, reiniciar_gnb…
    inicio: datetime
    fin: datetime | None = None
    estado: str                      # en_curso | ok | error
    total_s: float                   # tiempo total (o el que lleva)
    mensaje: str | None = None
    pasos: list[PasoSecuencia]


class Secuencias(BaseModel):
    """Respuesta de GET /api/seguridad_ue/secuencias: los últimos arranques con su tiempo."""

    disponible: bool
    secuencias: list[Secuencia] = Field(default_factory=list)


class EstadoControl(BaseModel):
    """Respuesta de GET /api/seguridad_ue/control. Lo que no se puede comprobar llega como None."""

    habilitado: bool
    motivo: str | None = None           # por qué está desactivado
    ocupado: bool = False
    accion_en_curso: str | None = None
    mensaje: str | None = None          # resultado o progreso de la última acción
    core: bool | None = None
    gnb: bool | None = None
    n2: bool | None = None              # asociación SCTP del gNB con el AMF
    ue: bool | None = None
    ue_ip: str | None = None
    simulador_activo: bool = False
    simulador_mensaje: str | None = None
    secuencia: Secuencia | None = None  # la secuencia de arranque en curso o la última (T24)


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


class EventoHist(BaseModel):
    ts: datetime
    tipo: str                 # estado | accion | simulador | control
    ue: str | None = None
    detalle: str
    resultado: str            # ok | error | info


class Historial(BaseModel):
    """Respuesta de GET /api/seguridad_ue/historial."""

    disponible: bool
    motivo: str | None = None
    registros: list[RegistroHist] = Field(default_factory=list)
    eventos: list[EventoHist] = Field(default_factory=list)


class FicheroSesion(BaseModel):
    nombre: str
    bytes: int


class SesionGuardada(BaseModel):
    """Una sesión del laboratorio guardada por lab.sh (archivo.py)."""

    id: str                    # «2026-12-03_203612»: fecha y hora local en que terminó
    fin: datetime
    ficheros: list[FicheroSesion]
    registros: int             # intentos de registro en su ue.log
    fallos: int
    problemas: int             # líneas de ue.log con errores o avisos


class SesionesGuardadas(BaseModel):
    """Respuesta de GET /api/seguridad_ue/sesiones."""

    carpeta: str
    existe: bool
    sesiones: list[SesionGuardada] = Field(default_factory=list)


class LineasFichero(BaseModel):
    """Respuesta de GET /api/seguridad_ue/sesiones/{sesion}/{fichero}: las últimas líneas que
    cumplen el filtro."""

    sesion: str
    fichero: str
    total: int                 # cuántas líneas cumplen el filtro
    lineas: list[str]          # las últimas `limite` de ellas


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
