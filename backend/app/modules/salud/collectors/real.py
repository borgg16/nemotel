"""Fuente de datos REAL del módulo Salud. Devuelve los mismos modelos que `mock`, a partir de:

  - Prometheus (CPU, RAM, disco, procesos del laboratorio),
  - el WebSocket del gNB (UEs: SNR, BLER, MCS, caudal),
  - el SMF del core, por `docker exec` (UEs activos y sesiones PDU),
  - lectura directa de /proc para el PID y la política de planificación del gNB.

Principios:
  - Un dato que debería llegar y no llega es «sin datos», nunca «correcto».
  - Si falta la fuente entera (Prometheus caído), no se afirma que el gNB esté parado: se dice «sin datos».
  - Lo que no existe en este laboratorio es «No aplica» y no cuenta en el estado global.
  - El estado lo calcula `evaluador` con los umbrales de umbrales.yaml; aquí solo se ensamblan los modelos.

Todo se calcula a partir de UNA lectura de las fuentes, para que los bloques de la pantalla coincidan entre sí.
"""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone

from ....core.config import get_settings
from ....core.estado import Estado
from ..evaluador import evaluar, peor, recuento
from ..schemas import (
    Comprobacion,
    Indicador,
    Overview,
    Proceso,
    Punto,
    ResumenGlobal,
    Serie,
    TablaComprobaciones,
    TablaUEs,
    Tarjeta,
    UEConectado,
)
from ..umbrales import ConfigUmbrales, umbrales_por_defecto
from .core_metricas import MetricasCore
from .direcciones import Direcciones
from .gnb_ws import ColectorGnb, Medicion
from .proceso import info_proceso
from .prometheus import ErrorPrometheus, Prometheus

log = logging.getLogger(__name__)

FUENTE_PROM = "prometheus"
FUENTE_GNB = "gnb-websocket"
FUENTE_CORE = "docker-exec"
FUENTE_PROC = "proc"

# Ventanas de tiempo de la interfaz: (minutos, texto). «En vivo» enseña los últimos 15 minutos.
VENTANAS = {"live": (15, "15 min"), "15m": (15, "15 min"), "1h": (60, "1 h"), "24h": (1440, "24 h")}

SNR_SIN_MEDIDA = -90.0  # el gNB envía -99.9 cuando no hay medida: todo lo menor se descarta
FUNCIONES_CORE = 11  # funciones de red que lanza el proceso padre 5gc en este laboratorio
GRUPOS_CORE = "5gc|mongod|open5gs-.*"

# --- Consultas PromQL (probadas contra el laboratorio real) ---
# Las de proceso y las de equipo llevan etiquetas distintas: al combinarlas hace falta on().
Q_PROCESOS_UP = 'up{job="processes"}'
# ¿Tiene Prometheus muestras recientes? Si responde pero esto sale vacío, está descartando las
# muestras nuevas (lo típico tras un salto atrás del reloj del sistema): no es que todo esté parado.
Q_PROM_MUESTRAS = 'count(up)'
Q_NCORES = 'count(count(node_cpu_seconds_total{mode="idle"}) by (cpu))'
Q_RAM_TOTAL = "node_memory_MemTotal_bytes"
Q_HOST_CPU = '100 * (1 - avg(rate(node_cpu_seconds_total{mode="idle"}[30s])))'
Q_HOST_RAM = "100 * (1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)"
# Uso del disco como lo calcula `df`: usado / (usado + disponible), con usado = tamaño - libre.
# Así no cuenta como «usado» el ~5 % que el sistema reserva para root (con size, salía 51 % frente al 49 % de df).
Q_DISCO = (
    '100 * (1 - node_filesystem_avail_bytes{mountpoint="/"} / (node_filesystem_size_bytes{mountpoint="/"}'
    ' - node_filesystem_free_bytes{mountpoint="/"} + node_filesystem_avail_bytes{mountpoint="/"}))'
)
Q_TEMP = "max(node_hwmon_temp_celsius)"
Q_GNB_PROCS = 'sum(namedprocess_namegroup_num_procs{groupname="gnb"}) or vector(0)'
Q_GNB_RAM_BYTES = 'sum(namedprocess_namegroup_memory_bytes{groupname="gnb",memtype="resident"})'
Q_GNB_CPU_NUCLEOS = 'sum(rate(namedprocess_namegroup_cpu_seconds_total{groupname="gnb"}[30s]))'
Q_GNB_HILOS = 'sum(namedprocess_namegroup_num_threads{groupname="gnb"})'
# Con el grupo sin procesos, process-exporter da como hora de arranque el «tiempo cero» de Go
# (-62135596800, el año 1). Se filtra con `> 0`: si no, el uptime saldría de miles de años y cada parada
# contaría como dos cambios (a cero y de vuelta), inflando los reinicios.
Q_GNB_UPTIME = 'time() - min(namedprocess_namegroup_oldest_start_time_seconds{groupname="gnb"} > 0)'
Q_GNB_REINICIOS = 'changes((namedprocess_namegroup_oldest_start_time_seconds{groupname="gnb"} > 0)[24h:15s])'
Q_CORE_CPU_NUCLEOS = f'sum(rate(namedprocess_namegroup_cpu_seconds_total{{groupname=~"{GRUPOS_CORE}"}}[30s]))'
Q_CORE_RAM_BYTES = (
    f'sum(namedprocess_namegroup_memory_bytes{{groupname=~"{GRUPOS_CORE}",memtype="resident"}})'
)
Q_CORE_FUNCIONES = 'count(namedprocess_namegroup_num_procs{groupname=~"open5gs-.*"} > 0) or vector(0)'
S_GNB_RAM = (
    '100 * sum(namedprocess_namegroup_memory_bytes{groupname="gnb",memtype="resident"}) / on() node_memory_MemTotal_bytes'
)
S_CORE_SMF_UPF = (
    '100 * sum(rate(namedprocess_namegroup_cpu_seconds_total{groupname=~"open5gs-smfd|open5gs-upfd"}[30s]))'
)


@dataclass
class Fuentes:
    prom: Prometheus
    gnb: ColectorGnb
    core: MetricasCore
    umbrales: ConfigUmbrales
    proceso: Callable[[str], dict | None] = info_proceso
    nombre_gnb: str = "gnb0"
    proceso_gnb: str = "gnb"
    band: str | None = "n3"
    core_version: str = "v2.7.6"
    frescura_gnb_s: float = 5.0
    direcciones: Direcciones | None = None


@dataclass
class Resultado:
    overview: Overview
    ues: TablaUEs
    comprobaciones: TablaComprobaciones
    proceso: Proceso


@dataclass
class Medidas:
    """Una lectura de Prometheus. Todo vale None si no se pudo medir."""

    prom_ok: bool = False
    prom_fresco: bool = False  # responde y tiene muestras recientes
    procesos_ok: bool = False
    ncores: float | None = None
    ram_total: float | None = None
    host_cpu: float | None = None
    host_ram: float | None = None
    disco: float | None = None
    temp: float | None = None
    gnb_procs: float | None = None
    gnb_ram_bytes: float | None = None
    gnb_cpu_nucleos: float | None = None
    gnb_hilos: float | None = None
    gnb_uptime: float | None = None
    gnb_reinicios: float | None = None
    core_cpu_nucleos: float | None = None
    core_ram_bytes: float | None = None
    core_funciones: float | None = None
    serie_gnb_ram: list = field(default_factory=list)
    serie_core: list = field(default_factory=list)
    serie_host: list = field(default_factory=list)

    @staticmethod
    def _pct(parte: float | None, total: float | None) -> float | None:
        return None if parte is None or not total else parte / total * 100

    @property
    def gnb_cpu_pct(self) -> float | None:  # sobre el total del equipo
        return self._pct(self.gnb_cpu_nucleos, self.ncores)

    @property
    def gnb_ram_pct(self) -> float | None:
        return self._pct(self.gnb_ram_bytes, self.ram_total)

    @property
    def core_cpu_pct(self) -> float | None:
        return self._pct(self.core_cpu_nucleos, self.ncores)

    @property
    def core_ram_pct(self) -> float | None:
        return self._pct(self.core_ram_bytes, self.ram_total)


# --- utilidades de formato ---

def _es(valor: float, decimales: int = 1, signo: bool = False) -> str:
    texto = f"{valor:+.{decimales}f}" if signo else f"{valor:.{decimales}f}"
    return texto.replace(".", ",")


def _duracion(segundos: float) -> str:
    s = int(segundos)
    horas, resto = divmod(s, 3600)
    minutos, s = divmod(resto, 60)
    if horas:
        return f"{horas}h {minutos}m {s}s"
    if minutos:
        return f"{minutos} min {s} s"
    return f"{s} s"


def _redondear(valor):
    return round(valor, 2) if isinstance(valor, float) else valor


def _gb(bytes_: float | None) -> float | None:
    return None if bytes_ is None else bytes_ / 1024**3


# --- lectura de Prometheus ---

class _Lector:
    """Consulta a Prometheus y, si no responde, deja de insistir durante el resto de la lectura."""

    def __init__(self, prom: Prometheus):
        self._prom = prom
        self.caido = False

    def v(self, consulta: str) -> float | None:
        if self.caido:
            return None
        try:
            return self._prom.instant(consulta)
        except ErrorPrometheus:
            self.caido = True
            return None

    def serie(self, consulta: str, minutos: int) -> list:
        if self.caido:
            return []
        try:
            return self._prom.serie(consulta, minutos)
        except ErrorPrometheus:
            self.caido = True
            return []


def _leer_prometheus(f: Fuentes, minutos: int) -> Medidas:
    lector = _Lector(f.prom)
    m = Medidas()
    m.prom_fresco = lector.v(Q_PROM_MUESTRAS) is not None
    m.procesos_ok = lector.v(Q_PROCESOS_UP) == 1.0
    m.ncores = lector.v(Q_NCORES)
    m.ram_total = lector.v(Q_RAM_TOTAL)
    m.host_cpu = lector.v(Q_HOST_CPU)
    m.host_ram = lector.v(Q_HOST_RAM)
    m.disco = lector.v(Q_DISCO)
    m.temp = lector.v(Q_TEMP)
    if m.procesos_ok:
        # Si el exportador de procesos está caído no se sabe nada de ellos: «sin datos», no «parado»
        m.gnb_procs = lector.v(Q_GNB_PROCS)
        m.gnb_ram_bytes = lector.v(Q_GNB_RAM_BYTES)
        m.gnb_cpu_nucleos = lector.v(Q_GNB_CPU_NUCLEOS)
        m.gnb_hilos = lector.v(Q_GNB_HILOS)
        m.gnb_uptime = lector.v(Q_GNB_UPTIME)
        m.gnb_reinicios = lector.v(Q_GNB_REINICIOS)
        if m.gnb_procs == 0:
            # Proceso detenido: no tiene RAM ni CPU que medir. Un 0 «correcto» engañaría (sin datos ≠ correcto)
            m.gnb_ram_bytes = m.gnb_cpu_nucleos = m.gnb_hilos = m.gnb_uptime = None
        m.core_cpu_nucleos = lector.v(Q_CORE_CPU_NUCLEOS)
        m.core_ram_bytes = lector.v(Q_CORE_RAM_BYTES)
        m.core_funciones = lector.v(Q_CORE_FUNCIONES)
        m.serie_gnb_ram = lector.serie(S_GNB_RAM, minutos)
        m.serie_core = lector.serie(S_CORE_SMF_UPF, minutos)
    m.serie_host = lector.serie(Q_HOST_CPU, minutos)
    m.prom_ok = not lector.caido
    m.prom_fresco = m.prom_fresco and m.prom_ok
    return m


# --- construcción de indicadores ---

def _ind(f, ahora, id, label, valor, unit=None, clave=None, nota=None, fuente=FUENTE_PROM, estado=None) -> Indicador:
    limites = f.umbrales.limite(clave) if clave else None
    if estado is None:
        estado = evaluar(valor, limites) if (clave or valor is None) else Estado.ok
    return Indicador(
        id=id,
        label=label,
        value=_redondear(valor),
        unit=unit,
        state=estado,
        thresholds=limites.a_schema() if limites else None,
        ts=ahora,
        source=fuente,
        note=nota,
    )


def _fila(f, ahora, id, label, valor, estado, unit=None, clave=None, detalle=None, fuente=FUENTE_PROM) -> Comprobacion:
    limites = f.umbrales.limite(clave) if clave else None
    return Comprobacion(
        id=id,
        label=label,
        value=_redondear(valor),
        unit=unit,
        state=estado,
        thresholds=limites.a_schema() if limites else None,
        ts=ahora,
        source=fuente,
        detail=detalle,
    )


def _tendencia(titulo: str, serie: list, resumen, decimales: int = 2, unidad: str | None = None) -> Serie | None:
    if len(serie) < 2:
        return None
    valores = [v for _, v in serie]
    return Serie(
        title=titulo,
        summary=resumen(valores),
        unit=unidad,
        points=[Punto(ts=t, value=round(v, decimales)) for t, v in serie],
    )


def _resumen_variacion(valores: list[float]) -> str:
    return f"{_es(valores[-1] - valores[0], 1, signo=True)} pp"


def _resumen_estabilidad(valores: list[float]) -> str:
    return "Estable" if max(valores) - min(valores) < 5 else "Variable"


def _tasa(mbps: float) -> str:
    """Tasa legible: kb/s por debajo de 1 Mb/s (un ping son unos pocos kb/s)."""
    if mbps >= 1:
        return f"{_es(mbps, 1)} Mb/s"
    kbps = round(mbps * 1000)
    return "<1 kb/s" if kbps == 0 and mbps > 0 else f"{kbps} kb/s"


def _resumen_trafico(valores: list[float]) -> str:
    # El pico de la ventana, no «Con tráfico»: el valor de ahora ya lo da el indicador de la tarjeta
    return "Sin tráfico" if max(valores) == 0 else f"Pico {_tasa(max(valores))}"


def _serie_gnb(f: Fuentes, minutos: int) -> list:
    """Bajada total del gNB en la ventana, reducida a unos 30 puntos. Solo hay datos desde que arrancó el backend.

    Cada punto es el máximo de su intervalo de tiempo: si se tomara una muestra de cada N, una ráfaga
    corta (un ping de unos segundos en una ventana de 15 min) desaparecería y la línea saldría plana.
    """
    puntos = f.gnb.historial_dl(minutos * 60)
    if len(puntos) > 30:
        inicio, fin = puntos[0][0], puntos[-1][0]
        ancho = (fin - inicio) / 30 or 1.0
        cubos: dict[int, tuple[float, float]] = {}
        for t, v in puntos:
            i = min(int((t - inicio) / ancho), 29)
            ultimo_t, maximo = cubos.get(i, (t, v))
            cubos[i] = (max(ultimo_t, t), max(maximo, v))
        puntos = [cubos[i] for i in sorted(cubos)]
    return [(datetime.fromtimestamp(t, timezone.utc), v) for t, v in puntos]


# --- UEs ---

def _bler_dl(ue: dict) -> float | None:
    ok, nok = ue.get("dl_nof_ok") or 0, ue.get("dl_nof_nok") or 0
    return None if ok + nok == 0 else nok / (ok + nok) * 100


def _snr(ue: dict) -> float | None:
    """SNR de subida del UE. Se prefiere el del canal de datos (PUSCH), que se mide cuando hay tráfico;
    el del canal de control (PUCCH) solo se usa si falta el primero. Con radio ZeroMQ el PUCCH llega
    siempre como -99.9 (sin medida), así que leer solo ese dejaba el SNR vacío incluso con tráfico."""
    for campo in ("pusch_snr_db", "pucch_snr_db"):
        valor = ue.get(campo)
        if valor is not None and valor > SNR_SIN_MEDIDA:
            return float(valor)
    return None


_PROBLEMA = (Estado.warning, Estado.critical)


def _estado_de(valor: float | None, limites) -> Estado:
    """Estado de una medida del UE. Sin medida no es un problema del UE: no se cuenta contra él."""
    return Estado.ok if valor is None else evaluar(valor, limites)


def _fila_ue(f: Fuentes, ue: dict) -> UEConectado:
    snr, bler = _snr(ue), _bler_dl(ue)
    estado_snr = _estado_de(snr, f.umbrales.limite("ue.snr_db"))
    estado_bler = _estado_de(bler, f.umbrales.limite("ue.bler_pct"))
    if snr is None and bler is None:
        motivos = ["Sin tráfico"]  # UE conectado pero en reposo: no es un fallo
    else:
        motivos = [texto for texto, estado in (("SNR bajo", estado_snr), ("BLER alto", estado_bler)) if estado in _PROBLEMA]
    return UEConectado(
        ue_id=int(ue.get("ue", 0)) + 1,
        rnti=f"0x{int(ue['rnti']):x}",
        imsi=None,  # el gNB no informa del IMSI y ninguna otra fuente lo da todavía
        snr_db=None if snr is None else round(snr, 1),
        bler_pct=None if bler is None else round(bler, 2),
        mcs=int(ue.get("dl_mcs", 0) or 0),
        dl_mbps=round(float(ue.get("dl_brate", 0) or 0) / 1e6, 4),
        ul_mbps=round(float(ue.get("ul_brate", 0) or 0) / 1e6, 4),
        state=peor([estado_snr, estado_bler]),
        reason=", ".join(motivos) if motivos else None,
    )


def _filas_ue(f: Fuentes, medicion: Medicion | None) -> list[UEConectado]:
    if medicion is None:
        return []
    return [_fila_ue(f, ue) for ue in medicion.ues]


# --- piezas de la pantalla ---

def _estado_proceso_gnb(m: Medidas) -> Estado:
    if not m.procesos_ok or m.gnb_procs is None:
        return Estado.nodata
    return Estado.ok if m.gnb_procs >= 1 else Estado.critical


def _estado_funciones_core(m: Medidas) -> Estado:
    if not m.procesos_ok or m.core_funciones is None:
        return Estado.nodata
    return Estado.ok if m.core_funciones >= FUNCIONES_CORE else Estado.critical


def _tarjeta_gnb(f, ahora, m, etiqueta) -> Tarjeta:
    nucleos = None if m.gnb_cpu_nucleos is None else f"≈{_es(m.gnb_cpu_nucleos, 1)} núcleos"
    inds = [
        _ind(f, ahora, "ram", "RAM residente", m.gnb_ram_pct, "%", clave="gnb.ram_pct"),
        _ind(f, ahora, "ram_gb", "RAM residente (GB)", _gb(m.gnb_ram_bytes), "GB"),
        _ind(f, ahora, "cpu", "CPU carga", m.gnb_cpu_pct, "%", clave="gnb.cpu_pct", nota=nucleos),
        _ind(f, ahora, "disco", "Disco /", m.disco, "%", clave="host.disco_pct"),
    ]
    return Tarjeta(
        id="gnb",
        title=f"gNB ({f.nombre_gnb})",
        subtitle="OCUDU CU-DU",
        state=peor([i.state for i in inds] + [_estado_proceso_gnb(m)]),
        indicators=inds,
        trend=_tendencia(f"Tendencia RAM ({etiqueta})", m.serie_gnb_ram, _resumen_variacion),
    )


def _tarjeta_core(f, ahora, m, core, etiqueta) -> Tarjeta:
    ues_activos = None if core is None else core.get("ues_activos")
    sesiones = None if core is None else core.get("sesiones_pdu")
    inds = [
        _ind(f, ahora, "cpu", "CPU Core", m.core_cpu_pct, "%", clave="core.cpu_pct"),
        _ind(f, ahora, "ram", "RAM Core", m.core_ram_pct, "%", clave="core.ram_pct"),
        _ind(f, ahora, "ues_registrados", "UEs registrados", ues_activos, "UEs", fuente=FUENTE_CORE,
             nota="según el SMF"),
        _ind(f, ahora, "sesiones_pdu", "Sesiones PDU", sesiones, fuente=FUENTE_CORE),
    ]
    return Tarjeta(
        id="core",
        title="Core Open5GS",
        subtitle=f"{f.core_version} · SA",
        state=peor([i.state for i in inds] + [_estado_funciones_core(m)]),
        indicators=inds,
        trend=_tendencia(f"Uso SMF/UPF ({etiqueta})", m.serie_core, _resumen_estabilidad),
    )


def _tarjeta_ues(f, ahora, fresco, medicion, filas, etiqueta, minutos) -> Tarjeta:
    if fresco:
        total_dl = sum(u.dl_mbps for u in filas)
        ok = sum((u.get("dl_nof_ok") or 0) for u in medicion.ues)
        nok = sum((u.get("dl_nof_nok") or 0) for u in medicion.ues)
        bler_medio = None if ok + nok == 0 else nok / (ok + nok) * 100
        inds = [
            _ind(f, ahora, "ues_en_celda", "UEs en celda", float(len(filas)), "UEs", fuente=FUENTE_GNB),
            _ind(f, ahora, "bitrate_bajada", "Bitrate total (bajada)", round(total_dl, 4), "Mb/s",
                 fuente=FUENTE_GNB),
            _ind(f, ahora, "bler_medio", "BLER medio", bler_medio, "%", fuente=FUENTE_GNB,
                 estado=None if bler_medio is not None else Estado.na,
                 nota=None if bler_medio is not None else "Sin tráfico"),
        ]
    else:
        inds = [
            _ind(f, ahora, "ues_en_celda", "UEs en celda", None, "UEs", fuente=FUENTE_GNB),
            _ind(f, ahora, "bitrate_bajada", "Bitrate total (bajada)", None, "Mb/s", fuente=FUENTE_GNB),
            _ind(f, ahora, "bler_medio", "BLER medio", None, "%", fuente=FUENTE_GNB),
        ]
    return Tarjeta(
        id="ues",
        title="Dispositivos UE",
        subtitle="srsUE",
        state=peor([i.state for i in inds]),
        indicators=inds,
        trend=_tendencia(f"Bajada total ({etiqueta}, desde el arranque)", _serie_gnb(f, minutos), _resumen_trafico,
                         decimales=4, unidad="Mb/s"),
    )


def _tarjeta_host(f, ahora, m, etiqueta) -> Tarjeta:
    ram_gb = _gb(m.ram_total)
    inds = [
        _ind(f, ahora, "cpu", "CPU", m.host_cpu, "%", clave="host.cpu_pct"),
        _ind(f, ahora, "ram", "RAM", m.host_ram, "%", clave="host.ram_pct"),
    ]
    if m.temp is not None:
        inds.append(_ind(f, ahora, "temp_soc", "Temp. SoC", m.temp, "°C", clave="host.temp_c"))
    else:
        inds.append(_ind(f, ahora, "temp_soc", "Temp. SoC", None, estado=Estado.na if m.prom_fresco else Estado.nodata,
                         nota="Sin sensor en este equipo" if m.prom_fresco else None))
    inds.append(_ind(f, ahora, "enlace", "Enlace SFP+", None, estado=Estado.na, nota="No hay interfaz SFP+"))
    subtitulo = None
    if m.ncores is not None and ram_gb is not None:
        subtitulo = f"{int(m.ncores)} núcleos · {ram_gb:.0f} GB"
    return Tarjeta(
        id="host",
        title="Servidor host",
        subtitle=subtitulo,
        state=peor([i.state for i in inds]),
        indicators=inds,
        trend=_tendencia(f"CPU del equipo ({etiqueta})", m.serie_host, _resumen_estabilidad),
    )


_NA_ETIQUETAS = {
    "gps_1pps": "Sincronización GPS/1PPS",
    "rru": "Métrica externa RRU",
    "n3_upf": "Interfaz N3 (UPF)",
}


def _fila_prometheus(f, ahora, m) -> Comprobacion:
    """Primera fila a propósito: si Prometheus falla, el titular global debe señalar la causa."""
    if m.prom_fresco:
        return _fila(f, ahora, "metricas_prometheus", "Métricas del sistema (Prometheus)", "Recibiendo", Estado.ok)
    if not m.prom_ok:
        detalle = "Prometheus no responde: comprueba la pila de monitorización (scripts/arrancar.sh)"
    else:
        detalle = ("Prometheus responde pero no tiene muestras recientes; suele deberse a un salto atrás "
                   "del reloj del sistema (ver el informe, sección 11)")
    return _fila(f, ahora, "metricas_prometheus", "Métricas del sistema (Prometheus)", None, Estado.nodata,
                 detalle=detalle)


def _fila_proceso_gnb(f, ahora, m) -> Comprobacion:
    estado = _estado_proceso_gnb(m)
    if estado is Estado.ok:
        valor = f"Activo ({_duracion(m.gnb_uptime)})" if m.gnb_uptime is not None else "Activo"
        detalle = None
    elif estado is Estado.critical:
        valor, detalle = "Detenido", f"No hay ningún proceso «{f.proceso_gnb}»"
    else:
        valor, detalle = None, "Sin datos de los procesos"
    return _fila(f, ahora, "proceso_gnb", f"Proceso {f.proceso_gnb}", valor, estado, detalle=detalle)


def _fila_metricas_gnb(f, ahora, edad, fresco) -> Comprobacion:
    etiqueta = "Métricas del gNB (WebSocket)"
    if fresco:
        return _fila(f, ahora, "metricas_gnb", etiqueta, f"Recibiendo (hace {_es(edad, 1)} s)", Estado.ok,
                     fuente=FUENTE_GNB)
    detalle = "El gNB no ha enviado métricas" if edad is None else f"Último mensaje hace {_es(edad, 0)} s"
    return _fila(f, ahora, "metricas_gnb", etiqueta, None, Estado.nodata, detalle=detalle, fuente=FUENTE_GNB)


def _fila_sonda_externa(f, ahora, clave: str, etiqueta: str) -> Comprobacion:
    """Sondas del diseño que pueden no existir en este laboratorio (GPS, RRU, N3)."""
    sonda = f.umbrales.sonda(clave)
    if sonda.aplica:
        return _fila(f, ahora, clave, etiqueta, None, Estado.nodata,
                     detalle="Sonda activada en umbrales.yaml, pero sin implementar", fuente="config")
    return _fila(f, ahora, clave, etiqueta, "No aplica", Estado.na, detalle=sonda.motivo, fuente="config")


def _comprobaciones(f, ahora, m, medicion, edad, fresco, core) -> TablaComprobaciones:
    filas = [
        _fila_prometheus(f, ahora, m),
        _fila(f, ahora, "ram_gnb", "Uso de memoria gNB", _redondear(m.gnb_ram_pct),
              evaluar(m.gnb_ram_pct, f.umbrales.limite("gnb.ram_pct")), "%", clave="gnb.ram_pct"),
        _fila(f, ahora, "cpu_gnb", "CPU del gNB", _redondear(m.gnb_cpu_pct),
              evaluar(m.gnb_cpu_pct, f.umbrales.limite("gnb.cpu_pct")), "%", clave="gnb.cpu_pct",
              detalle=None if m.gnb_cpu_nucleos is None else f"≈{_es(m.gnb_cpu_nucleos, 1)} núcleos"),
    ]

    filas.append(_fila_proceso_gnb(f, ahora, m))
    filas.append(_fila_metricas_gnb(f, ahora, edad, fresco))

    estado_fn = _estado_funciones_core(m)
    filas.append(_fila(
        f, ahora, "funciones_core", "Funciones de red del core",
        None if m.core_funciones is None else f"{int(m.core_funciones)}/{FUNCIONES_CORE}",
        estado_fn, detalle="AMF, SMF, UPF…" if estado_fn is not Estado.nodata else "Sin datos de los procesos"))

    filas.append(_fila(f, ahora, "metricas_core", "Métricas del core (SMF)",
                       "Respondiendo" if core is not None else None,
                       Estado.ok if core is not None else Estado.nodata,
                       detalle=None if core is not None else "El contenedor del core no responde",
                       fuente=FUENTE_CORE))

    filas.append(_fila(f, ahora, "disco", "Espacio en disco (/)", _redondear(m.disco),
                       evaluar(m.disco, f.umbrales.limite("host.disco_pct")), "%", clave="host.disco_pct"))

    filas.extend(_fila_sonda_externa(f, ahora, clave, etiqueta) for clave, etiqueta in _NA_ETIQUETAS.items())

    aplicables = [r for r in filas if r.state is not Estado.na]
    return TablaComprobaciones(
        probes=len(aplicables),
        rows=filas,
        note="Las sondas «No aplica» no existen en este laboratorio y no cuentan en el estado global.",
    )


def _detalle_umbral(t, estado: Estado) -> str | None:
    """«Umbral de aviso rebasado (aviso 80, crítico 90)»; None si no hay umbrales o el estado no es un problema."""
    if not t or estado not in _PROBLEMA or t.warn is None or t.crit is None:
        return None
    palabra = "aviso" if estado is Estado.warning else "crítico"
    return f"Umbral de {palabra} rebasado (aviso {_es(t.warn, 0)}, crítico {_es(t.crit, 0)})"


def _texto_fila(r: Comprobacion) -> tuple[str, str | None]:
    """(titular, detalle) de una comprobación que no está en orden."""
    if r.state is Estado.nodata:
        return f"{r.label}: sin datos", r.detail
    if isinstance(r.value, float) or isinstance(r.value, int):
        cifra = f"{_es(float(r.value))} {r.unit}" if r.unit else _es(float(r.value))
        titular = f"{r.label} al {cifra}" if r.unit == "%" else f"{r.label}: {cifra}"
    else:
        titular = f"{r.label}: {r.value}"
    return titular, _detalle_umbral(r.thresholds, r.state) or r.detail


def _texto_tarjeta(tarjeta: Tarjeta, estado: Estado) -> tuple[str, str | None]:
    """(titular, detalle) de una tarjeta que no está en orden: nombra el indicador culpable."""
    ind = next((i for i in tarjeta.indicators if i.state is estado), None)
    if ind is None:
        return f"{tarjeta.title} fuera de rango", None
    if isinstance(ind.value, (int, float)):
        cifra = _es(float(ind.value)) + (f" {ind.unit}" if ind.unit else "")
        titular = f"{tarjeta.title}: {ind.label} a {cifra}"
    else:
        titular = f"{tarjeta.title}: {ind.label} sin datos" if estado is Estado.nodata else f"{tarjeta.title} fuera de rango"
    return titular, _detalle_umbral(ind.thresholds, estado)


def _titular_y_detalle(estado: Estado, tarjetas, filas, ues) -> tuple[str, str | None]:
    """Qué decir del peor estado: se prefiere una comprobación, luego un UE y por último una tarjeta."""
    if estado in (Estado.ok, Estado.na):
        return "Sistema nominal", "Todas las comprobaciones están dentro de sus rangos"
    fila = next((r for r in filas if r.state is estado), None)
    if fila is not None:
        return _texto_fila(fila)
    ue = next((u for u in ues if u.state is estado), None)
    if ue is not None:
        return f"UE {ue.rnti[2:]}: {ue.reason or 'fuera de rango'}", None
    tarjeta = next(t for t in tarjetas if t.state is estado)
    return _texto_tarjeta(tarjeta, estado)


def _resumen_global(tarjetas, filas, ues) -> ResumenGlobal:
    estados = [t.state for t in tarjetas] + [r.state for r in filas] + [u.state for u in ues]
    estado = peor(estados)
    titular, detalle = _titular_y_detalle(estado, tarjetas, filas, ues)
    return ResumenGlobal(
        state=estado,
        headline=titular,
        detail=detalle,
        evaluated=len([e for e in estados if e is not Estado.na]),
        total=len(estados),
        counts=recuento(estados),
    )


def _uptime_del_gnb(m: Medidas, info: dict) -> float | None:
    """Cuánto lleva en marcha el gNB. Se prefiere la lectura de /proc, que no depende del reloj; la de
    Prometheus (hora de arranque guardada) se descarta si sale negativa tras un salto del reloj."""
    if m.gnb_procs == 0:
        return None  # parado: no hay uptime que mostrar
    local = info.get("uptime_s")
    if local is not None:
        return local
    return m.gnb_uptime if m.gnb_uptime is not None and m.gnb_uptime >= 0 else None


def _proceso(f, ahora, m, estado_ram, info) -> Proceso:
    hilos = info.get("threads")
    if hilos is None and m.gnb_hilos is not None:
        hilos = int(m.gnb_hilos)
    reinicios = None if m.gnb_reinicios is None else int(m.gnb_reinicios)
    uptime_txt = None if m.gnb_uptime is None else _duracion(m.gnb_uptime)
    nota_uptime = None if reinicios is None else f"{reinicios} {'reinicio' if reinicios == 1 else 'reinicios'} en 24 h"
    nota_ram = None if m.gnb_ram_pct is None else f"{_es(m.gnb_ram_pct)} % de la RAM del equipo"
    return Proceso(
        name=f.proceso_gnb,
        pid=info.get("pid"),
        threads=hilos,
        policy=info.get("policy"),
        indicators=[
            _ind(f, ahora, "mem_residente", "Memoria residente", _gb(m.gnb_ram_bytes), "GB",
                 estado=estado_ram, nota=nota_ram),
            _ind(f, ahora, "io_lectura", "E/S lectura (SDR)", None, "MB/s", estado=Estado.na,
                 nota="No aplica: radio virtual ZeroMQ"),
            _ind(f, ahora, "io_escritura", "E/S escritura (log)", None, "MB/s", estado=Estado.na,
                 nota="No fiable: el log pasa por la caché de disco"),
            _ind(f, ahora, "uptime", "Uptime continuo", uptime_txt, nota=nota_uptime,
                 estado=Estado.ok if uptime_txt else Estado.nodata),
            # No se distingue una caída de una parada manual: se cuentan todos los arranques nuevos
            _ind(f, ahora, "reinicios", "Reinicios (24 h)", reinicios,
                 nota="Incluye paradas manuales" if reinicios is not None else None,
                 estado=Estado.ok if reinicios is not None else Estado.nodata),
        ],
    )


def construir_todo(f: Fuentes, ventana: str = "15m", ahora: datetime | None = None) -> Resultado:
    """Lee las fuentes UNA vez y construye de ahí todos los bloques de la pantalla."""
    ahora = ahora or datetime.now(timezone.utc)
    minutos, etiqueta = VENTANAS.get(ventana, VENTANAS["15m"])

    m = _leer_prometheus(f, minutos)
    info_gnb = f.proceso(f.proceso_gnb) or {}
    m.gnb_uptime = _uptime_del_gnb(m, info_gnb)
    medicion = f.gnb.ultima()
    edad = f.gnb.edad()
    fresco = medicion is not None and edad is not None and edad <= f.frescura_gnb_s
    core = f.core.leer()

    filas_ue = _filas_ue(f, medicion if fresco else None)
    tabla_ues = TablaUEs(
        band=f.band,
        mimo=None,
        ues=filas_ue,
        total_dl_mbps=round(sum(u.dl_mbps for u in filas_ue), 4),
        total_ul_mbps=round(sum(u.ul_mbps for u in filas_ue), 4),
    )
    tarjetas = [
        _tarjeta_gnb(f, ahora, m, etiqueta),
        _tarjeta_core(f, ahora, m, core, etiqueta),
        _tarjeta_ues(f, ahora, fresco, medicion, filas_ue, etiqueta, minutos),
        _tarjeta_host(f, ahora, m, etiqueta),
    ]
    if f.direcciones is not None:  # T21: IPs y puertos de cada componente, comprobados en vivo
        try:
            por_tarjeta = f.direcciones.leer(fresco)
        except Exception:  # noqa: BLE001 - un fallo de este bloque extra no puede dejar Salud sin tarjetas
            log.exception("No se pudieron comprobar las direcciones de las tarjetas")
            por_tarjeta = {}
        for tarjeta in tarjetas:
            tarjeta.addresses = por_tarjeta.get(tarjeta.id)
    comprobaciones = _comprobaciones(f, ahora, m, medicion, edad, fresco, core)
    estado_ram = evaluar(m.gnb_ram_pct, f.umbrales.limite("gnb.ram_pct"))
    return Resultado(
        overview=Overview(
            ts=ahora,
            global_status=_resumen_global(tarjetas, comprobaciones.rows, filas_ue),
            cards=tarjetas,
        ),
        ues=tabla_ues,
        comprobaciones=comprobaciones,
        proceso=_proceso(f, ahora, m, estado_ram, info_gnb),
    )


# --- punto de entrada para el router: fuentes únicas, creadas al usarlas por primera vez ---

_FUENTES: Fuentes | None = None
_CERROJO = threading.Lock()
_CACHE: dict[str, tuple[float, Resultado]] = {}
_TTL = 1.0  # segundos: varias peticiones en el mismo segundo comparten la misma lectura


def obtener_fuentes() -> Fuentes:
    global _FUENTES
    with _CERROJO:
        if _FUENTES is None:
            s = get_settings()
            gnb = ColectorGnb(s.gnb_ws_url)
            gnb.iniciar()
            _FUENTES = Fuentes(
                prom=Prometheus(s.prometheus_url),
                gnb=gnb,
                core=MetricasCore(s.core_container),
                umbrales=umbrales_por_defecto(),
                nombre_gnb=s.gnbs[0] if s.gnbs else "gnb0",
                proceso_gnb=s.gnb_process,
                band=s.band,
                core_version=s.core_version,
                frescura_gnb_s=s.gnb_stale_s,
                direcciones=Direcciones(),
            )
        return _FUENTES


def reiniciar_fuentes() -> None:
    """Para el colector del gNB y olvida las fuentes (lo usan las pruebas)."""
    global _FUENTES
    with _CERROJO:
        if _FUENTES is not None:
            _FUENTES.gnb.detener()
        _FUENTES = None
        _CACHE.clear()


def forzar() -> None:
    """«Forzar sincronización»: descarta lo guardado y vuelve a leer el core en la próxima petición."""
    fuentes = obtener_fuentes()
    with _CERROJO:
        _CACHE.clear()
    fuentes.core.leer(forzar=True)


def _resultado(ventana: str) -> Resultado:
    fuentes = obtener_fuentes()
    with _CERROJO:
        guardado = _CACHE.get(ventana)
        if guardado and time.monotonic() - guardado[0] < _TTL:
            return guardado[1]
    resultado = construir_todo(fuentes, ventana)
    with _CERROJO:
        _CACHE[ventana] = (time.monotonic(), resultado)
    return resultado


def _resultado_vivo() -> Resultado:
    """Reutiliza cualquier lectura reciente (< _TTL), sin importar la ventana, para bloques puntuales (ISP)."""
    ahora_m = time.monotonic()
    with _CERROJO:
        frescos = [ par for par in _CACHE.values() if ahora_m - par[0] < _TTL ]
        if frescos:
            return max(frescos, key=lambda par: par[0])[1]
    return _resultado("15m")


def overview(ahora=None, ventana: str = "15m") -> Overview:
    return _resultado(ventana).overview


def proceso(nombre: str, ahora=None) -> Proceso:
    if nombre != obtener_fuentes().proceso_gnb:
        raise KeyError(nombre)
    return _resultado_vivo().proceso


def comprobaciones(ahora=None) -> TablaComprobaciones:
    return _resultado_vivo().comprobaciones


def ues(ahora=None) -> TablaUEs:
    return _resultado_vivo().ues
