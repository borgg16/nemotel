"""Descubre los UEs del laboratorio: cada configuración de srsue es uno (mismo criterio que scripts/lab.sh).

Un UE se identifica por el `netns` de la sección [gw] de su configuración (ue1, ue2…): cada UE necesita el suyo.
Las configuraciones se buscan en NEMOTEL_UE_CONFIGS (un patrón) o, por defecto, en <laboratorio>/Config/ue_zmq*.conf.
"""

import glob
import os
import re
from dataclasses import dataclass
from pathlib import Path

ID_VALIDO = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass(frozen=True)
class UE:
    id: str
    config: Path
    imsi: str | None


def _primera_ruta(*rutas: Path) -> Path:
    return next((r for r in rutas if r.is_dir()), rutas[0])


def patron_de_configuraciones(env: dict[str, str] | None = None) -> str:
    env = os.environ if env is None else env
    if env.get("NEMOTEL_UE_CONFIGS"):
        return os.path.expanduser(env["NEMOTEL_UE_CONFIGS"])
    casa = Path(env.get("HOME") or Path.home())
    lab = Path(env["NEMOTEL_LAB_DIR"]) if env.get("NEMOTEL_LAB_DIR") else _primera_ruta(casa / "arm", casa)
    config = Path(env["NEMOTEL_LAB_CONFIG"]) if env.get("NEMOTEL_LAB_CONFIG") else lab / "Config"
    return str(config / "ue_zmq*.conf")


def _valor(texto: str, clave: str) -> str | None:
    """El valor completo (hasta el primer espacio). Se valida después: un valor raro no se recorta."""
    m = re.search(rf"^\s*{clave}\s*=\s*(\S+)", texto, re.MULTILINE)
    return m.group(1) if m else None


def descubrir(env: dict[str, str] | None = None) -> list[UE]:
    """Los UEs que hay, por orden de nombre de fichero. Se ignora una configuración sin netns o con uno repetido."""
    ues: list[UE] = []
    vistos: set[str] = set()
    for ruta in sorted(glob.glob(patron_de_configuraciones(env))):
        try:
            texto = Path(ruta).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        netns = _valor(texto, "netns")
        if not netns or netns in vistos or not ID_VALIDO.match(netns):
            continue
        vistos.add(netns)
        ues.append(UE(id=netns, config=Path(ruta), imsi=_valor(texto, "imsi")))
    return ues
