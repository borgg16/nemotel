"""Resolución de identidad del UE del laboratorio (SRP).

Cuando `ue.log` supera los 2 MB por trazas de PHY/MAC, el acceso aleatorio (`c-rnti=`) y la sesión
PDU (`IP:`) iniciales salen de la cola leída. Este módulo recupera el RNTI y la IP combinando:
  1. La cola reciente de `ue.log`.
  2. La cabecera inicial del mismo fichero `ue.log` (cacheada por inodo).
  3. El último registro válido guardado en el historial SQLite para ese IMSI.
"""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ...core.config_lab import leer_ue_conf
from .collectors import registros_ue
from .historial import Historial


@dataclass(frozen=True)
class IdentidadUELab:
    id: str
    netns: str
    fuente_logs: str
    imsi: str | None
    dnn: str | None
    rnti: str | None
    ip: str | None


def _ip_exitosa(intentos: list[registros_ue.Intento]) -> str | None:
    return next((i.ip for i in reversed(intentos) if i.ok and i.ip), None)


def _desde_cabecera(
    ue_log: Path, fuente_logs: str, imsi: str | None, historial: Historial, ahora: datetime
) -> tuple[str | None, str | None]:
    cabecera = registros_ue.leer_cabecera(ue_log)
    if not cabecera:
        return None, None
    intentos_cab = registros_ue.intentos(cabecera, ahora, fuente=fuente_logs)
    historial.guardar_intentos(intentos_cab, imsi)
    return registros_ue.ultimo_rnti(cabecera), _ip_exitosa(intentos_cab)


def _desde_historial(historial: Historial, imsi: str | None) -> tuple[str | None, str | None]:
    if not imsi or not historial.disponible:
        return None, None
    for reg in historial.registros(limite=20):
        if reg.get("imsi") == imsi and reg.get("ok"):
            return reg.get("rnti"), reg.get("ip")
    return None, None


def _completar_rnti_ip(
    rnti: str | None,
    ip: str | None,
    ue_log: Path,
    fuente_logs: str,
    imsi: str | None,
    historial: Historial,
    ahora: datetime,
    usar_cabecera_disco: bool,
) -> tuple[str | None, str | None]:
    if (rnti is None or ip is None) and usar_cabecera_disco:
        c_rnti, c_ip = _desde_cabecera(ue_log, fuente_logs, imsi, historial, ahora)
        rnti = rnti or c_rnti
        ip = ip or c_ip
    if rnti is None or ip is None:
        h_rnti, h_ip = _desde_historial(historial, imsi)
        rnti = rnti or h_rnti
        ip = ip or h_ip
    return rnti, ip


def resolver_identidad(
    ue_config: Path,
    ue_log: Path,
    netns_defecto: str,
    lineas_cola: list[str],
    intentos_cola: list[registros_ue.Intento],
    historial: Historial,
    ahora: datetime,
    *,
    usar_cabecera_disco: bool = True,
) -> IdentidadUELab:
    conf = leer_ue_conf(ue_config)
    imsi = conf.imsi if conf else None
    dnn = conf.dnn if conf else None
    netns = (conf.netns if conf else None) or netns_defecto or "ue1"
    fuente_logs = f"ue.{netns}"
    rnti, ip = _completar_rnti_ip(
        registros_ue.ultimo_rnti(lineas_cola),
        _ip_exitosa(intentos_cola),
        ue_log,
        fuente_logs,
        imsi,
        historial,
        ahora,
        usar_cabecera_disco,
    )
    return IdentidadUELab(
        id=f"imsi-{imsi}" if imsi else "ue-laboratorio",
        netns=netns,
        fuente_logs=fuente_logs,
        imsi=imsi,
        dnn=dnn,
        rnti=rnti,
        ip=ip,
    )
