"""Dónde están los registros y las capturas del laboratorio.

Se usan las mismas rutas y variables que `scripts/lab.sh` y el módulo de control del laboratorio:
  - NEMOTEL_LAB_DIR (por defecto ~/arm), NEMOTEL_LAB_CONFIG (<lab>/Config), NEMOTEL_LAB_LOGS (<lab>/Logs).
  - NEMOTEL_GNB_CONFIG (<config>/gnb_zmq.yaml): de ahí salen el registro y las capturas del gNB.
  - NEMOTEL_UE_CONFIGS (<config>/ue_zmq*.conf): cada configuración es un UE, identificado por el `netns` de [gw].
    De cada una salen su registro ([log] filename) y sus capturas ([pcap]).
  - NEMOTEL_CORE_CONTAINER (open5gs_5gc): el core se lee con `docker logs`.

Las consolas (`gnb_consola.log`, `ue_<id>_consola.log`) y la auditoría (`nemotel_control.log`) las escribe
`scripts/lab.sh` en la carpeta de registros.
"""

import configparser
import glob
import os
import re
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import yaml

from ...core.estado import Estado
from ...core.rutas import carpeta_config, carpeta_lab, carpeta_logs
from .schemas import Fuente

ID_VALIDO = re.compile(r"^[A-Za-z0-9_-]+$")
Formato = Literal["srsran", "open5gs", "consola", "control", "pcap"]
TipoCaptura = Literal["mac", "ngap", "nas"]

PROTOCOLOS = {
    "mac": "MAC-NR · RLC · PDCP · RRC · NAS-5GS",
    "ngap": "NGAP (N2, gNB ↔ AMF)",
    "nas": "NAS-5GS (UE ↔ AMF)",
}


@dataclass(frozen=True)
class Rutas:
    lab: Path
    config: Path
    logs: Path
    gnb_config: Path
    ue_patron: str
    core: str


@dataclass
class Definicion:
    """Una fuente con lo necesario para leerla (la parte pública es `fuente`)."""

    fuente: Fuente
    formato: Formato
    ruta: Path | None = None
    contenedor: str | None = None
    captura: TipoCaptura | None = None


@dataclass
class ConfigUE:
    id: str
    config: Path
    imsi: str | None
    log: Path
    capturas: dict[str, Path] = field(default_factory=dict)  # tipo → ruta (solo las activadas)
    desactivadas: list[str] = field(default_factory=list)


def rutas(env: dict[str, str] | None = None) -> Rutas:
    env = os.environ if env is None else env
    lab, config, logs = carpeta_lab(env), carpeta_config(env), carpeta_logs(env)
    gnb = Path(env["NEMOTEL_GNB_CONFIG"]) if env.get("NEMOTEL_GNB_CONFIG") else config / "gnb_zmq.yaml"
    ue = os.path.expanduser(env["NEMOTEL_UE_CONFIGS"]) if env.get("NEMOTEL_UE_CONFIGS") else str(config / "ue_zmq*.conf")
    return Rutas(lab=lab, config=config, logs=logs, gnb_config=gnb, ue_patron=ue, core=env.get("NEMOTEL_CORE_CONTAINER", "open5gs_5gc"))


def _gnb(r: Rutas) -> tuple[Path, dict[str, Path], list[str]]:
    """Registro y capturas del gNB según su configuración. Sin configuración legible, los nombres por defecto."""
    log = r.logs / "gnb.log"
    capturas: dict[str, Path] = {}
    desactivadas: list[str] = []
    try:
        cfg = yaml.safe_load(r.gnb_config.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        cfg = {}
    if not isinstance(cfg, dict):  # un YAML que no es un diccionario no debe tumbar todas las rutas
        cfg = {}
    if isinstance(cfg.get("log"), dict) and cfg["log"].get("filename"):
        log = Path(str(cfg["log"]["filename"]))
    pcap = cfg.get("pcap") if isinstance(cfg.get("pcap"), dict) else {}
    for tipo in ("mac", "ngap"):
        nombre = pcap.get(f"{tipo}_filename")
        if pcap.get(f"{tipo}_enable") is True:
            capturas[tipo] = Path(str(nombre)) if nombre else r.logs / f"gnb_{tipo}.pcap"
        else:
            desactivadas.append(tipo)
    return log, capturas, desactivadas


def _ini(texto: str) -> configparser.ConfigParser:
    cp = configparser.ConfigParser(inline_comment_prefixes=("#", ";"), strict=False, interpolation=None)
    cp.read_string(texto)
    return cp


class Desconocida(LookupError):
    """Una fuente o una captura con un id que no existe (para distinguirla de un KeyError interno)."""


def ues(r: Rutas) -> list[ConfigUE]:
    """Cada configuración de srsue con un `netns` válido y no repetido es un UE (mismo criterio que lab.sh)."""
    encontrados: list[ConfigUE] = []
    vistos: set[str] = set()
    for ruta in sorted(glob.glob(r.ue_patron)):
        try:
            cp = _ini(Path(ruta).read_text(encoding="utf-8", errors="replace"))
        except (OSError, configparser.Error):
            continue
        netns = cp.get("gw", "netns", fallback="").strip()
        if not netns or netns in vistos or not ID_VALIDO.match(netns):
            continue
        vistos.add(netns)
        activas = {x.strip() for x in cp.get("pcap", "enable", fallback="none").split(",")}
        capturas, desactivadas = {}, []
        # Sin ruta en la configuración, srsue usa /tmp; aquí se busca en la carpeta de registros del laboratorio,
        # para no leer un fichero de /tmp que cualquier usuario del equipo podría haber creado.
        for tipo, clave, defecto in (("mac", "mac_nr_filename", str(r.logs / f"ue_{netns}_mac_nr.pcap")), ("nas", "nas_filename", str(r.logs / f"ue_{netns}_nas.pcap"))):
            if ("mac_nr" if tipo == "mac" else "nas") in activas:
                capturas[tipo] = Path(cp.get("pcap", clave, fallback=defecto).strip())
            else:
                desactivadas.append(tipo)
        encontrados.append(
            ConfigUE(
                id=netns,
                config=Path(ruta),
                imsi=cp.get("usim", "imsi", fallback=None),
                log=Path(cp.get("log", "filename", fallback=str(r.logs / f"ue_{netns}.log")).strip()),
                capturas=capturas,
                desactivadas=desactivadas,
            )
        )
    return encontrados


def _fichero(id_: str, nombre: str, bloque, tipo, ruta: Path, *, ue=None, ausente: str, protocolos=None, vacia: str | None = None) -> Fuente:
    try:
        st = ruta.stat()
        legible = os.access(ruta, os.R_OK)
    except OSError:
        return Fuente(
            id=id_, nombre=nombre, bloque=bloque, tipo=tipo, ue=ue, ruta=str(ruta), disponible=False,
            estado=Estado.nodata, detalle=ausente, protocolos=protocolos,
        )
    detalle = None if legible else "Sin permiso de lectura para el usuario de la API"
    if legible and st.st_size == 0 and vacia:
        detalle = vacia
    return Fuente(
        id=id_, nombre=nombre, bloque=bloque, tipo=tipo, ue=ue, ruta=str(ruta), disponible=legible,
        estado=Estado.ok if legible else Estado.nodata, detalle=detalle, tamano_bytes=st.st_size,
        modificado=datetime.fromtimestamp(st.st_mtime, tz=timezone.utc), protocolos=protocolos,
    )


def _desactivada(id_: str, nombre: str, bloque, ue, tipo_captura: str, donde: str) -> Fuente:
    return Fuente(
        id=id_, nombre=nombre, bloque=bloque, tipo="captura", ue=ue, disponible=False, estado=Estado.na,
        detalle=f"Desactivada en {donde}", protocolos=PROTOCOLOS[tipo_captura],
    )


NOMBRE_CAPTURA = {"mac": "MAC", "ngap": "NGAP", "nas": "NAS"}
VACIA = {
    "mac": "Vacía: el programa todavía no ha escrito paquetes",
    "ngap": "Vacía: el gNB escribe la captura NGAP al pararse",
    "nas": "Vacía: el UE escribe la captura NAS al pararse",
}


def descubrir(env: dict[str, str] | None = None) -> tuple[list[Definicion], list[Definicion], list[ConfigUE]]:
    """Registros, capturas y UEs del laboratorio, aunque no existan todavía (se marcan como «sin datos»)."""
    r = rutas(env)
    registros: list[Definicion] = []
    capturas: list[Definicion] = []

    gnb_log, gnb_pcaps, gnb_off = _gnb(r)
    registros.append(Definicion(
        _fichero("gnb", "gNB · registro", "gnb", "log", gnb_log, ausente=f"No existe {gnb_log}: el gNB no se ha arrancado con esta configuración"),
        "srsran", ruta=gnb_log,
    ))
    consola = r.logs / "gnb_consola.log"
    registros.append(Definicion(
        _fichero("gnb.consola", "gNB · consola", "gnb", "consola", consola, ausente="Solo existe si el gNB se arrancó desde NEMOTEL"),
        "consola", ruta=consola,
    ))
    registros.append(Definicion(
        Fuente(id="core", nombre=f"Core · {r.core}", bloque="core", tipo="contenedor", disponible=True, estado=Estado.ok,
               detalle="docker logs del contenedor (AMF, SMF, UPF, NRF…)"),
        "open5gs", contenedor=r.core,
    ))
    for tipo, ruta in gnb_pcaps.items():
        capturas.append(Definicion(
            _fichero(f"gnb.{tipo}", f"gNB · {NOMBRE_CAPTURA[tipo]}", "gnb", "captura", ruta, ausente=f"No existe {ruta}",
                     protocolos=PROTOCOLOS[tipo], vacia=VACIA[tipo]),
            "pcap", ruta=ruta, captura=tipo,
        ))
    for tipo in gnb_off:
        capturas.append(Definicion(_desactivada(f"gnb.{tipo}", f"gNB · {NOMBRE_CAPTURA[tipo]}", "gnb", None, tipo, r.gnb_config.name), "pcap", captura=tipo))

    lista_ues = ues(r)
    for ue in lista_ues:
        registros.append(Definicion(
            _fichero(f"ue.{ue.id}", f"UE {ue.id} · registro", "ue", "log", ue.log, ue=ue.id, ausente=f"No existe {ue.log}: el UE no se ha arrancado"),
            "srsran", ruta=ue.log,
        ))
        consola = r.logs / f"ue_{ue.id}_consola.log"
        registros.append(Definicion(
            _fichero(f"ue.{ue.id}.consola", f"UE {ue.id} · consola", "ue", "consola", consola, ue=ue.id,
                     ausente="Solo existe si el UE se arrancó desde NEMOTEL"),
            "consola", ruta=consola,
        ))
        for tipo, ruta in ue.capturas.items():
            capturas.append(Definicion(
                _fichero(f"ue.{ue.id}.{tipo}", f"UE {ue.id} · {NOMBRE_CAPTURA[tipo]}", "ue", "captura", ruta, ue=ue.id,
                         ausente=f"No existe {ruta}", protocolos=PROTOCOLOS[tipo], vacia=VACIA[tipo]),
                "pcap", ruta=ruta, captura=tipo,
            ))
        for tipo in ue.desactivadas:
            capturas.append(Definicion(_desactivada(f"ue.{ue.id}.{tipo}", f"UE {ue.id} · {NOMBRE_CAPTURA[tipo]}", "ue", ue.id, tipo, ue.config.name), "pcap", captura=tipo))

    control = r.logs / "nemotel_control.log"
    registros.append(Definicion(
        _fichero("control", "Control de NEMOTEL", "control", "log", control, ausente="Todavía no se ha hecho ninguna acción desde NEMOTEL"),
        "control", ruta=control,
    ))
    # El log del propio portal (portal.py lo escribe con el formato de srsRAN)
    del_portal = ruta_portal(env)
    registros.append(Definicion(
        _fichero("portal", "Portal NEMOTEL", "control", "log", del_portal, ausente="El portal todavía no ha escrito nada"),
        "srsran", ruta=del_portal,
    ))
    return registros, capturas, lista_ues


def ruta_portal(env: dict[str, str] | None = None) -> Path:
    """El log del propio portal: NEMOTEL_PORTAL_LOG, un fichero temporal separado en modo ejemplo (mock),
    o <logs del laboratorio>/nemotel_portal.log si esa carpeta existe y se puede escribir."""
    env = os.environ if env is None else env
    if env.get("NEMOTEL_PORTAL_LOG"):
        return Path(os.path.expanduser(env["NEMOTEL_PORTAL_LOG"]))
    if env.get("NEMOTEL_SOURCE") == "mock":
        return Path(tempfile.gettempdir()) / f"nemotel_portal-mock-{os.getuid()}.log"
    logs = rutas(env).logs
    if logs.is_dir() and os.access(logs, os.W_OK):
        return logs / "nemotel_portal.log"
    return Path(tempfile.gettempdir()) / f"nemotel_portal-{os.getuid()}.log"


def archivo(env: dict[str, str] | None = None) -> Path:
    """Carpeta de las sesiones guardadas (scripts/lab.sh las deja ahí al parar el gNB o todo)."""
    env = os.environ if env is None else env
    if env.get("NEMOTEL_LAB_ARCHIVO"):
        return Path(os.path.expanduser(env["NEMOTEL_LAB_ARCHIVO"]))
    return rutas(env).logs / "old"


def raices(env: dict[str, str] | None = None) -> list[Path]:
    """De dónde se puede leer un fragmento: la carpeta de logs del laboratorio (con las sesiones guardadas) y
    cada registro conocido aunque esté en otra carpeta (el gNB puede escribir en /tmp, por ejemplo)."""
    registros, _capturas, _ues = descubrir(env)
    return [rutas(env).logs, archivo(env), *(d.ruta for d in registros if d.ruta is not None)]
