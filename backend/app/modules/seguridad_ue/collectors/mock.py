"""Fuente de datos de ejemplo del módulo Seguridad UE.

Seis UEs que cubren todos los casos de la pantalla, coherentes con el laboratorio
(PLMN 00101, direcciones del rango de UEs 10.45.0.0/16, DNN «internet» e «ims»):

  ue-4601  inunda la subida (≈ 10 veces lo habitual)      → sospechoso, se recomienda limitar
  ue-4603  tormenta de registros fallidos                 → sospechoso crítico, se recomienda bloquear
  ue-4604  bastantes registros en un minuto               → en observación
  ue-4602  tráfico normal                                 → normal
  ue-4599  ya bloqueado                                   → bloqueado, se recomienda liberar tras revisar
  ue-4606  sin ninguna medida                             → sin datos

Todas las funciones aceptan `ahora` para poder fijar la fecha en las pruebas.
"""

from datetime import datetime, timedelta, timezone

from ..schemas import Observacion, Punto
from .registros_ue import Intento

SOURCE = "mock"
PASO = timedelta(seconds=30)  # una muestra cada 30 s
PUNTOS = 30                   # 30 muestras = 15 minutos de historial


def _serie(ahora: datetime, valores: list[float]) -> list[Punto]:
    """Asigna marcas de tiempo a los valores, de antigua a reciente, terminando en `ahora`."""
    n = len(valores)
    return [Punto(ts=ahora - (n - 1 - i) * PASO, value=v) for i, v in enumerate(valores)]


def _estable(base: float, amplitud: float, n: int) -> list[float]:
    """Valores deterministas que oscilan alrededor de `base` (sin aleatoriedad, para las pruebas)."""
    return [round(base + amplitud * (((i * 7) % 5) / 4 - 0.5), 2) for i in range(n)]


def observaciones(ahora: datetime | None = None) -> list[Observacion]:
    ahora = ahora or datetime.now(timezone.utc)

    inundacion = _estable(2.0, 1.6, PUNTOS - 3) + [27.5, 28.4, 28.9]
    normal = _estable(1.2, 0.4, PUNTOS)
    en_observacion = _estable(0.8, 0.3, PUNTOS)
    tormenta = _estable(0.1, 0.1, PUNTOS)
    bloqueado = _estable(3.0, 1.0, PUNTOS - 6) + [0.0] * 6  # sin tráfico desde que se bloqueó

    return [
        Observacion(
            id="ue-4601",
            rnti="0x4601",
            imsi="001010123456780",
            ip="10.45.1.2",
            dnn="internet",
            ul_mbps=inundacion[-1],
            dl_mbps=3.1,
            serie_ul=_serie(ahora, inundacion),
            registros_ultimo_min=1,
            fallos_registro_ultimo_min=0,
        ),
        Observacion(
            id="ue-4602",
            rnti="0x4602",
            imsi="001010123456781",
            ip="10.45.1.3",
            dnn="ims",
            ul_mbps=normal[-1],
            dl_mbps=8.4,
            serie_ul=_serie(ahora, normal),
            registros_ultimo_min=0,
            fallos_registro_ultimo_min=0,
        ),
        Observacion(
            # Sus registros fallan, así que no tiene dirección IP ni sesión PDU.
            id="ue-4603",
            rnti="0x4603",
            imsi="001010123456782",
            ul_mbps=tormenta[-1],
            dl_mbps=0.0,
            serie_ul=_serie(ahora, tormenta),
            registros_ultimo_min=14,
            fallos_registro_ultimo_min=9,
        ),
        Observacion(
            id="ue-4604",
            rnti="0x4604",
            imsi="001010123456783",
            ip="10.45.1.5",
            dnn="internet",
            ul_mbps=en_observacion[-1],
            dl_mbps=1.9,
            serie_ul=_serie(ahora, en_observacion),
            registros_ultimo_min=6,
            fallos_registro_ultimo_min=1,
        ),
        Observacion(
            id="ue-4599",
            rnti="0x4599",
            imsi="001010123456784",
            ip="10.45.1.9",
            dnn="internet",
            ul_mbps=0.0,
            dl_mbps=0.0,
            serie_ul=_serie(ahora, bloqueado),
            registros_ultimo_min=0,
            fallos_registro_ultimo_min=0,
            bloqueado=True,
        ),
        Observacion(
            # El gNB lo ve, pero no hay ninguna medida de tráfico ni de registros.
            id="ue-4606",
            rnti="0x4606",
        ),
    ]


def intentos_ejemplo(ahora: datetime | None = None) -> list[tuple[str, Intento]]:
    """(IMSI, intento) de ejemplo para el historial de registros: registros correctos de ue-4601 y
    ue-4602 y los fallos de la tormenta de ue-4603. Marcas en UTC sin zona, como ue.log."""
    ahora = (ahora or datetime.now(timezone.utc)).astimezone(timezone.utc).replace(tzinfo=None)

    def intento(hace_s: float, ok: bool, rnti: str, ip: str | None = None, causa: str = "") -> Intento:
        fases = [("Búsqueda y acceso aleatorio", 1.18), ("Conexión RRC", 0.05)]
        fases.append(("Registro y sesión PDU", 0.62) if ok else ("Hasta el fallo", 0.31))
        inicio = ahora - timedelta(seconds=hace_s)
        fin = inicio + timedelta(seconds=sum(s for _n, s in fases))
        return Intento(inicio=inicio, ok=ok, causa=causa, rnti=rnti, ip=ip, fin=fin, fases=fases)

    rechazo = "El core rechazó el registro (Registration Reject)"
    return [
        ("001010123456780", intento(900, True, "0x4601", "10.45.1.2")),
        ("001010123456781", intento(840, True, "0x4602", "10.45.1.3")),
        *[("001010123456782", intento(55 - 6 * i, False, "0x4603", causa=rechazo)) for i in range(9)],
    ]


def secuencias_ejemplo(ahora: datetime | None = None) -> list[dict]:
    """Secuencias de arranque de ejemplo (T24), de la más antigua a la más reciente: tres que salieron
    bien y una que falló porque el UE no obtuvo IP. Los tiempos son los típicos del laboratorio con ZMQ."""
    from ..secuencia import PLAN_UE, Secuencia

    ahora = (ahora or datetime.now(timezone.utc)).astimezone(timezone.utc)

    def una(hace_s: float, pasos: list[tuple[str, float, str]], fallo: str | None = None) -> dict:
        reloj = {"t": ahora - timedelta(seconds=hace_s)}
        sec = Secuencia("iniciar_ue", PLAN_UE, reloj=lambda: reloj["t"])
        for id_, segundos, estado in pasos:
            sec.empezar(id_)
            reloj["t"] += timedelta(seconds=segundos)
            sec.terminar(id_, estado, "responde 10.53.1.2" if id_ == "ping" else None)
        if fallo:
            sec.empezar("ip")
            reloj["t"] += timedelta(seconds=90)
        sec.cerrar(fallo is None, f"error: {fallo}" if fallo else "UE registrado con IP 10.45.1.2 y ruta por defecto creada")
        return sec.como_dict()

    def bien(parar: float, started: float, n2: float, ip: float) -> list[tuple[str, float, str]]:
        return [
            ("parar", parar, "ok"), ("gnb", 0.21, "ok"), ("gnb_started", started, "ok"), ("n2", n2, "ok"),
            ("red", 0.08, "ok"), ("ue", 0.19, "ok"), ("ip", ip, "ok"), ("tunel", 0.04, "ok"), ("ping", 0.03, "ok"),
        ]

    return [
        una(5400, bien(1.62, 4.85, 1.12, 6.41)),
        una(3600, bien(1.55, 5.02, 0.98, 7.20)),
        una(1800, bien(1.70, 4.71, 1.05, 0.0)[:6], fallo="el UE no obtuvo IP en 90 s"),
        una(300, bien(1.58, 4.93, 1.07, 6.12)),
    ]
