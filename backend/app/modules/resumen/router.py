"""Módulo Resumen. Rutas bajo /api/resumen.

    GET /direcciones   el plan de direcciones e interfaces del laboratorio (N2, N3, N6, ZMQ y métricas)

Lo demás que enseña la pestaña Resumen (qué está en marcha, la última conexión del UE y los avisos) lo pide
la pantalla a los otros módulos (/api/laboratorio, /api/seguridad_ue, /api/logs): aquí no se repite nada.

Las direcciones salen de nemotel.env (las variables NEMOTEL_* de la guía, con sus valores por defecto) y de
las configuraciones del gNB (gnb_zmq.yaml) y de cada UE (ue_zmq*.conf): los puertos ZMQ y el espacio de red.
"""

import configparser
import glob
import os
import re
from pathlib import Path

import yaml
from fastapi import APIRouter

from ...core.rutas import carpeta_config
from .schemas import Direcciones, Interfaz, Nodo

router = APIRouter()
PUERTO = re.compile(r"(tx|rx)_port=tcp://([\d.]+|\*|localhost):(\d+)")


def _zmq(device_args: str) -> dict[str, str]:
    return {m.group(1): f"{m.group(2)}:{m.group(3)}" for m in PUERTO.finditer(device_args or "")}


def _gnb(ruta: Path) -> tuple[dict[str, str], str | None]:
    """Puertos ZMQ y dirección de métricas del gNB, de su configuración."""
    try:
        cfg = yaml.safe_load(ruta.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {}, None
    if not isinstance(cfg, dict):
        return {}, None
    ru = cfg.get("ru_sdr") if isinstance(cfg.get("ru_sdr"), dict) else {}
    metricas = cfg.get("remote_control") if isinstance(cfg.get("remote_control"), dict) else {}
    ws = f"{metricas.get('bind_addr')}:{metricas.get('port')}" if metricas.get("bind_addr") and metricas.get("port") else None
    return _zmq(str(ru.get("device_args", ""))), ws


def _ues(patron: str) -> list[dict]:
    resultado = []
    for ruta in sorted(glob.glob(patron)):
        cp = configparser.ConfigParser(inline_comment_prefixes=("#", ";"), strict=False, interpolation=None)
        try:
            cp.read_string(Path(ruta).read_text(encoding="utf-8", errors="replace"))
        except (OSError, configparser.Error):
            continue
        netns = cp.get("gw", "netns", fallback="").strip()
        if not netns:
            continue
        resultado.append({
            "netns": netns,
            "dev": cp.get("gw", "ip_devname", fallback="tun_srsue").strip(),
            "imsi": cp.get("usim", "imsi", fallback=None),
            "zmq": _zmq(cp.get("rf", "device_args", fallback="")),
            "ruta": ruta,
        })
    return resultado


@router.get("/direcciones", response_model=Direcciones)
def direcciones() -> Direcciones:
    env = os.environ
    host, core = env.get("NEMOTEL_HOST_IP", "10.53.1.1"), env.get("NEMOTEL_CORE_IP", "10.53.1.2")
    ogstun, subred = env.get("NEMOTEL_UE_GATEWAY", "10.45.1.1"), env.get("NEMOTEL_UE_SUBNET", "10.45.0.0/16")
    metricas = env.get("NEMOTEL_METRICS_IP", "172.19.1.1")
    ws_url = env.get("NEMOTEL_GNB_WS_URL", f"ws://{metricas}:8001")
    config = carpeta_config()
    gnb_conf = Path(env["NEMOTEL_GNB_CONFIG"]) if env.get("NEMOTEL_GNB_CONFIG") else config / "gnb_zmq.yaml"
    zmq_gnb, ws_conf = _gnb(gnb_conf)
    patron = os.path.expanduser(env["NEMOTEL_UE_CONFIGS"]) if env.get("NEMOTEL_UE_CONFIGS") else str(config / "ue_zmq*.conf")
    ues = _ues(patron)

    nodos = [
        Nodo(id="host", nombre="Equipo · gNB (OCUDU)", ip=host, detalle="Puente del core en el equipo; el gNB habla N2 y N3 desde aquí"),
        Nodo(id="amf", nombre="AMF (Open5GS)", ip=core, detalle=f"Contenedor {env.get('NEMOTEL_CORE_CONTAINER', 'open5gs_5gc')}"),
        Nodo(id="upf", nombre="UPF (Open5GS)", ip=core, detalle="Mismo contenedor que el AMF"),
        Nodo(id="ogstun", nombre="ogstun (N6)", ip=ogstun, detalle=f"Pasarela de los UEs ({subred}), dentro del contenedor"),
        Nodo(id="metricas", nombre="Métricas del gNB (WebSocket)", ip=ws_url.removeprefix("ws://"), detalle="Lo leen NEMOTEL y Telegraf"),
        Nodo(id="grafana", nombre="Grafana", ip="127.0.0.1:3300"),
    ]
    for u in ues:
        nodos.append(Nodo(id=f"ue.{u['netns']}", nombre=f"UE {u['netns']} (srsUE)", ip=None,
                          detalle=f"{u['dev']} en el espacio de red {u['netns']}" + (f" · IMSI {u['imsi']}" if u["imsi"] else "")))

    interfaces = [
        Interfaz(id="n2", nombre="N2 (NGAP)", desde="host", hasta="amf", protocolo="SCTP", puerto=f"{core}:38412"),
        Interfaz(id="n3", nombre="N3 (plano de usuario)", desde="host", hasta="upf", protocolo="GTP-U/UDP", puerto=f"{core}:2152"),
        Interfaz(id="n6", nombre="N6 (salida de los UEs)", desde="upf", hasta="ogstun", protocolo="IP", puerto=ogstun),
        Interfaz(id="metricas", nombre="Métricas", desde="host", hasta="metricas", protocolo="WebSocket", puerto=ws_conf or ws_url.removeprefix("ws://")),
    ]
    for u in ues:
        # gNB tx → UE rx (bajada); UE tx → gNB rx (subida)
        interfaces.append(Interfaz(id=f"zmq_dl.{u['netns']}", nombre="ZMQ bajada (radio virtual)", desde="host", hasta=f"ue.{u['netns']}",
                                   protocolo="ZMQ/TCP", puerto=zmq_gnb.get("tx") or u["zmq"].get("rx")))
        interfaces.append(Interfaz(id=f"zmq_ul.{u['netns']}", nombre="ZMQ subida (radio virtual)", desde=f"ue.{u['netns']}", hasta="host",
                                   protocolo="ZMQ/TCP", puerto=u["zmq"].get("tx") or zmq_gnb.get("rx")))
    fuentes = [str(gnb_conf), *(u["ruta"] for u in ues), env.get("NEMOTEL_ENV_FILE") or "valores por defecto (sin nemotel.env)"]
    return Direcciones(nodos=nodos, interfaces=interfaces, fuentes=fuentes)
