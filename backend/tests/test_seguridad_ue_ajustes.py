"""Pruebas de los ajustes de Seguridad UE: dónde se busca cada cosa en una instalación nativa o en
una máquina virtual (otros usuarios, otras carpetas) y qué mensaje sale cuando algo falta.

No hace falta el laboratorio: se monta una carpeta personal falsa en tmp_path.
"""

import os
import stat
from pathlib import Path

import pytest

from app.core.estado import Estado
from app.modules.seguridad_ue import ajustes as modulo
from app.modules.seguridad_ue.ajustes import AjustesSeguridad, diagnostico, resolver_ejecutable
from app.modules.seguridad_ue.historial import Historial

VARIABLES = [
    "NEMOTEL_USER", "NEMOTEL_LAB_DIR", "NEMOTEL_GNB_CONFIG", "NEMOTEL_UE_CONFIG", "NEMOTEL_LAB_LOGS",
    "NEMOTEL_OCUDU_DOCKER", "NEMOTEL_GNB_BIN", "NEMOTEL_SRSUE_BIN", "NEMOTEL_UE_LOG", "NEMOTEL_GNB_LOG",
    "NEMOTEL_LAB_ARCHIVO", "NEMOTEL_CORE_CONTAINER", "NEMOTEL_CORE_SERVICE", "NEMOTEL_METRICS_IP",
]


@pytest.fixture()
def casa(monkeypatch, tmp_path):
    """Una carpeta personal vacía, sin ninguna variable NEMOTEL_* y sin gnb ni srsue en el PATH."""
    for variable in VARIABLES:
        monkeypatch.delenv(variable, raising=False)
    carpeta = tmp_path / "home" / "vmuser"
    carpeta.mkdir(parents=True)
    monkeypatch.setattr(modulo, "carpeta_personal", lambda: carpeta)
    monkeypatch.setenv("PATH", str(tmp_path / "vacio"))
    monkeypatch.setattr(modulo, "PATH_EXTRA", ())
    return carpeta


def fichero(ruta: Path, texto: str = "") -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(texto, encoding="utf-8")
    return ruta


def ejecutable(ruta: Path) -> Path:
    fichero(ruta, "#!/bin/sh\n")
    ruta.chmod(ruta.stat().st_mode | stat.S_IXUSR)
    return ruta


def fila(filas, clave):
    return next(f for f in filas if f["clave"] == clave)


def test_la_guia_del_laboratorio_se_encuentra_sola(casa):
    """Instalación nativa como la de la guía: ~/ARM/Config, ~/ARM/Logs y OCUDU en Descargas."""
    fichero(casa / "ARM" / "Config" / "gnb_zmq.yaml", "log:\n  filename: /tmp/gnb.log\n")
    fichero(casa / "ARM" / "Config" / "ue_zmq.conf", "[log]\nfilename = /tmp/ue.log\n")
    fichero(casa / "Descargas" / "ocudu" / "docker" / "docker-compose.yml")
    a = AjustesSeguridad()
    assert a.gnb_config == casa / "ARM" / "Config" / "gnb_zmq.yaml"
    assert a.ue_config == casa / "ARM" / "Config" / "ue_zmq.conf"
    assert a.logs == casa / "ARM" / "Logs"
    assert a.ocudu_docker == casa / "Descargas" / "ocudu" / "docker"
    assert a.archivo == casa / "ARM" / "Logs" / "old"


def test_en_una_vm_sin_carpeta_arm_se_usa_la_carpeta_personal(casa):
    """Máquina virtual con los ficheros sueltos en la carpeta personal y OCUDU en ~/ocudu."""
    fichero(casa / "gnb_zmq.yaml")
    fichero(casa / "ue_zmq.conf")
    fichero(casa / "ocudu" / "docker" / "docker-compose.yml")
    a = AjustesSeguridad()
    assert a.gnb_config == casa / "gnb_zmq.yaml"
    assert a.ue_config == casa / "ue_zmq.conf"
    assert a.logs == casa / "Logs"
    assert a.ocudu_docker == casa / "ocudu" / "docker"


def test_las_variables_mandan_sobre_lo_que_se_encuentre(casa, monkeypatch, tmp_path):
    fichero(casa / "ARM" / "Config" / "gnb_zmq.yaml")
    otra = fichero(tmp_path / "lab" / "mi_gnb.yaml")
    monkeypatch.setenv("NEMOTEL_GNB_CONFIG", str(otra))
    monkeypatch.setenv("NEMOTEL_LAB_LOGS", "~/registros")
    monkeypatch.setenv("NEMOTEL_CORE_CONTAINER", "mi_core")
    monkeypatch.setenv("NEMOTEL_CORE_SERVICE", "core")
    a = AjustesSeguridad()
    assert a.gnb_config == otra
    assert a.logs == casa / "registros"  # «~» es la carpeta del usuario, también con sudo
    assert (a.core_contenedor, a.core_servicio) == ("mi_core", "core")


def test_nemotel_user_elige_la_carpeta_personal(monkeypatch):
    monkeypatch.setenv("NEMOTEL_USER", "root")
    monkeypatch.delenv("SUDO_USER", raising=False)
    assert modulo.usuario() == "root"
    assert modulo.carpeta_personal() == Path("/root")


def test_los_ejecutables_se_buscan_en_las_carpetas_de_compilacion(casa):
    assert resolver_ejecutable("gnb") is None
    gnb = ejecutable(casa / "Downloads" / "ocudu" / "build" / "apps" / "gnb" / "gnb")
    srsue = ejecutable(casa / "srsRAN_4G" / "build" / "srsue" / "src" / "srsue")
    assert resolver_ejecutable("gnb") == gnb
    a = AjustesSeguridad()
    assert (a.gnb_bin, a.ue_bin) == (str(gnb), str(srsue))


def test_un_ejecutable_en_el_path_gana_a_la_carpeta_de_compilacion(casa, monkeypatch, tmp_path):
    ejecutable(casa / "ocudu" / "build" / "apps" / "gnb" / "gnb")
    instalado = ejecutable(tmp_path / "bin" / "gnb")
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    assert resolver_ejecutable("gnb") == instalado


def test_el_log_del_ue_es_el_de_srsue_si_la_configuracion_no_fija_ninguno(casa):
    fichero(casa / "ARM" / "Config" / "gnb_zmq.yaml")
    fichero(casa / "ARM" / "Config" / "ue_zmq.conf", "[rf]\ndevice_name = zmq\n[pcap]\nnas_filename = /tmp/nas.pcap\n")
    assert AjustesSeguridad().ue_log == Path("/tmp/ue.log")


def test_el_filename_de_otra_seccion_no_es_el_log_del_ue(casa):
    fichero(casa / "ARM" / "Config" / "ue_zmq.conf", "[log]\nfilename = /var/log/ue.log\n[otra]\nfilename = /x\n")
    assert AjustesSeguridad().ue_log == Path("/var/log/ue.log")


def test_el_log_del_gnb_sale_de_su_yaml_o_es_el_de_por_defecto(casa):
    gnb = fichero(casa / "ARM" / "Config" / "gnb_zmq.yaml", "log:\n  filename: /home/x/gnb.log\n  all_level: info\n")
    assert AjustesSeguridad().gnb_log == Path("/home/x/gnb.log")
    gnb.write_text("cu_cp:\n  amf:\n    addr: 10.53.1.2\n", encoding="utf-8")
    assert AjustesSeguridad().gnb_log == Path("/tmp/gnb.log")


def test_el_diagnostico_dice_donde_ha_buscado_lo_que_falta(casa):
    filas = diagnostico(AjustesSeguridad())
    gnb = fila(filas, "gnb_config")
    assert gnb["estado"] is Estado.critical
    assert str(casa / "ARM" / "Config" / "gnb_zmq.yaml") in gnb["mensaje"]
    assert "NEMOTEL_GNB_CONFIG" in gnb["mensaje"]
    ocudu = fila(filas, "ocudu_docker")
    assert ocudu["estado"] is Estado.critical
    for sitio in ("ocudu/docker", "Downloads/ocudu/docker", "Descargas/ocudu/docker"):
        assert sitio in ocudu["mensaje"]
    binario = fila(filas, "ue_bin")
    assert binario["estado"] is Estado.critical and "NEMOTEL_SRSUE_BIN" in binario["mensaje"]
    assert fila(filas, "logs")["estado"] is Estado.warning  # se crea sola


def test_el_diagnostico_en_verde_cuando_todo_esta(casa):
    fichero(casa / "ARM" / "Config" / "gnb_zmq.yaml")
    fichero(casa / "ARM" / "Config" / "ue_zmq.conf")
    (casa / "ARM" / "Logs" / "old").mkdir(parents=True)
    fichero(casa / "ocudu" / "docker" / "docker-compose.yml")
    ejecutable(casa / "ocudu" / "build" / "apps" / "gnb" / "gnb")
    ejecutable(casa / "srsRAN_4G" / "build" / "srsue" / "src" / "srsue")
    filas = diagnostico(AjustesSeguridad())
    for clave in ("gnb_config", "ue_config", "logs", "archivo", "ocudu_docker", "gnb_bin", "ue_bin"):
        assert fila(filas, clave)["estado"] is Estado.ok, clave
    assert fila(filas, "gnb_config")["origen"] == "buscado"


class Equipo:
    """Un equipo en el que no hay nada: ni gnb ni srsue en el PATH de root."""

    def __init__(self, hay_ejecutables=False):
        self.hay = hay_ejecutables
        self.ordenes = []

    def sh(self, orden, timeout=120):
        self.ordenes.append(orden)
        if orden.startswith("command -v "):
            return (0, "/usr/local/bin/x") if self.hay else (1, "")
        if orden.startswith("docker inspect"):
            return 0, "true"
        if orden.startswith("pgrep"):
            return 1, ""
        return 0, ""

    def lanzar(self, orden, consola):
        raise AssertionError(f"no debería lanzar nada: {orden}")


def test_fichero_env_dice_que_nemotel_env_se_cargo(monkeypatch):
    monkeypatch.delenv("NEMOTEL_ENV_FILE", raising=False)
    assert modulo.fichero_env() is None
    monkeypatch.setenv("NEMOTEL_ENV_FILE", "/opt/nemotel/nemotel.env")
    assert modulo.fichero_env() == "/opt/nemotel/nemotel.env"


def test_el_ejemplo_de_nemotel_env_documenta_cada_variable_de_los_ajustes():
    ejemplo = Path(__file__).resolve().parents[2] / "nemotel.env.example"
    texto = ejemplo.read_text(encoding="utf-8")
    codigo = Path(modulo.__file__).read_text(encoding="utf-8")
    import re

    usadas = set(re.findall(r'"(NEMOTEL_[A-Z_]+)"', codigo)) - {"NEMOTEL_ENV_FILE"}
    faltan = sorted(v for v in usadas if v not in texto)
    assert not faltan, f"nemotel.env.example no documenta: {faltan}"
