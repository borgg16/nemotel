"""Direcciones IP y puertos de cada componente (T21), para las tarjetas de Salud.

Lo esperado sale de la configuración (las variables NEMOTEL_* de nemotel.env, con los valores de la
guía del laboratorio por defecto) y cada dirección se comprueba en vivo:

    gNB    10.53.1.1 (N2 y N3 hacia el core)     ¿la tiene alguna interfaz del equipo?
           172.19.1.1:8001 (métricas, WebSocket)  ¿llegan mensajes del gNB?
    Core   10.53.1.2: AMF N2 38412/SCTP, UPF N3 2152/UDP   ¿es la IP del contenedor del core?
           10.45.1.1 (ogstun, N6)                  ¿la tiene ogstun dentro del contenedor?
    UEs    10.45.1.2 (tun_srsue, espacio ue1)      ¿la tiene tun_srsue? (hace falta el portal con sudo)
           10.45.0.0/16 vía 10.53.1.2              ¿está la ruta del equipo a los UEs?
    Host   sus interfaces con IPv4 y Grafana 127.0.0.1:3300 (¿responde?)

Lo que no se puede comprobar queda «sin datos», nunca «correcto». Como hay que lanzar docker e ip,
el resultado se guarda unos segundos (la pantalla pregunta cada segundo).
"""

import ipaddress
import os
import re
import socket
import subprocess
import threading
import time
from dataclasses import dataclass
from urllib.parse import urlparse

import psutil

from ..schemas import Direccion, Estado

TTL_S = 10.0


def _env(nombre: str, defecto: str) -> str:
    return os.getenv(nombre) or defecto


def _sh(orden: list[str], timeout: float = 3) -> str | None:
    """Salida de una orden, o None si falla (no existe, sin permiso, tiempo agotado)."""
    try:
        r = subprocess.run(orden, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def _ipv4(texto: str | None) -> set[str]:
    return set(re.findall(r"inet (\d+\.\d+\.\d+\.\d+)", texto or ""))


def _puerto(url, defecto: int) -> int:
    """El puerto de una URL ya separada, o el de siempre si no lo lleva o está mal escrito (urlparse lanza
    ValueError al leer .port de «http://127.0.0.1:graf»): una errata en nemotel.env no tumba Salud."""
    try:
        return url.port or defecto
    except ValueError:
        return defecto


def _puerto_abierto(host: str, puerto: int) -> bool:
    try:
        with socket.create_connection((host, puerto), timeout=0.5):
            return True
    except OSError:
        return False


class Comprobador:
    """Mira el equipo (interfaces, contenedor del core, espacio de nombres del UE, rutas). Cada
    comprobación se puede sustituir en las pruebas."""

    def __init__(self, sh=_sh, interfaces=psutil.net_if_addrs, puerto_abierto=_puerto_abierto):
        self.sh = sh
        self.interfaces = interfaces
        self.puerto_abierto = puerto_abierto

    def ips_del_equipo(self) -> dict[str, str]:
        """IPv4 → interfaz."""
        salida = {}
        for nombre, direcciones in self.interfaces().items():
            for d in direcciones:
                if d.family == socket.AF_INET:
                    salida[d.address] = nombre
        return salida

    def ips_del_contenedor(self, contenedor: str) -> set[str]:
        formato = "{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}"
        salida = self.sh(["docker", "inspect", "-f", formato, contenedor])
        return set(salida.split()) if salida else set()

    def ips_de_interfaz_en_contenedor(self, contenedor: str, interfaz: str) -> set[str]:
        return _ipv4(self.sh(["docker", "exec", contenedor, "ip", "-4", "-o", "addr", "show", interfaz]))

    def ips_en_netns(self, netns: str, interfaz: str) -> set[str] | None:
        """None si no se puede mirar (hace falta root)."""
        if os.geteuid() != 0:
            return None
        return _ipv4(self.sh(["ip", "netns", "exec", netns, "ip", "-4", "-o", "addr", "show", interfaz]))

    def hay_ruta(self, subred: str, via: str) -> bool | None:
        salida = self.sh(["ip", "route", "show", subred])
        return None if salida is None else via in salida


def _d(etiqueta, valor, estado, detalle=None) -> Direccion:
    return Direccion(label=etiqueta, value=valor, state=estado, detail=detalle)


def _ok(condicion: bool | None) -> Estado:
    return Estado.nodata if condicion is None else (Estado.ok if condicion else Estado.nodata)


@dataclass(frozen=True)
class _Plan:
    """Las direcciones que debería tener el laboratorio, según nemotel.env."""

    host_ip: str
    core_ip: str
    ogstun: str
    subred: str
    ue_ip: str
    netns: str
    contenedor: str
    ws: object
    grafana: object

    @classmethod
    def del_entorno(cls, contenedor: str | None) -> "_Plan":
        return cls(
            host_ip=_env("NEMOTEL_HOST_IP", "10.53.1.1"),
            core_ip=_env("NEMOTEL_CORE_IP", "10.53.1.2"),
            ogstun=_env("NEMOTEL_UE_GATEWAY", "10.45.1.1"),
            subred=_env("NEMOTEL_UE_SUBNET", "10.45.0.0/16"),
            ue_ip=_env("NEMOTEL_UE_IP", "10.45.1.2"),
            netns=_env("NEMOTEL_UE_NETNS", "ue1"),
            contenedor=contenedor or _env("NEMOTEL_CORE_CONTAINER", "open5gs_5gc"),
            ws=urlparse(_env("NEMOTEL_GNB_WS_URL", "ws://172.19.1.1:8001")),
            grafana=urlparse(_env("NEMOTEL_GRAFANA_URL", "http://127.0.0.1:3300")),
        )

    @property
    def ws_puerto(self) -> int:
        return _puerto(self.ws, 8001)

    @property
    def grafana_puerto(self) -> int:
        return _puerto(self.grafana, 3300)


@dataclass(frozen=True)
class _Visto:
    """Lo que se ha comprobado en el equipo (None: no se pudo comprobar)."""

    equipo: dict[str, str]
    del_core: set[str] | None
    ogstun_ips: set[str]
    ue_ips: set[str] | None
    ruta: bool | None
    grafana_ok: bool


def _comprobar(c: "Comprobador", plan: _Plan) -> _Visto:
    """Comprueba el equipo. Mismo orden de siempre: equipo, contenedor, ogstun, UE, ruta y Grafana."""
    equipo = c.ips_del_equipo()
    del_core = c.ips_del_contenedor(plan.contenedor)
    return _Visto(
        equipo=equipo,
        del_core=del_core,
        ogstun_ips=c.ips_de_interfaz_en_contenedor(plan.contenedor, "ogstun") if del_core else set(),
        ue_ips=c.ips_en_netns(plan.netns, "tun_srsue"),
        ruta=c.hay_ruta(plan.subred, plan.core_ip),
        grafana_ok=c.puerto_abierto(plan.grafana.hostname or "127.0.0.1", plan.grafana_puerto),
    )


def _tarjeta_gnb(p: _Plan, v: _Visto, gnb_fresco: bool) -> list[Direccion]:
    en_equipo = f"interfaz {v.equipo[p.host_ip]}" if p.host_ip in v.equipo else "ninguna interfaz del equipo la tiene"
    return [
        _d("N2 y N3 (gNB)", p.host_ip, _ok(p.host_ip in v.equipo), en_equipo),
        _d("Métricas (WebSocket)", f"{p.ws.hostname}:{p.ws_puerto}", _ok(gnb_fresco),
           "llegan mensajes del gNB" if gnb_fresco else "sin mensajes recientes del gNB"),
    ]


def _tarjeta_core(p: _Plan, v: _Visto) -> list[Direccion]:
    core_ok = p.core_ip in v.del_core if v.del_core else None
    sin_core = f"el contenedor {p.contenedor} no responde (¿parado o sin permiso para docker?)"
    ogstun_visto = p.ogstun in v.ogstun_ips
    return [
        _d("AMF · N2", f"{p.core_ip}:38412/SCTP", _ok(core_ok), p.contenedor if core_ok else sin_core),
        _d("UPF · N3", f"{p.core_ip}:2152/UDP", _ok(core_ok), "GTP-U" if core_ok else sin_core),
        _d("UPF · N6 (ogstun)", p.ogstun, _ok(ogstun_visto if v.del_core else None),
           "puerta de enlace de los UEs" if ogstun_visto else "no se ve ogstun en el contenedor"),
    ]


def _detalle_ue(p: _Plan, ue_ips: set[str] | None) -> str:
    if ue_ips is None:
        return "visible con el portal en sudo"
    return f"espacio de nombres {p.netns}" if p.ue_ip in ue_ips else f"tun_srsue no tiene {p.ue_ip}"


def _tarjeta_ues(p: _Plan, v: _Visto) -> list[Direccion]:
    ue_ok = None if v.ue_ips is None else p.ue_ip in v.ue_ips
    return [
        _d("UE (tun_srsue)", p.ue_ip, _ok(ue_ok), _detalle_ue(p, v.ue_ips)),
        _d("Ruta a los UEs", f"{p.subred} vía {p.core_ip}", _ok(v.ruta),
           "en la tabla de rutas del equipo" if v.ruta else f"falta: ip route replace {p.subred} via {p.core_ip}"),
    ]


def _tarjeta_host(p: _Plan, v: _Visto) -> list[Direccion]:
    propias = sorted(
        ((ip, nombre) for ip, nombre in v.equipo.items() if not ipaddress.ip_address(ip).is_loopback),
        key=lambda x: ipaddress.ip_address(x[0]),
    )
    return [_d(nombre, ip, Estado.ok) for ip, nombre in propias] + [
        _d("Grafana", f"{p.grafana.hostname}:{p.grafana_puerto}", _ok(v.grafana_ok),
           "responde" if v.grafana_ok else "no responde")
    ]


def calcular(gnb_fresco: bool, c: Comprobador | None = None, contenedor: str | None = None) -> dict[str, list[Direccion]]:
    """Direcciones por tarjeta (gnb, core, ues, host), cada una con su estado comprobado."""
    plan = _Plan.del_entorno(contenedor)
    visto = _comprobar(c or Comprobador(), plan)
    return {
        "gnb": _tarjeta_gnb(plan, visto, gnb_fresco),
        "core": _tarjeta_core(plan, visto),
        "ues": _tarjeta_ues(plan, visto),
        "host": _tarjeta_host(plan, visto),
    }


class Direcciones:
    """calcular() con memoria de TTL_S segundos.

    calcular() lanza órdenes (docker, ip) de hasta 3 s cada una: no se hace con el cerrojo cogido. Mientras un
    hilo recalcula, los demás reciben el último valor en vez de esperar (si docker se cuelga, Salud sigue
    respondiendo con las direcciones de la lectura anterior).
    """

    def __init__(self, comprobador: Comprobador | None = None, reloj=time.monotonic):
        self._c = comprobador or Comprobador()
        self._reloj = reloj
        self._cerrojo = threading.Lock()
        self._valor: tuple[float, bool, dict] | None = None
        self._calculando = False

    def leer(self, gnb_fresco: bool) -> dict[str, list[Direccion]]:
        with self._cerrojo:
            ahora = self._reloj()
            anterior = self._valor
            if anterior and ahora - anterior[0] < TTL_S and anterior[1] == gnb_fresco:
                return anterior[2]
            if anterior and self._calculando:
                return anterior[2]
            self._calculando = True
        try:
            valor = calcular(gnb_fresco, self._c)
        finally:
            with self._cerrojo:
                self._calculando = False
        with self._cerrojo:
            self._valor = (ahora, gnb_fresco, valor)
        return valor


def ejemplo() -> dict[str, list[Direccion]]:
    """Las direcciones de la guía del laboratorio, para los datos de ejemplo."""
    ok = Estado.ok
    return {
        "gnb": [_d("N2 y N3 (gNB)", "10.53.1.1", ok, "interfaz br-ocudu"),
                _d("Métricas (WebSocket)", "172.19.1.1:8001", ok, "llegan mensajes del gNB")],
        "core": [_d("AMF · N2", "10.53.1.2:38412/SCTP", ok, "open5gs_5gc"),
                 _d("UPF · N3", "10.53.1.2:2152/UDP", ok, "GTP-U"),
                 _d("UPF · N6 (ogstun)", "10.45.1.1", ok, "puerta de enlace de los UEs")],
        "ues": [_d("UE (tun_srsue)", "10.45.1.2", ok, "espacio de nombres ue1"),
                _d("Ruta a los UEs", "10.45.0.0/16 vía 10.53.1.2", ok, "en la tabla de rutas del equipo")],
        "host": [_d("enp0s3", "192.168.1.20", ok), _d("br-ocudu", "10.53.1.1", ok),
                 _d("br-metrics", "172.19.1.1", ok), _d("Grafana", "127.0.0.1:3300", ok, "responde")],
    }

