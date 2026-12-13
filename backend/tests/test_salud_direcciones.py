"""Pruebas de las direcciones IP y puertos de cada componente en Salud (T21).

El equipo se simula (interfaces, docker, ip netns, rutas), así que no hace falta el laboratorio."""

import socket
from collections import namedtuple
from pathlib import Path

import pytest

from app.core.estado import Estado
from app.modules.salud.collectors import direcciones, mock
from app.modules.salud.collectors.direcciones import Comprobador, Direcciones, calcular

RAIZ = Path(__file__).resolve().parents[2]
Snic = namedtuple("Snic", "family address")


class Equipo:
    """Un equipo con el laboratorio en marcha; se puede «estropear» por partes."""

    def __init__(self, core=True, root=True, ruta=True, ogstun=True):
        self.core, self.root, self.ruta, self.ogstun = core, root, ruta, ogstun
        self.llamadas = 0

    def sh(self, orden, timeout=3):
        self.llamadas += 1
        if orden[:2] == ["docker", "inspect"]:
            return "10.53.1.2 " if self.core else None
        if orden[:2] == ["docker", "exec"]:
            return "5: ogstun    inet 10.45.1.1/16 scope global ogstun" if self.ogstun else ""
        if orden[:3] == ["ip", "netns", "exec"]:
            return "7: tun_srsue    inet 10.45.1.2/24 scope global tun_srsue"
        if orden[:3] == ["ip", "route", "show"]:
            return "10.45.0.0/16 via 10.53.1.2 dev br-ocudu" if self.ruta else ""
        return None

    def interfaces(self):
        return {
            "lo": [Snic(socket.AF_INET, "127.0.0.1")],
            "enp0s3": [Snic(socket.AF_INET, "192.168.1.20")],
            "br-ocudu": [Snic(socket.AF_INET, "10.53.1.1")],
            "br-metrics": [Snic(socket.AF_INET, "172.19.1.1")],
        }

    def comprobador(self, grafana=True):
        return Comprobador(sh=self.sh, interfaces=self.interfaces, puerto_abierto=lambda h, p: grafana)


@pytest.fixture(autouse=True)
def sin_variables(monkeypatch):
    for v in ("NEMOTEL_HOST_IP", "NEMOTEL_CORE_IP", "NEMOTEL_UE_GATEWAY", "NEMOTEL_UE_SUBNET", "NEMOTEL_UE_IP",
              "NEMOTEL_UE_NETNS", "NEMOTEL_CORE_CONTAINER", "NEMOTEL_GNB_WS_URL", "NEMOTEL_GRAFANA_URL"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(direcciones.os, "geteuid", lambda: 0)


def por_etiqueta(lista):
    return {d.label: d for d in lista}


def test_con_el_laboratorio_en_marcha_todas_las_direcciones_se_ven():
    t = calcular(gnb_fresco=True, c=Equipo().comprobador())
    gnb, core, ues = por_etiqueta(t["gnb"]), por_etiqueta(t["core"]), por_etiqueta(t["ues"])
    assert (gnb["N2 y N3 (gNB)"].value, gnb["N2 y N3 (gNB)"].detail) == ("10.53.1.1", "interfaz br-ocudu")
    assert gnb["Métricas (WebSocket)"].value == "172.19.1.1:8001"
    assert core["AMF · N2"].value == "10.53.1.2:38412/SCTP" and core["UPF · N3"].value == "10.53.1.2:2152/UDP"
    assert core["UPF · N6 (ogstun)"].value == "10.45.1.1"
    assert ues["UE (tun_srsue)"].value == "10.45.1.2" and ues["UE (tun_srsue)"].detail == "espacio de nombres ue1"
    todas = [d for lista in t.values() for d in lista]
    assert all(d.state is Estado.ok for d in todas)
    # El host enseña sus interfaces (sin la de loopback), ordenadas por IP, y Grafana
    assert [(d.label, d.value) for d in t["host"]] == [
        ("br-ocudu", "10.53.1.1"), ("br-metrics", "172.19.1.1"), ("enp0s3", "192.168.1.20"), ("Grafana", "127.0.0.1:3300"),
    ]


def test_sin_core_sus_direcciones_quedan_sin_datos_y_lo_explican():
    core = por_etiqueta(calcular(True, Equipo(core=False).comprobador())["core"])
    assert all(d.state is Estado.nodata for d in core.values())
    assert "open5gs_5gc no responde" in core["AMF · N2"].detail


def test_lo_que_no_se_puede_comprobar_es_sin_datos_nunca_correcto(monkeypatch):
    monkeypatch.setattr(direcciones.os, "geteuid", lambda: 1000)  # el portal sin sudo
    t = calcular(gnb_fresco=False, c=Equipo(ruta=False).comprobador(grafana=False))
    ues, gnb = por_etiqueta(t["ues"]), por_etiqueta(t["gnb"])
    assert ues["UE (tun_srsue)"].state is Estado.nodata and "sudo" in ues["UE (tun_srsue)"].detail
    assert ues["Ruta a los UEs"].state is Estado.nodata and "ip route replace" in ues["Ruta a los UEs"].detail
    assert gnb["Métricas (WebSocket)"].state is Estado.nodata
    assert por_etiqueta(t["host"])["Grafana"].state is Estado.nodata


def test_las_direcciones_salen_de_nemotel_env(monkeypatch):
    monkeypatch.setenv("NEMOTEL_CORE_IP", "10.60.0.2")
    monkeypatch.setenv("NEMOTEL_GNB_WS_URL", "ws://172.20.0.1:9001")
    t = calcular(True, Equipo().comprobador())
    assert por_etiqueta(t["core"])["AMF · N2"].value == "10.60.0.2:38412/SCTP"
    assert por_etiqueta(t["core"])["AMF · N2"].state is Estado.nodata  # el contenedor tiene otra IP
    assert por_etiqueta(t["gnb"])["Métricas (WebSocket)"].value == "172.20.0.1:9001"


def test_una_url_mal_escrita_en_nemotel_env_no_tumba_salud(monkeypatch):
    monkeypatch.setenv("NEMOTEL_GRAFANA_URL", "http://127.0.0.1:graf")  # .port lanzaría ValueError
    monkeypatch.setenv("NEMOTEL_GNB_WS_URL", "ws://172.19.1.1")  # sin puerto
    t = calcular(True, Equipo().comprobador())
    assert por_etiqueta(t["host"])["Grafana"].value == "127.0.0.1:3300"
    assert por_etiqueta(t["gnb"])["Métricas (WebSocket)"].value == "172.19.1.1:8001"


def test_si_las_direcciones_fallan_salud_sigue_con_sus_tarjetas():
    from tests.fakes_salud import construir, fuentes, tarjeta

    class Rota:
        def leer(self, gnb_fresco):
            raise RuntimeError("docker colgado")

    f = fuentes()
    f.direcciones = Rota()
    assert tarjeta(construir(f), "gnb").addresses is None


def test_mientras_se_recalcula_se_sirve_el_ultimo_valor():
    equipo, reloj = Equipo(), {"t": 0.0}
    d = Direcciones(equipo.comprobador(), reloj=lambda: reloj["t"])
    primero = d.leer(True)
    reloj["t"] = 11
    d._calculando = True  # otro hilo está lanzando las órdenes (docker, ip)
    llamadas = equipo.llamadas
    assert d.leer(True) is primero and equipo.llamadas == llamadas


def test_se_comprueban_como_mucho_cada_diez_segundos():
    equipo, reloj = Equipo(), {"t": 0.0}
    d = Direcciones(equipo.comprobador(), reloj=lambda: reloj["t"])
    d.leer(True)
    llamadas = equipo.llamadas
    reloj["t"] = 5
    d.leer(True)
    assert equipo.llamadas == llamadas
    reloj["t"] = 11
    d.leer(True)
    assert equipo.llamadas > llamadas


def test_las_tarjetas_reales_llevan_sus_direcciones():
    from tests.fakes_salud import construir, fuentes, tarjeta

    f = fuentes()
    f.direcciones = Direcciones(Equipo().comprobador())
    r = construir(f)
    for id_ in ("gnb", "core", "ues", "host"):
        assert tarjeta(r, id_).addresses, id_
    # sin comprobador (como en el resto de pruebas) no hay direcciones y nada más cambia
    assert tarjeta(construir(fuentes()), "gnb").addresses is None


def test_los_datos_de_ejemplo_tienen_las_direcciones_de_la_guia():
    tarjetas = {c.id: c for c in mock.overview().cards}
    assert por_etiqueta(tarjetas["core"].addresses)["AMF · N2"].value == "10.53.1.2:38412/SCTP"
    assert por_etiqueta(tarjetas["ues"].addresses)["UE (tun_srsue)"].value == "10.45.1.2"


def test_la_tarjeta_pinta_las_direcciones():
    cards = (RAIZ / "frontend" / "js" / "modules" / "salud" / "cards.js").read_text(encoding="utf-8")
    assert "card.addresses" in cards and "addressList(" in cards
