"""Ajustes propios del módulo Seguridad UE (variables de entorno NEMOTEL_*).

Viven aquí y no en app/core/config.py porque solo los usa este módulo. Las rutas por defecto
siguen la guía del laboratorio (Config/ y Logs/ en la carpeta personal); si las vuestras son
otras, se cambian con las variables, por ejemplo:

    NEMOTEL_LAB_DIR=~/ARM                              carpeta con Config/ y Logs/
    NEMOTEL_OCUDU_DOCKER=~/Downloads/ocudu/docker       carpeta docker de OCUDU (core); por defecto,
                                                       ~/ocudu/docker, ~/Downloads/... o ~/Descargas/...
    NEMOTEL_UE_LOG=/tmp/ue.log                         log de srsue, si no es el `filename` de ue_zmq.conf
    NEMOTEL_GNB_BIN, NEMOTEL_SRSUE_BIN                 ejecutables (por defecto «gnb» y «srsue»)
    NEMOTEL_SEGURIDAD_DB                               base de datos del historial

Con `sudo`, la carpeta personal es la del usuario que lo lanzó (SUDO_USER), no la de root.

Control del laboratorio (arrancar o parar el gNB y el UE, simular ataques, bloquear un UE):
solo se activa con NEMOTEL_SEGURIDAD_CONTROL=1 y el backend ejecutado como root, porque gnb,
srsue, ip netns, iptables y docker lo exigen. Sin eso, el módulo solo lee y recomienda.
"""

import os
import pwd
import re
from dataclasses import dataclass, field
from pathlib import Path


def carpeta_personal() -> Path:
    """La carpeta personal de quien lanzó el backend, también si lo hizo con sudo."""
    usuario = os.environ.get("SUDO_USER")
    if usuario:
        try:
            return Path(pwd.getpwnam(usuario).pw_dir)
        except KeyError:
            pass
    return Path.home()


def _ruta(variable: str, por_defecto: Path) -> Path:
    valor = os.getenv(variable)
    if not valor:
        return por_defecto
    if valor == "~" or valor.startswith("~/"):
        return carpeta_personal() / valor[2:]  # con sudo, «~» es la carpeta del usuario, no la de root
    return Path(valor).expanduser()


def _lab_dir() -> Path:
    return _ruta("NEMOTEL_LAB_DIR", carpeta_personal())


def _ocudu_por_defecto() -> Path:
    """La carpeta docker de OCUDU: la primera que exista de las habituales."""
    casa = carpeta_personal()
    opciones = [casa / "ocudu" / "docker", casa / "Downloads" / "ocudu" / "docker", casa / "Descargas" / "ocudu" / "docker"]
    return next((o for o in opciones if o.is_dir()), opciones[0])


def _por_defecto_db() -> Path:
    return Path(__file__).resolve().parent / "datos" / "seguridad_ue.db"


@dataclass(frozen=True)
class AjustesSeguridad:
    gnb_config: Path = field(default_factory=lambda: _ruta("NEMOTEL_GNB_CONFIG", _lab_dir() / "Config" / "gnb_zmq.yaml"))
    ue_config: Path = field(default_factory=lambda: _ruta("NEMOTEL_UE_CONFIG", _lab_dir() / "Config" / "ue_zmq.conf"))
    logs: Path = field(default_factory=lambda: _ruta("NEMOTEL_LAB_LOGS", _lab_dir() / "Logs"))
    ocudu_docker: Path = field(default_factory=lambda: _ruta("NEMOTEL_OCUDU_DOCKER", _ocudu_por_defecto()))
    db: Path = field(default_factory=lambda: _ruta("NEMOTEL_SEGURIDAD_DB", _por_defecto_db()))
    control: bool = field(default_factory=lambda: os.getenv("NEMOTEL_SEGURIDAD_CONTROL", "0") == "1")
    netns: str = field(default_factory=lambda: os.getenv("NEMOTEL_UE_NETNS", "ue1"))
    gnb_bin: str = field(default_factory=lambda: os.getenv("NEMOTEL_GNB_BIN", "gnb"))        # con sudo, en /usr/local/bin
    ue_bin: str = field(default_factory=lambda: os.getenv("NEMOTEL_SRSUE_BIN", "srsue"))
    ue_log_env: str | None = field(default_factory=lambda: os.getenv("NEMOTEL_UE_LOG"))
    ue_gateway: str = "10.45.1.1"   # ogstun: puerta de enlace del UE (lado UPF)
    ue_subred: str = "10.45.0.0/16"
    core_ip: str = "10.53.1.2"      # AMF y UPF
    host_ip: str = "10.53.1.1"      # el equipo en el puente de Docker (donde corre el gNB)
    core_contenedor: str = field(default_factory=lambda: os.getenv("NEMOTEL_CORE_CONTAINER", "open5gs_5gc"))
    puerto_iperf: int = 5202        # distinto del 5201 por defecto, para no chocar con pruebas a mano
    limite_ul: str = "1mbit"        # «limitar»: por debajo del mínimo de la regla de exceso de subida (2 Mb/s)

    @property
    def ue_log(self) -> Path:
        """El log de srsue: NEMOTEL_UE_LOG, o el `filename` de la sección [log] de ue_zmq.conf
        si es una ruta absoluta, o Logs/ue.log."""
        if self.ue_log_env:
            return Path(self.ue_log_env).expanduser()
        try:
            texto = self.ue_config.read_text(encoding="utf-8", errors="replace")
        except OSError:
            texto = ""
        m = re.search(r"^\s*filename\s*=\s*(\S+)\s*$", texto, re.MULTILINE)
        if m and m.group(1).startswith("/"):
            return Path(m.group(1))
        return self.logs / "ue.log"


def get_ajustes() -> AjustesSeguridad:
    return AjustesSeguridad()
