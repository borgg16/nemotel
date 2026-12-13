"""Detección de UEs maliciosos por reglas explicables.

Cada regla mira un aspecto de la `Observacion` de un UE y, si encuentra algo, devuelve un
`Factor` con su explicación y sus puntos. La suma de puntos (hasta 100) es el riesgo, y del
riesgo salen el estado (color), la clasificación de seguridad y la acción recomendada.

Es el primer paso de la propuesta: reglas claras que se pueden comprobar a mano. El modelo de
aprendizaje automático, cuando exista, podrá sustituir o complementar a `evaluar` devolviendo
los mismos modelos.
"""

import math
from datetime import datetime

from ...core.estado import Estado
from .schemas import (
    UE,
    Accion,
    EstadoSeguridad,
    Factor,
    Modo,
    Observacion,
    Panorama,
    Punto,
    Recomendacion,
    Regla,
    Resumen,
    Tramite,
)

# --- Umbrales ------------------------------------------------------------------------------

# Exceso de subida respecto a lo habitual del propio UE
UL_MINIMO_MBPS = 2.0      # por debajo de esto no se marca, sea cual sea la proporción
PISO_BASE_MBPS = 0.5      # línea base mínima: un UE casi inactivo no dispara con poco tráfico
RATIO_AVISO = 3.0
RATIO_ALTO = 6.0
PUNTOS_UL_AVISO = 35
PUNTOS_UL_ALTO = 60
VENTANA_RECIENTE = 3      # últimos puntos de la serie: lo actual, excluido de la línea base
MIN_HISTORIAL = 6         # puntos de historial necesarios para calcular la línea base

# Tormenta de señalización: muchos intentos de registro en un minuto
REGISTROS_AVISO = 5
REGISTROS_ALTO = 10
PUNTOS_REGISTROS_AVISO = 25
PUNTOS_REGISTROS_ALTO = 40

# Fallos de registro o autenticación repetidos (p. ej. claves de SIM incorrectas)
FALLOS_AVISO = 3
FALLOS_ALTO = 6
PUNTOS_FALLOS_AVISO = 30
PUNTOS_FALLOS_ALTO = 50

# Del riesgo al estado y a la clasificación
RIESGO_OBSERVACION = 25
RIESGO_SOSPECHOSO = 50
RIESGO_CRITICO = 75   # a partir de aquí se recomienda bloquear en vez de limitar

NOTA_ACCIONES = (
    "No se ejecuta: hacen falta datos reales del laboratorio y el control activado "
    "(backend con sudo y NEMOTEL_SEGURIDAD_CONTROL=1)."
)
NOTA_MODO_AVISAR = "Modo «solo avisar»: no se ejecutan acciones."
NOTA_NO_DISPONIBLE = "Esta acción aún no se puede aplicar en este laboratorio."
NOTA_NO_CONTROLABLE = (
    "Solo se puede actuar sobre el UE que lanza el laboratorio (el de ue_zmq.conf), y este no lo es."
)
NOTA_APROBACION = "Se ejecuta al pulsar el botón (tu aprobación) y queda en el historial."
NOTA_AUTOMATICO = "La ejecución automática aún no está activada: se ejecuta al pulsar el botón."

REGLAS = [
    Regla(
        id="exceso_ul",
        titulo="Exceso de subida",
        descripcion=(
            "La subida actual supera varias veces la habitual del propio UE (percentil 95 de su "
            "historial reciente). Típico de una inundación de tráfico o de un dispositivo comprometido."
        ),
        umbrales={
            "Subida mínima (Mb/s)": UL_MINIMO_MBPS,
            "Veces lo habitual para avisar": RATIO_AVISO,
            "Veces lo habitual para riesgo alto": RATIO_ALTO,
            "Puntos de aviso": PUNTOS_UL_AVISO,
            "Puntos de riesgo alto": PUNTOS_UL_ALTO,
        },
    ),
    Regla(
        id="tormenta_registros",
        titulo="Tormenta de señalización",
        descripcion=(
            "Demasiados intentos de registro en un minuto. Satura el AMF aunque el UE no envíe datos."
        ),
        umbrales={
            "Registros por minuto para avisar": REGISTROS_AVISO,
            "Registros por minuto para riesgo alto": REGISTROS_ALTO,
            "Puntos de aviso": PUNTOS_REGISTROS_AVISO,
            "Puntos de riesgo alto": PUNTOS_REGISTROS_ALTO,
        },
    ),
    Regla(
        id="fallos_registro",
        titulo="Fallos de registro repetidos",
        descripcion=(
            "Varios intentos de registro fallidos en un minuto, por ejemplo por autenticación "
            "rechazada. Puede indicar una SIM clonada o un intento de suplantación."
        ),
        umbrales={
            "Fallos por minuto para avisar": FALLOS_AVISO,
            "Fallos por minuto para riesgo alto": FALLOS_ALTO,
            "Puntos de aviso": PUNTOS_FALLOS_AVISO,
            "Puntos de riesgo alto": PUNTOS_FALLOS_ALTO,
        },
    ),
]


# --- Utilidades ------------------------------------------------------------------------------

def _num(valor: float) -> str:
    """28.94 → "28,9" (una cifra decimal y coma, como el resto de la interfaz)."""
    return f"{valor:.1f}".replace(".", ",")


def percentil(valores: list[float], p: float) -> float:
    """Percentil por el método del rango más cercano: p=95 sobre 20 valores es el 19.º ordenado."""
    if not valores:
        raise ValueError("percentil de una lista vacía")
    ordenados = sorted(valores)
    k = max(1, math.ceil(p / 100 * len(ordenados)))
    return ordenados[k - 1]


def linea_base_ul(serie: list[Punto]) -> float | None:
    """Subida habitual del UE: percentil 95 de la serie sin los puntos más recientes.

    Los puntos recientes se excluyen para que un ataque en curso no eleve su propia línea base.
    Sin historial suficiente devuelve None y la regla de exceso no se evalúa.
    """
    historial = [p.value for p in serie[:-VENTANA_RECIENTE]] if len(serie) > VENTANA_RECIENTE else []
    if len(historial) < MIN_HISTORIAL:
        return None
    return percentil(historial, 95)


def _estado_por_riesgo(riesgo: int) -> Estado:
    """Color de un riesgo (o de los puntos de un factor por sí solo): la misma escala para ambos."""
    if riesgo >= RIESGO_CRITICO:
        return Estado.critical
    if riesgo >= RIESGO_SOSPECHOSO:
        return Estado.serious
    if riesgo >= RIESGO_OBSERVACION:
        return Estado.warning
    return Estado.ok


# --- Reglas -------------------------------------------------------------------------------

def _regla_exceso_ul(obs: Observacion, base: float | None) -> Factor | None:
    if obs.ul_mbps is None or base is None or obs.ul_mbps < UL_MINIMO_MBPS:
        return None
    ratio = obs.ul_mbps / max(base, PISO_BASE_MBPS)
    if ratio < RATIO_AVISO:
        return None
    puntos = PUNTOS_UL_ALTO if ratio >= RATIO_ALTO else PUNTOS_UL_AVISO
    return Factor(
        id="exceso_ul",
        titulo="Exceso de subida",
        detalle=(
            f"Subida actual de {_num(obs.ul_mbps)} Mb/s, {_num(ratio)} veces su habitual "
            f"(percentil 95: {_num(base)} Mb/s)."
        ),
        puntos=puntos,
        estado=_estado_por_riesgo(puntos),
        evidencias=obs.evidencias_ul,
    )


def _regla_tormenta_registros(obs: Observacion) -> Factor | None:
    n = obs.registros_ultimo_min
    if n is None or n < REGISTROS_AVISO:
        return None
    puntos = PUNTOS_REGISTROS_ALTO if n >= REGISTROS_ALTO else PUNTOS_REGISTROS_AVISO
    return Factor(
        id="tormenta_registros",
        titulo="Tormenta de señalización",
        detalle=f"{n} intentos de registro en el último minuto (aviso desde {REGISTROS_AVISO}).",
        puntos=puntos,
        estado=_estado_por_riesgo(puntos),
        evidencias=obs.evidencias_registros,
    )


def _regla_fallos_registro(obs: Observacion) -> Factor | None:
    n = obs.fallos_registro_ultimo_min
    if n is None or n < FALLOS_AVISO:
        return None
    puntos = PUNTOS_FALLOS_ALTO if n >= FALLOS_ALTO else PUNTOS_FALLOS_AVISO
    return Factor(
        id="fallos_registro",
        titulo="Fallos de registro repetidos",
        detalle=f"{n} intentos de registro fallidos en el último minuto (aviso desde {FALLOS_AVISO}).",
        puntos=puntos,
        estado=_estado_por_riesgo(puntos),
        evidencias=obs.evidencias_fallos,
    )


# --- Evaluación --------------------------------------------------------------------------

def _seguridad_por_riesgo(riesgo: int) -> EstadoSeguridad:
    if riesgo >= RIESGO_SOSPECHOSO:
        return EstadoSeguridad.sospechoso
    if riesgo >= RIESGO_OBSERVACION:
        return EstadoSeguridad.observacion
    return EstadoSeguridad.normal


def _tramite(accion: Accion, modo: Modo) -> Tramite:
    if accion is Accion.vigilar or modo is Modo.avisar:
        return Tramite.solo_aviso
    if modo is Modo.semiautomatico:
        return Tramite.requiere_aprobacion
    return Tramite.automatica


# (¿se aplica?, acción, motivo), de más a menos grave: gana la primera que se aplica.
# Cada condición recibe (seguridad, riesgo, limitado).
_RECOMENDACIONES = [
    (lambda s, r, lim: s is EstadoSeguridad.bloqueado,
     Accion.liberar, "El UE está bloqueado. Libéralo solo cuando se haya revisado la causa."),
    (lambda s, r, lim: s is EstadoSeguridad.sospechoso and r is not None and r >= RIESGO_CRITICO,
     Accion.bloquear, "Riesgo crítico: aislar el UE para proteger la celda y el core."),
    (lambda s, r, lim: lim and s is EstadoSeguridad.sospechoso,
     Accion.bloquear, "Sigue siendo sospechoso con la subida limitada: aislar el UE."),
    # El límite le impide superar el umbral de subida: lo siguiente es quitarlo tras revisarlo
    (lambda s, r, lim: lim,
     Accion.liberar, "Tiene la subida limitada. Quita el límite cuando se haya revisado el UE."),
    (lambda s, r, lim: s is EstadoSeguridad.sospechoso,
     Accion.limitar, "Riesgo alto: limitar su caudal mientras se investiga."),
    (lambda s, r, lim: s is EstadoSeguridad.observacion,
     Accion.vigilar, "Riesgo moderado: vigilar su evolución."),
]


def _accion_recomendada(
    seguridad: EstadoSeguridad, riesgo: int | None, limitado: bool
) -> tuple[Accion, str] | None:
    """Qué hacer con el UE y por qué (None: nada que recomendar)."""
    return next(
        ((accion, motivo) for aplica, accion, motivo in _RECOMENDACIONES if aplica(seguridad, riesgo, limitado)),
        None,
    )


def _por_que_no_se_puede(
    accion: Accion, modo: Modo, disponibles: frozenset[Accion], motivo_no_disponible: str, controlable: bool
) -> str | None:
    """El primer motivo por el que la acción no se puede ejecutar desde NEMOTEL, o None si se puede."""
    if modo is Modo.avisar:
        return NOTA_MODO_AVISAR
    if not disponibles:
        return motivo_no_disponible
    if not controlable:
        return NOTA_NO_CONTROLABLE
    if accion not in disponibles:
        return NOTA_NO_DISPONIBLE
    return None


def _recomendacion(
    seguridad: EstadoSeguridad,
    riesgo: int | None,
    modo: Modo,
    disponibles: frozenset[Accion],
    motivo_no_disponible: str,
    limitado: bool = False,
    controlable: bool = False,
) -> Recomendacion | None:
    recomendada = _accion_recomendada(seguridad, riesgo, limitado)
    if recomendada is None:
        return None
    accion, motivo = recomendada
    tramite = _tramite(accion, modo)
    if accion is Accion.vigilar:
        return Recomendacion(accion=accion, motivo=motivo, tramite=tramite)
    impedimento = _por_que_no_se_puede(accion, modo, disponibles, motivo_no_disponible, controlable)
    if impedimento is not None:
        return Recomendacion(accion=accion, motivo=motivo, tramite=tramite, ejecutable=False, nota=impedimento)
    nota = NOTA_AUTOMATICO if modo is Modo.automatico else NOTA_APROBACION
    return Recomendacion(accion=accion, motivo=motivo, tramite=tramite, ejecutable=True, nota=nota)


def evaluar(
    obs: Observacion,
    modo: Modo,
    source: str,
    disponibles: frozenset[Accion] = frozenset(),
    motivo_no_disponible: str = NOTA_ACCIONES,
) -> UE:
    """Aplica todas las reglas a un UE y devuelve su evaluación completa.

    `disponibles` son las acciones que se pueden ejecutar ahora mismo en el laboratorio; si no hay
    ninguna, `motivo_no_disponible` explica por qué (datos de ejemplo, control desactivado…).
    """
    base = linea_base_ul(obs.serie_ul)
    ratio = (
        round(obs.ul_mbps / max(base, PISO_BASE_MBPS), 1)
        if obs.ul_mbps is not None and base is not None
        else None
    )
    sin_medidas = (
        obs.ul_mbps is None and obs.registros_ultimo_min is None and obs.fallos_registro_ultimo_min is None
    )

    factores = [
        f
        for f in (
            _regla_exceso_ul(obs, base),
            _regla_tormenta_registros(obs),
            _regla_fallos_registro(obs),
        )
        if f is not None
    ]

    if sin_medidas:
        # Un UE del que no sabemos nada es «sin datos», nunca «correcto».
        riesgo, estado, seguridad = None, Estado.nodata, EstadoSeguridad.sin_datos
    else:
        riesgo = min(100, sum(f.puntos for f in factores))
        estado, seguridad = _estado_por_riesgo(riesgo), _seguridad_por_riesgo(riesgo)

    if obs.bloqueado:
        # Un UE bloqueado no tiene servicio: se pinta como grave hasta que se libere,
        # sea cual sea su riesgo actual (sin tráfico, el riesgo medido baja solo).
        seguridad = EstadoSeguridad.bloqueado
        if estado is not Estado.critical:
            estado = Estado.serious

    return UE(
        id=obs.id,
        rnti=obs.rnti,
        imsi=obs.imsi,
        ip=obs.ip,
        dnn=obs.dnn,
        ul_mbps=obs.ul_mbps,
        dl_mbps=obs.dl_mbps,
        linea_base_ul_mbps=None if base is None else round(base, 2),
        ratio_ul=ratio,
        serie_ul=obs.serie_ul,
        registros_ultimo_min=obs.registros_ultimo_min,
        fallos_registro_ultimo_min=obs.fallos_registro_ultimo_min,
        riesgo=riesgo,
        estado=estado,
        seguridad=seguridad,
        factores=sorted(factores, key=lambda f: f.puntos, reverse=True),
        recomendacion=_recomendacion(
            seguridad, riesgo, modo, disponibles, motivo_no_disponible, obs.limitado, obs.controlable
        ),
        limitado=obs.limitado,
        source=source,
    )


def panorama(
    observaciones: list[Observacion],
    modo: Modo,
    source: str,
    ahora: datetime,
    disponibles: frozenset[Accion] = frozenset(),
    motivo_no_disponible: str = NOTA_ACCIONES,
    avisos: list[str] | None = None,
) -> Panorama:
    """Evalúa todos los UEs y los ordena de mayor a menor riesgo (los que no tienen datos, al final)."""
    ues = [evaluar(o, modo, source, disponibles, motivo_no_disponible) for o in observaciones]
    ues.sort(key=lambda u: (u.riesgo is None, -(u.riesgo or 0), u.id))

    def cuantos(s: EstadoSeguridad) -> int:
        return sum(1 for u in ues if u.seguridad is s)

    return Panorama(
        ts=ahora,
        source=source,
        metodo="reglas",
        modo=modo,
        resumen=Resumen(
            total=len(ues),
            normales=cuantos(EstadoSeguridad.normal),
            observacion=cuantos(EstadoSeguridad.observacion),
            sospechosos=cuantos(EstadoSeguridad.sospechoso),
            bloqueados=cuantos(EstadoSeguridad.bloqueado),
            sin_datos=cuantos(EstadoSeguridad.sin_datos),
        ),
        ues=ues,
        acciones_disponibles=sorted(disponibles, key=lambda a: a.value) if modo is not Modo.avisar else [],
        avisos=avisos or [],
    )
