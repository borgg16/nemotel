"""Ajustes propios del módulo Seguridad UE (variables de entorno NEMOTEL_*).

Viven aquí y no en app/core/config.py porque solo los usa este módulo. Todos se pueden fijar en
`nemotel.env` (copia de `nemotel.env.example`, en la raíz del repositorio), que cargan
`scripts/arrancar.sh` y `scripts/lab.sh`. Lo que no se fija se busca en los sitios habituales, dentro de
la carpeta personal de quien lanzó el backend (NEMOTEL_USER, o SUDO_USER si se usó sudo; nunca la
de root):

    carpeta del laboratorio   NEMOTEL_LAB_DIR       ~/ARM o la carpeta personal
    configuración             NEMOTEL_GNB_CONFIG    <laboratorio>/Config/gnb_zmq.yaml o <laboratorio>/gnb_zmq.yaml
                              NEMOTEL_UE_CONFIG     lo mismo con ue_zmq.conf
    logs                      NEMOTEL_LAB_LOGS      <laboratorio>/Logs
    log de srsue              NEMOTEL_UE_LOG        el `filename` de [log] de ue_zmq.conf, /tmp/ue.log si no
                                                    lo hay (el de srsue), o Logs/ue.log
    log del gNB               NEMOTEL_GNB_LOG       el `filename` de `log:` de gnb_zmq.yaml, o /tmp/gnb.log
    sesiones guardadas        NEMOTEL_LAB_ARCHIVO   Logs/old
    carpeta docker de OCUDU   NEMOTEL_OCUDU_DOCKER  ~/ocudu/docker, ~/Downloads/ocudu/docker, ~/Descargas/ocudu/docker
    ejecutables               NEMOTEL_GNB_BIN       el PATH (y /usr/local/bin, que sudo a veces quita) y las
                              NEMOTEL_SRSUE_BIN     carpetas de compilación (~/ocudu/build/…, ~/srsRAN_4G/build/…,
                                                    también bajo Downloads y Descargas)
    contenedor del core       NEMOTEL_CORE_CONTAINER, servicio de compose NEMOTEL_CORE_SERVICE

GET /api/seguridad_ue/configuracion dice qué se ha encontrado, de dónde ha salido y dónde se ha
buscado lo que falta; la pantalla lo muestra en «Configuración del laboratorio».

Control del laboratorio (arrancar o parar el gNB y el UE, simular ataques, bloquear un UE):
exige root, así que cada acción abre una terminal que pide la contraseña de sudo. Con el backend ya
ejecutado como root, solo se actúa (directamente) si NEMOTEL_SEGURIDAD_CONTROL=1.
"""

import getpass
import os
import pwd
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from ...core.config_lab import candidatas_carpeta_lab, filename_log_gnb, leer_ue_conf
from ...core.estado import Estado

# Carpetas de la carpeta personal donde suele acabar lo que se descarga o se compila
DESCARGAS = ("", "Downloads", "Descargas")
# sudo cambia el PATH (secure_path) y a veces quita /usr/local/bin: se añaden siempre
PATH_EXTRA = ("/usr/local/sbin", "/usr/local/bin", "/usr/sbin", "/usr/bin", "/sbin", "/bin")


def usuario() -> str:
    """Quién usa el laboratorio: NEMOTEL_USER, el que lanzó sudo (SUDO_USER) o el actual."""
    return os.environ.get("NEMOTEL_USER") or os.environ.get("SUDO_USER") or getpass.getuser()


def carpeta_personal() -> Path:
    """La carpeta personal de ese usuario, también si el backend corre con sudo."""
    nombre = os.environ.get("NEMOTEL_USER") or os.environ.get("SUDO_USER")
    if nombre:
        try:
            return Path(pwd.getpwnam(nombre).pw_dir)
        except KeyError:
            pass
    return Path.home()


def _expandir(valor: str) -> Path:
    if valor == "~" or valor.startswith("~/"):
        return carpeta_personal() / valor[2:]  # con sudo, «~» es la carpeta del usuario, no la de root
    return Path(valor).expanduser()


def _ruta(variable: str, por_defecto: Path) -> Path:
    valor = os.getenv(variable)
    return _expandir(valor) if valor else por_defecto


def _primera(candidatas: list[Path]) -> Path:
    """La primera que exista; si no existe ninguna, la primera (para que el mensaje diga cuál falta)."""
    return next((c for c in candidatas if c.exists()), candidatas[0])


# --- Dónde se busca cada cosa (también lo usa el diagnóstico para decir dónde ha mirado) ---------


def candidatas_lab_dir() -> list[Path]:
    return candidatas_carpeta_lab(carpeta_personal())


def _lab_dir() -> Path:
    if os.getenv("NEMOTEL_LAB_DIR"):
        return _ruta("NEMOTEL_LAB_DIR", carpeta_personal())
    # La carpeta del laboratorio es la que tiene Config/ (o los ficheros sueltos); si ninguna, ~/ARM si existe
    for carpeta in candidatas_lab_dir():
        if (carpeta / "Config" / "gnb_zmq.yaml").exists() or (carpeta / "gnb_zmq.yaml").exists():
            return carpeta
    return _primera(candidatas_lab_dir())


def candidatas_config(nombre: str) -> list[Path]:
    """<laboratorio>/Config/ y <laboratorio>/; sin NEMOTEL_LAB_DIR, en ~/ARM y en la carpeta personal."""
    carpetas = [_lab_dir()] if os.getenv("NEMOTEL_LAB_DIR") else candidatas_lab_dir()
    return [ruta for c in carpetas for ruta in (c / "Config" / nombre, c / nombre)]


def candidatas_ocudu() -> list[Path]:
    casa = carpeta_personal()
    return [casa / d / "ocudu" / "docker" for d in DESCARGAS]


def candidatas_bin(nombre: str) -> list[Path]:
    """Dónde suele quedar el ejecutable tras compilarlo sin `make install`."""
    casa = carpeta_personal()
    if nombre == "gnb":
        relativas = [("ocudu", "build", "apps", "gnb", "gnb"), ("srsRAN_Project", "build", "apps", "gnb", "gnb")]
    elif nombre == "srsue":
        relativas = [("srsRAN_4G", "build", "srsue", "src", "srsue"), ("srsRAN-4G", "build", "srsue", "src", "srsue")]
    else:
        relativas = []
    return [casa.joinpath(d, *r) for r in relativas for d in DESCARGAS]


def _path_busqueda() -> str:
    partes = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    return os.pathsep.join(partes + [p for p in PATH_EXTRA if p not in partes])


def resolver_ejecutable(valor: str) -> Path | None:
    """La ruta del ejecutable, o None si no está. `valor` es un nombre («gnb») o una ruta."""
    if "/" in valor:
        ruta = _expandir(valor)
        return ruta if ruta.is_file() and os.access(ruta, os.X_OK) else None
    encontrado = shutil.which(valor, path=_path_busqueda())
    if encontrado:
        return Path(encontrado)
    for candidata in candidatas_bin(valor):
        if candidata.is_file() and os.access(candidata, os.X_OK):
            return candidata
    return None


def _ejecutable(variable: str, nombre: str) -> str:
    """NEMOTEL_*_BIN si está; si no, la ruta encontrada; si no, el nombre (y el diagnóstico avisa)."""
    valor = os.getenv(variable)
    if valor:
        return str(_expandir(valor)) if "/" in valor else valor
    encontrado = resolver_ejecutable(nombre)
    return str(encontrado) if encontrado else nombre


def _ocudu_por_defecto() -> Path:
    """La carpeta docker de OCUDU: la primera que exista de las habituales."""
    return _primera(candidatas_ocudu())


def _por_defecto_db() -> Path:
    return Path(__file__).resolve().parent / "datos" / "seguridad_ue.db"


def filename_de_ue_conf(ue_config: Path) -> str | None:
    """El `filename` de la sección [log] de ue_zmq.conf (None si no hay o no se puede leer)."""
    datos = leer_ue_conf(ue_config)
    return datos.log_filename if datos is not None else None


def filename_de_gnb_yaml(gnb_config: Path) -> str | None:
    """El `filename` de la sección `log:` de gnb_zmq.yaml (None si no hay o no se puede leer)."""
    return filename_log_gnb(gnb_config)


@dataclass(frozen=True)
class AjustesSeguridad:
    gnb_config: Path = field(default_factory=lambda: _ruta("NEMOTEL_GNB_CONFIG", _primera(candidatas_config("gnb_zmq.yaml"))))
    ue_config: Path = field(default_factory=lambda: _ruta("NEMOTEL_UE_CONFIG", _primera(candidatas_config("ue_zmq.conf"))))
    logs: Path = field(default_factory=lambda: _ruta("NEMOTEL_LAB_LOGS", _lab_dir() / "Logs"))
    ocudu_docker: Path = field(default_factory=lambda: _ruta("NEMOTEL_OCUDU_DOCKER", _ocudu_por_defecto()))
    db: Path = field(default_factory=lambda: _ruta("NEMOTEL_SEGURIDAD_DB", _por_defecto_db()))
    control: bool = field(default_factory=lambda: os.getenv("NEMOTEL_SEGURIDAD_CONTROL", "0") == "1")
    netns: str = field(default_factory=lambda: os.getenv("NEMOTEL_UE_NETNS", "ue1"))
    gnb_bin: str = field(default_factory=lambda: _ejecutable("NEMOTEL_GNB_BIN", "gnb"))
    ue_bin: str = field(default_factory=lambda: _ejecutable("NEMOTEL_SRSUE_BIN", "srsue"))
    ue_log_env: str | None = field(default_factory=lambda: os.getenv("NEMOTEL_UE_LOG"))
    gnb_log_env: str | None = field(default_factory=lambda: os.getenv("NEMOTEL_GNB_LOG"))
    archivo_env: str | None = field(default_factory=lambda: os.getenv("NEMOTEL_LAB_ARCHIVO"))
    ue_gateway: str = field(default_factory=lambda: os.getenv("NEMOTEL_UE_GATEWAY", "10.45.1.1"))  # ogstun (lado UPF)
    ue_subred: str = field(default_factory=lambda: os.getenv("NEMOTEL_UE_SUBNET", "10.45.0.0/16"))
    core_ip: str = field(default_factory=lambda: os.getenv("NEMOTEL_CORE_IP", "10.53.1.2"))  # AMF y UPF
    host_ip: str = field(default_factory=lambda: os.getenv("NEMOTEL_HOST_IP", "10.53.1.1"))  # el equipo (gNB)
    metricas_ip: str = field(default_factory=lambda: os.getenv("NEMOTEL_METRICS_IP", "172.19.1.1"))  # red de Grafana
    core_contenedor: str = field(default_factory=lambda: os.getenv("NEMOTEL_CORE_CONTAINER", "open5gs_5gc"))
    core_servicio: str = field(default_factory=lambda: os.getenv("NEMOTEL_CORE_SERVICE", "5gc"))
    compose_ui: str = field(default_factory=lambda: os.getenv("NEMOTEL_UI_COMPOSE", "docker-compose.ui.yml"))
    puerto_iperf: int = 5202        # distinto del 5201 por defecto, para no chocar con pruebas a mano
    limite_ul: str = "1mbit"        # «limitar»: por debajo del mínimo de la regla de exceso de subida (2 Mb/s)

    @property
    def ue_log(self) -> Path:
        """El log de srsue: NEMOTEL_UE_LOG; o el `filename` de [log] de ue_zmq.conf si es una ruta
        absoluta; o /tmp/ue.log si ue_zmq.conf no fija ninguno (es el de srsue); o Logs/ue.log."""
        if self.ue_log_env:
            return _expandir(self.ue_log_env)
        nombre = filename_de_ue_conf(self.ue_config)
        if nombre and nombre.startswith("/"):
            return Path(nombre)
        if nombre == "":
            return Path("/tmp/ue.log")
        return self.logs / "ue.log"

    @property
    def gnb_log(self) -> Path:
        """El log del gNB: NEMOTEL_GNB_LOG, o el `filename` de `log:` de gnb_zmq.yaml si es una ruta
        absoluta, o /tmp/gnb.log (el del gNB por defecto)."""
        if self.gnb_log_env:
            return _expandir(self.gnb_log_env)
        nombre = filename_de_gnb_yaml(self.gnb_config)
        return Path(nombre) if nombre and nombre.startswith("/") else Path("/tmp/gnb.log")

    @property
    def archivo(self) -> Path:
        """Sesiones guardadas por scripts/lab.sh (una carpeta por sesión): NEMOTEL_LAB_ARCHIVO o Logs/old."""
        return _expandir(self.archivo_env) if self.archivo_env else self.logs / "old"


def get_ajustes() -> AjustesSeguridad:
    return AjustesSeguridad()


# --- Diagnóstico: qué se ha encontrado y qué falta, con un mensaje que diga cómo arreglarlo -------


def _origen(variable: str | None, buscado: bool = True) -> str:
    if variable and os.getenv(variable):
        return "nemotel.env o variable"
    return "buscado" if buscado else "por defecto"


def _lista(rutas: list[Path]) -> str:
    return ", ".join(str(r) for r in rutas)


def _fila(clave, titulo, valor, variable, estado, mensaje=None, buscado=True) -> dict:
    return {
        "clave": clave,
        "titulo": titulo,
        "valor": str(valor),
        "variable": variable,
        "origen": _origen(variable, buscado) if variable else "fijo",
        "estado": estado,
        "mensaje": mensaje,
    }


def _filas_config(a: AjustesSeguridad) -> list[dict]:
    filas = []
    for clave, titulo, ruta, variable, nombre in (
        ("gnb_config", "Configuración del gNB", a.gnb_config, "NEMOTEL_GNB_CONFIG", "gnb_zmq.yaml"),
        ("ue_config", "Configuración del UE", a.ue_config, "NEMOTEL_UE_CONFIG", "ue_zmq.conf"),
    ):
        if ruta.is_file():
            filas.append(_fila(clave, titulo, ruta, variable, Estado.ok))
            continue
        buscado = str(ruta) if os.getenv(variable) else _lista(candidatas_config(nombre))
        filas.append(_fila(clave, titulo, ruta, variable, Estado.critical,
                           f"No encuentro {nombre}. Buscado en: {buscado}. Pon su ruta en {variable} (nemotel.env)."))
    return filas


def _si_existe(clave, titulo, ruta: Path, variable, existe: bool, si_falta: str) -> dict:
    """Ajuste que puede no existir todavía: correcto si existe, aviso con lo que pasa si no."""
    if existe:
        return _fila(clave, titulo, ruta, variable, Estado.ok)
    return _fila(clave, titulo, ruta, variable, Estado.warning, si_falta)


def _filas_carpetas_y_logs(a: AjustesSeguridad) -> list[dict]:
    filas = [_si_existe("logs", "Carpeta de logs", a.logs, "NEMOTEL_LAB_LOGS", a.logs.is_dir(),
                        "No existe todavía; se crea al iniciar el gNB o el UE desde NEMOTEL. Cámbiala con NEMOTEL_LAB_LOGS.")]
    for clave, titulo, ruta, variable in (
        ("ue_log", "Log de srsue", a.ue_log, "NEMOTEL_UE_LOG"),
        ("gnb_log", "Log del gNB", a.gnb_log, "NEMOTEL_GNB_LOG"),
    ):
        filas.append(_si_existe(clave, titulo, ruta, variable, ruta.is_file(),
                                f"Aún no existe: aparece cuando arranca el proceso. Si escribe en otro sitio, ponlo en {variable}."))
    filas.append(_si_existe("archivo", "Sesiones guardadas", a.archivo, "NEMOTEL_LAB_ARCHIVO", a.archivo.is_dir(),
                            "Aún no hay ninguna: se guardan al parar el gNB o todo el laboratorio (scripts/lab.sh)."))
    return filas


def _core_en_marcha(contenedor: str) -> bool:
    docker = resolver_ejecutable("docker")
    if not docker or not contenedor:
        return False
    try:
        r = subprocess.run(
            [str(docker), "inspect", "-f", "{{.State.Running}}", contenedor],
            capture_output=True, text=True, timeout=2, check=False,
        )
        return r.returncode == 0 and r.stdout.strip() == "true"
    except (OSError, subprocess.SubprocessError):
        return False


def _fila_ocudu(a: AjustesSeguridad) -> dict:
    clave, titulo, variable = "ocudu_docker", "Carpeta docker de OCUDU", "NEMOTEL_OCUDU_DOCKER"
    if (a.ocudu_docker / "docker-compose.yml").is_file():
        return _fila(clave, titulo, a.ocudu_docker, variable, Estado.ok)
    buscado = str(a.ocudu_docker) if os.getenv(variable) else _lista(candidatas_ocudu())
    if _core_en_marcha(a.core_contenedor):
        return _fila(
            clave, titulo, a.ocudu_docker, variable, Estado.warning,
            f"El core ({a.core_contenedor}) ya está en marcha, pero no encuentro docker-compose.yml de OCUDU "
            f"(buscado en: {buscado}). Pon la carpeta en NEMOTEL_OCUDU_DOCKER si quieres recrearlo desde aquí.",
        )
    return _fila(clave, titulo, a.ocudu_docker, variable, Estado.critical,
                 f"No encuentro docker-compose.yml de OCUDU. Buscado en: {buscado}. "
                 "Pon la carpeta en NEMOTEL_OCUDU_DOCKER (nemotel.env). Sin ella no se puede iniciar el core por primera vez desde aquí.")


def _filas_ejecutables(a: AjustesSeguridad) -> list[dict]:
    filas = []
    for clave, titulo, valor, variable, nombre in (
        ("gnb_bin", "Ejecutable del gNB", a.gnb_bin, "NEMOTEL_GNB_BIN", "gnb"),
        ("ue_bin", "Ejecutable de srsue", a.ue_bin, "NEMOTEL_SRSUE_BIN", "srsue"),
    ):
        if ruta := resolver_ejecutable(valor):
            filas.append(_fila(clave, titulo, ruta, variable, Estado.ok))
            continue
        sitios = "PATH, " + ", ".join(PATH_EXTRA[:2]) + ", " + _lista(candidatas_bin(nombre))
        filas.append(_fila(clave, titulo, valor, variable, Estado.critical,
                           f"No encuentro «{valor}». Buscado en: {sitios}. Pon su ruta completa en {variable} (nemotel.env)."))
    return filas


def _filas_informativas(a: AjustesSeguridad) -> list[dict]:
    return [
        _fila("core_contenedor", "Contenedor del core", f"{a.core_contenedor} (servicio {a.core_servicio})",
              "NEMOTEL_CORE_CONTAINER", Estado.na, buscado=False),
        _fila("netns", "Espacio de nombres del UE", a.netns, "NEMOTEL_UE_NETNS", Estado.na, buscado=False),
        _fila("red", "Direcciones del laboratorio",
              f"core {a.core_ip} · equipo {a.host_ip} · UE {a.ue_subred} por {a.ue_gateway} · métricas {a.metricas_ip}",
              None, Estado.na),
    ]


def diagnostico(a: AjustesSeguridad) -> list[dict]:
    """Cada ajuste con su valor, de dónde sale, su estado (ok, warning, critical o na) y, si falta
    algo, qué se ha buscado y qué variable fijar. Lo pinta «Configuración del laboratorio»."""
    usuario_fila = _fila("usuario", "Usuario del laboratorio", f"{usuario()} ({carpeta_personal()})", "NEMOTEL_USER",
                         Estado.ok, buscado=False)
    return [
        usuario_fila,
        *_filas_config(a),
        *_filas_carpetas_y_logs(a),
        _fila_ocudu(a),
        *_filas_ejecutables(a),
        *_filas_informativas(a),
    ]


def fichero_env() -> str | None:
    """El nemotel.env que cargó el script de arranque (lo anota en NEMOTEL_ENV_FILE), si cargó alguno."""
    return os.environ.get("NEMOTEL_ENV_FILE") or None
