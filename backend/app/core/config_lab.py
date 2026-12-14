"""Lectura compartida de ficheros de configuración del laboratorio (ue_zmq*.conf y gnb_zmq.yaml).

Única fuente de verdad (DRY + SRP) para extraer IMSI, APN/DNN, netns y ficheros de log sin repetir
expresiones regulares entre módulos.
"""

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

_IMSI = re.compile(r"^\s*imsi\s*=\s*(\d{6,15})\s*$", re.MULTILINE)
_APN = re.compile(r"^\s*apn\s*=\s*(\S+)\s*$", re.MULTILINE)
_NETNS = re.compile(r"^\s*netns\s*=\s*([A-Za-z0-9_.-]+)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class DatosUEConf:
    imsi: str | None = None
    dnn: str | None = None
    netns: str | None = None
    log_filename: str | None = None


def candidatas_carpeta_lab(casa: Path) -> list[Path]:
    """Carpetas habituales del laboratorio en Linux (~/ARM, ~/arm o la carpeta personal)."""
    return [casa / "ARM", casa / "arm", casa]


def filename_log_ue(texto: str) -> str:
    """El `filename` de la sección [log] de ue_zmq.conf (cadena vacía si no se declara)."""
    seccion = None
    for linea in texto.splitlines():
        limpia = linea.split("#", 1)[0].strip()
        if limpia.startswith("[") and limpia.endswith("]"):
            seccion = limpia[1:-1].strip().lower()
            continue
        m = re.match(r"filename\s*=\s*(\S+)$", limpia)
        if m and seccion in (None, "log"):
            return m.group(1)
    return ""


def leer_ue_conf(ruta: Path) -> DatosUEConf | None:
    """Extrae IMSI, DNN, netns y filename de log de un fichero ue_zmq*.conf (None si no se puede leer)."""
    try:
        texto = Path(ruta).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    sin_comentarios = "\n".join(l.split("#", 1)[0] for l in texto.splitlines())
    imsi = m.group(1) if (m := _IMSI.search(sin_comentarios)) else None
    dnn = m.group(1) if (m := _APN.search(sin_comentarios)) else None
    netns = m.group(1) if (m := _NETNS.search(sin_comentarios)) else None
    return DatosUEConf(imsi=imsi, dnn=dnn, netns=netns, log_filename=filename_log_ue(texto))


def filename_log_gnb(ruta: Path) -> str | None:
    """El `filename` de la sección `log:` de gnb_zmq.yaml (None si no se puede leer, '' si no hay)."""
    try:
        datos = yaml.safe_load(Path(ruta).read_text(encoding="utf-8", errors="replace"))
    except (OSError, yaml.YAMLError):
        return None
    log = datos.get("log") if isinstance(datos, dict) else None
    valor = log.get("filename") if isinstance(log, dict) else None
    return str(valor) if valor else ""
