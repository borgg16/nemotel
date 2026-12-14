"""Fuente de datos de ejemplo del módulo Seguridad UE.

Seis UEs que cubren todos los casos de la pantalla, coherentes con el laboratorio
(PLMN 00101, direcciones del rango de UEs 10.45.0.0/16, DNN «internet» e «ims»):

  ue-4601  inunda la subida (≈ 10 veces lo habitual)      → sospechoso, se recomienda limitar
  ue-4603  tormenta de registros fallidos                 → sospechoso crítico, se recomienda bloquear
  ue-4604  bastantes registros en un minuto               → en observación
  ue-4602  tráfico normal                                 → normal
  ue-4599  ya bloqueado                                   → bloqueado, se recomienda liberar tras revisar
  ue-4606  sin ninguna medida                             → sin datos

Cada medida lleva evidencias de ejemplo con la forma de las reales: la muestra del WebSocket del gNB y las
líneas de ue.log (fichero y número de línea). Las rutas son de ejemplo: el visor enseña el texto guardado.

Todas las funciones aceptan `ahora` para poder fijar la fecha en las pruebas.
"""

import json
from datetime import datetime, timedelta, timezone

from ....core.evidencia import Evidencia
from ..schemas import Observacion, Punto
from .registros_ue import Intento

RUTA_UE_LOG = "/home/lab/arm/Logs/ue.log"  # ejemplo: con datos reales es el log de srsue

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


def _muestra(ahora: datetime, rnti: int, ul_mbps: float, dl_mbps: float) -> list[Evidencia]:
    """La entrada del UE en un mensaje del WebSocket de métricas del gNB (con la forma real)."""
    ue = {"rnti": rnti, "ul_brate": round(ul_mbps * 1e6), "dl_brate": round(dl_mbps * 1e6), "cqi": 15, "pusch_snr_db": 24.1}
    return [Evidencia.de_metrica(json.dumps(ue, sort_keys=True), ts=ahora, nota=(
        f"Última muestra del WebSocket de métricas del gNB para 0x{rnti:04x}: ul_brate y dl_brate en bit/s (ejemplo)"))]


def _lineas(ahora: datetime, primera: int, n: int, cada_s: float, texto: str, nota: str) -> list[Evidencia]:
    """`n` líneas de ue.log del último minuto, con su número de línea (ejemplo)."""
    resultado = []
    for i in range(n):
        ts = ahora - timedelta(seconds=(n - i) * cada_s)
        crudo = f"{ts.astimezone(timezone.utc).replace(tzinfo=None).isoformat(timespec='microseconds')} [NAS5G  ] [I] {texto}"
        resultado.append(Evidencia.de_log(RUTA_UE_LOG, primera + 7 * i, crudo, ts=ts, fuente="ue.ue1", nota=nota))
    return resultado[-10:]


def observaciones(ahora: datetime | None = None) -> list[Observacion]:
    ahora = ahora or datetime.now(timezone.utc)
    rechazo = "El core rechazó el registro (Registration Reject)"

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
            evidencias_ul=_muestra(ahora, 0x4601, inundacion[-1], 3.1),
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
            evidencias_ul=_muestra(ahora, 0x4602, normal[-1], 8.4),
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
            evidencias_registros=_lineas(ahora, 48211, 14, 4.0, "Sending Registration Request", "intento de registro"),
            evidencias_fallos=_lineas(ahora, 48214, 9, 6.0, "Received Registration Reject", rechazo),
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
            evidencias_registros=_lineas(ahora, 51022, 6, 9.0, "Sending Registration Request", "intento de registro"),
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
        linea = 30000 + int(hace_s) * 3
        marca = inicio.isoformat(timespec="microseconds")
        final = f"PDU Session Establishment successful. IP: {ip}" if ok else "Received Registration Reject"
        evidencias = [
            Evidencia.de_log(RUTA_UE_LOG, linea, f"{marca} [NAS5G  ] [I] Sending Registration Request",
                             ts=inicio.replace(tzinfo=timezone.utc), fuente="ue.ue1", nota="empieza el registro (Registration Request)"),
            Evidencia.de_log(RUTA_UE_LOG, linea + 9, f"{fin.isoformat(timespec='microseconds')} [NAS5G  ] [I] {final}",
                             ts=fin.replace(tzinfo=timezone.utc), fuente="ue.ue1", nota="sesión PDU establecida" if ok else causa),
        ]
        return Intento(inicio=inicio, ok=ok, causa=causa, rnti=rnti, ip=ip, fin=fin, fases=fases, evidencias=evidencias)

    rechazo = "El core rechazó el registro (Registration Reject)"
    return [
        ("001010123456780", intento(900, True, "0x4601", "10.45.1.2")),
        ("001010123456781", intento(840, True, "0x4602", "10.45.1.3")),
        *[("001010123456782", intento(55 - 6 * i, False, "0x4603", causa=rechazo)) for i in range(9)],
    ]
