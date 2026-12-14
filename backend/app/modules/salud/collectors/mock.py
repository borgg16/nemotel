"""Fuente de datos de ejemplo (mock) para desarrollar el frontend sin el laboratorio.

Reproduce los números de la captura del diseño, con tres ajustes para que sean
coherentes entre sí:
  - La RAM del gNB es 87 % (aviso, con límites 80 % y 90 %), no 91 %.
  - Los totales de tráfico y el BLER medio se calculan a partir de la tabla de UEs.
  - Las etiquetas usan los datos del laboratorio (OCUDU, Open5GS v2.7.6).

Todas las funciones aceptan `ahora` para poder fijar la fecha en las pruebas.
"""

from datetime import datetime, timedelta, timezone

from ..schemas import (
    Comprobacion,
    Estado,
    Indicador,
    Overview,
    Proceso,
    Punto,
    ResumenGlobal,
    Serie,
    TablaComprobaciones,
    TablaUEs,
    Tarjeta,
    Umbrales,
    UEConectado,
)

from .direcciones import ejemplo

FUENTE = "mock"


def _ahora(ahora: datetime | None) -> datetime:
    return ahora or datetime.now(timezone.utc)


def _ind(ahora, id, label, value, unit=None, state=Estado.ok, warn=None, crit=None, note=None):
    umbrales = Umbrales(warn=warn, crit=crit) if (warn is not None or crit is not None) else None
    return Indicador(
        id=id, label=label, value=value, unit=unit, state=state,
        thresholds=umbrales, ts=ahora, source=FUENTE, note=note,
    )


def _serie(ahora, titulo, resumen, valores):
    n = len(valores)
    puntos = [
        Punto(ts=ahora - timedelta(minutes=n - 1 - i), value=float(v))
        for i, v in enumerate(valores)
    ]
    return Serie(title=titulo, summary=resumen, points=puntos)


def ues(ahora: datetime | None = None) -> TablaUEs:
    lista = [
        UEConectado(
            ue_id=1, rnti="0x4601", imsi="001010000000001", snr_db=26.4, bler_pct=0.0,
            mcs=26, dl_mbps=28.9, ul_mbps=4.2, state=Estado.ok,
        ),
        UEConectado(
            ue_id=2, rnti="0x4602", imsi="001010000000002", snr_db=18.2, bler_pct=0.1,
            mcs=18, dl_mbps=14.1, ul_mbps=2.1, state=Estado.ok,
        ),
        UEConectado(
            ue_id=3, rnti="0x4603", imsi="001010000000003", snr_db=12.0, bler_pct=1.8,
            mcs=11, dl_mbps=4.2, ul_mbps=0.8, state=Estado.warning, reason="SNR bajo",
        ),
    ]
    return TablaUEs(
        band="n3",
        mimo="SISO",
        ues=lista,
        total_dl_mbps=round(sum(u.dl_mbps for u in lista), 1),
        total_ul_mbps=round(sum(u.ul_mbps for u in lista), 1),
    )


def comprobaciones(ahora: datetime | None = None) -> TablaComprobaciones:
    t = _ahora(ahora)

    def fila(id, label, value, state, unit=None, detail=None, warn=None, crit=None):
        umbrales = Umbrales(warn=warn, crit=crit) if (warn is not None or crit is not None) else None
        return Comprobacion(
            id=id, label=label, value=value, unit=unit, state=state,
            thresholds=umbrales, ts=t, source=FUENTE, detail=detail,
        )

    filas = [
        fila("ram_gnb", "Uso de memoria gNB", 87, Estado.warning, "%", warn=80, crit=90),
        fila("temp_soc", "Temperatura SoC", 58, Estado.ok, "°C", warn=75, crit=85),
        fila("proceso_gnb", "Proceso gnb", "Activo (14h 22m)", Estado.ok, detail="Supervisado systemd"),
        fila("sync_gps", "Sincronización GPS/1PPS", "Señal fijada (Lock)", Estado.ok, detail="< 50 ns offset"),
        fila("n3_upf", "Interfaz N3 (UPF)", "0,8 ms / J: 0,1 ms", Estado.ok, detail="< 5 ms RTT"),
        fila("rru", "Métrica externa RRU", None, Estado.nodata, detail="Timeout 15 s"),
    ]
    return TablaComprobaciones(
        probes=len(filas),
        rows=filas,
        note=(
            "La sonda RRU ha agotado el tiempo de espera. Se cuenta como incidencia de "
            "conectividad, pero no degrada la banda base SDR local."
        ),
    )


def proceso(nombre: str, ahora: datetime | None = None) -> Proceso:
    t = _ahora(ahora)
    if nombre != "gnb":
        raise KeyError(nombre)
    return Proceso(
        name="gnb",
        pid=1849,
        threads=24,
        policy="SCHED_FIFO (prioridad 98)",
        indicators=[
            _ind(t, "mem_residente", "Memoria residente", 6.96, "GB", Estado.warning, note="87 % del heap asignado"),
            _ind(t, "io_lectura", "E/S lectura (SDR)", 118.4, "MB/s", note="Sin pérdida IQ"),
            _ind(t, "io_escritura", "E/S escritura (PCAP)", 2.10, "MB/s", note="Flujo circular /tmp"),
            _ind(t, "uptime", "Uptime continuo", "14h 22m 18s", note="0 reinicios fortuitos"),
            _ind(t, "reinicios", "Reinicios fortuitos", 0),
        ],
    )


_ETIQUETA_VENTANA = {"live": "15 min", "15m": "15 min", "1h": "1 h", "24h": "24 h"}


def overview(ahora: datetime | None = None, ventana: str = "15m") -> Overview:
    etiqueta_v = _ETIQUETA_VENTANA.get(ventana, "15 min")
    t = _ahora(ahora)
    tabla = ues(t)
    bler_medio = round(sum(u.bler_pct for u in tabla.ues) / len(tabla.ues), 2)

    gnb = Tarjeta(
        id="gnb",
        title="gNB (gnb0)",
        subtitle="OCUDU CU-DU",
        state=Estado.warning,
        indicators=[
            _ind(t, "ram", "RAM residente", 87, "%", Estado.warning, warn=80, crit=90),
            _ind(t, "ram_gb", "RAM residente (GB)", 6.96, "GB"),
            _ind(t, "cpu", "CPU carga", 64, "%"),
            _ind(t, "disco_var", "Disco /var", 42, "%"),
        ],
        trend=_serie(
            t, f"Tendencia RAM ({etiqueta_v})", "+14 pp",
            [73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86, 87],
        ),
    )
    core = Tarjeta(
        id="core",
        title="Core Open5GS",
        subtitle="v2.7.6 · SA",
        state=Estado.ok,
        indicators=[
            _ind(t, "cpu", "CPU Core", 22, "%"),
            _ind(t, "ram", "RAM Core", 38, "%"),
            _ind(t, "ues_registrados", "UEs registrados", 8, "UEs"),
            _ind(t, "sesiones_pdu", "Sesiones PDU", 6),
        ],
        trend=_serie(t, f"Uso SMF/UPF ({etiqueta_v})", "Estable", [21, 22, 21, 22, 23, 22, 21, 22, 22, 21, 22, 22]),
    )
    ues_card = Tarjeta(
        id="ues",
        title="Dispositivos UE",
        subtitle="Simulador srsUE",
        state=Estado.ok,
        indicators=[
            _ind(t, "ues_en_celda", "UEs en celda", len(tabla.ues), "UEs"),
            _ind(t, "bitrate_bajada", "Bitrate total (bajada)", tabla.total_dl_mbps, "Mb/s"),
            _ind(t, "bler_medio", "BLER medio", bler_medio, "%"),
        ],
        trend=_serie(t, f"Rendimiento PDSCH ({etiqueta_v})", "Óptimo", [40, 43, 41, 46, 45, 48, 47, 49, 47, 48, 47]),
    )
    host = Tarjeta(
        id="host",
        title="Servidor host",
        subtitle="8 núcleos · 32 GB",
        state=Estado.ok,
        indicators=[
            _ind(t, "cpu", "CPU", 38, "%"),
            _ind(t, "ram", "RAM", 48, "%"),
            _ind(t, "temp_soc", "Temp. SoC", 44, "°C", warn=75, crit=85),
            _ind(t, "enlace", "Enlace SFP+", "10 GbE OK"),
        ],
        trend=_serie(t, f"Térmica del chasis ({etiqueta_v})", "Nominal", [44, 44, 43, 44, 44, 45, 44, 44, 44, 43]),
    )

    # 14 subsistemas evaluados: 11 correctos, 2 avisos (RAM del gNB y SNR del UE 4603)
    # y 1 sin datos (sonda RRU).
    resumen = ResumenGlobal(
        state=Estado.warning,
        headline="RAM del gNB al 87 %",
        detail="Umbral de aviso rebasado en gnb0 (aviso 80 %, crítico 90 %)",
        evaluated=14,
        total=14,
        counts={Estado.ok: 11, Estado.warning: 2, Estado.nodata: 1},
    )
    direcciones = ejemplo()  # T21
    for tarjeta in (gnb, core, ues_card, host):
        tarjeta.addresses = direcciones[tarjeta.id]
    return Overview(ts=t, global_status=resumen, cards=[gnb, core, ues_card, host])
