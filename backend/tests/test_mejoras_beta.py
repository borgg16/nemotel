"""Pruebas de regresión de las mejoras tras la campaña de 50 usuarios de prueba."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.estado import Estado
from app.main import app
from app.modules.logs import fuentes as logs_fuentes
from app.modules.logs.sesiones import es_problema
from app.modules.salud.collectors import mock as salud_mock
from app.modules.salud.collectors.prometheus import Prometheus
from app.modules.seguridad_ue import ajustes as su_ajustes
from app.modules.seguridad_ue.collectors import registros_ue
from app.modules.seguridad_ue.collectors.gnb_ues import TraficoUE
from app.modules.seguridad_ue.collectors.real import FuenteReal
from app.modules.seguridad_ue.historial import Historial

client = TestClient(app, base_url="http://127.0.0.1")


def test_favicon_no_devuelve_404():
    r = client.get("/favicon.ico")
    assert r.status_code in (200, 204)


def test_mapa_escenario_no_expone_ruta_absoluta_del_equipo():
    r = client.get("/api/mapa/escenario")
    assert r.status_code == 200
    fichero = r.json().get("fichero") or ""
    assert "/" not in fichero and fichero.endswith(".yaml")


def test_logs_acepta_alias_fuente_ue_y_devuelve_etag_304(monkeypatch):
    monkeypatch.setenv("NEMOTEL_SOURCE", "mock")
    r1 = client.get("/api/logs/eventos", params={"fuentes": "ue"})
    assert r1.status_code == 200
    etag = r1.headers.get("etag")
    assert etag
    r2 = client.get("/api/logs/eventos", params={"fuentes": "ue"}, headers={"If-None-Match": etag})
    assert r2.status_code == 304


def test_sesiones_es_problema_no_marca_lineas_info_de_telemetria():
    assert not es_problema("2026-12-14T10:00:00.000 [MAC    ] [I] bler_error=0 harq_fail=0 sr_timeout=10")
    assert es_problema("2026-12-14T10:00:00.000 [NAS5G  ] [I] Received Registration Reject")
    assert es_problema("2026-12-14T10:00:00.000 [NGAP   ] [W] Failed to establish N2")
    assert es_problema("2026-12-14T10:00:00.000 [CORE   ] [E] Invalid packet")


def test_ruta_portal_separa_mock_del_laboratorio_real(tmp_path):
    logs = tmp_path / "arm" / "Logs"
    logs.mkdir(parents=True)
    ruta_mock = logs_fuentes.ruta_portal({"HOME": str(tmp_path), "NEMOTEL_SOURCE": "mock"})
    ruta_real = logs_fuentes.ruta_portal({"HOME": str(tmp_path), "NEMOTEL_SOURCE": "real"})
    assert ruta_mock != ruta_real
    assert "mock" in ruta_mock.name
    assert ruta_real == logs / "nemotel_portal.log"


def test_salud_mock_refleja_la_ventana_elegida():
    o24 = salud_mock.overview(ventana="24h")
    assert all("(24 h)" in c.trend.title for c in o24.cards if c.trend)


def test_prometheus_serie_reintenta_con_paso_fino_en_24h():
    llamadas = []

    class Resp:
        def __init__(self, values):
            self._v = values

        def raise_for_status(self):
            pass

        def json(self):
            return {"status": "success", "data": {"result": [{"values": self._v}] if self._v else []}}

    class ClienteFalso:
        def get(self, _url, params):
            llamadas.append(params["step"])
            if params["step"] > 60:
                return Resp([[1000.0, "42.0"]])  # solo 1 punto en paso de 48 min
            return Resp([[970.0, "41.0"], [1000.0, "42.0"]])

    prom = Prometheus("http://prom", cliente=ClienteFalso(), reloj=lambda: 1000.0)
    puntos = prom.serie("up", minutos=1440)
    assert len(puntos) == 2 and len(llamadas) == 2 and llamadas[1] == 30


def test_seguridad_ue_recupera_imsi_e_ip_cuando_ue_log_supera_2mb(tmp_path):
    ahora = datetime(2026, 12, 14, 12, 0, 0, tzinfo=timezone.utc)
    ue_conf = tmp_path / "ue_zmq.conf"
    ue_conf.write_text("[usim]\nimsi = 001010123456780\n[nas]\napn = internet\n[gw]\nnetns = ue1\n", encoding="utf-8")
    ue_log = tmp_path / "ue.log"
    inicio = [
        "2026-12-14T11:00:00.000000 [NAS5G  ] [I] Sending Registration Request",
        "2026-12-14T11:00:01.000000 [RRC-NR ] [I] Random Access Complete. c-rnti=0x4601, ta=0",
        "2026-12-14T11:00:01.100000 [RRC-NR ] [I] RRC Connected",
        "2026-12-14T11:00:01.500000 [NAS5G  ] [I] PDU Session Establishment successful. IP: 10.45.1.2",
    ]
    relleno = "2026-12-14T11:59:00.000000 [PHY1-NR] [I] " + ("x" * 160)
    ue_log.write_text("\n".join(inicio + [relleno] * 15_000) + "\n", encoding="utf-8")

    class ColectorUno:
        def ues(self):
            return [TraficoUE(rnti="0x4601", ul_mbps=0.1, dl_mbps=0.2, serie_ul=[])]

        def conectado(self):
            return True

        def edad(self):
            return 0.5

    aj = su_ajustes.AjustesSeguridad(
        gnb_config=tmp_path / "gnb.yaml", ue_config=ue_conf, logs=tmp_path,
        ocudu_docker=tmp_path, db=tmp_path / "h.db", ue_log_env=str(ue_log),
    )
    real = FuenteReal(aj, ColectorUno(), Historial(None))
    [obs] = real.observaciones(ahora)
    assert obs.imsi == "001010123456780"
    assert obs.ip == "10.45.1.2"
    assert obs.dnn == "internet"
    assert obs.rnti == "0x4601"


def test_evidencias_de_registros_ue_usan_fuente_ue_ue1(tmp_path):
    ahora = datetime(2026, 12, 14, 12, 0, 0, tzinfo=timezone.utc)
    ts = (ahora - timedelta(seconds=10)).replace(tzinfo=None).isoformat(timespec="microseconds")
    lineas = registros_ue.Lineas([f"{ts} [NAS5G  ] [I] Sending Registration Request"], ruta=tmp_path / "ue.log")
    rec = registros_ue.contar(lineas, ahora, fuente="ue.ue1")
    assert rec.evidencias_intentos and rec.evidencias_intentos[0].fuente == "ue.ue1"


def test_ajustes_ocudu_es_aviso_si_el_core_ya_esta_en_marcha(monkeypatch, tmp_path):
    monkeypatch.setattr(su_ajustes, "_core_en_marcha", lambda _c: True)
    aj = su_ajustes.AjustesSeguridad(ocudu_docker=tmp_path / "no-existe")
    fila = su_ajustes._fila_ocudu(aj)
    assert fila["estado"] is Estado.warning
    assert "ya está en marcha" in fila["mensaje"]


def test_descarga_de_sesion_guardada_bloquea_traversal(tmp_path, monkeypatch):
    old = tmp_path / "old" / "2026-12-10_183012"
    old.mkdir(parents=True)
    (old / "ue_ue1.log").write_text("hola\n", encoding="utf-8")
    monkeypatch.setenv("NEMOTEL_LAB_ARCHIVO", str(tmp_path / "old"))
    r = client.get("/api/logs/sesiones/2026-12-10_183012/ue_ue1.log/descargar")
    assert r.status_code == 200 and r.text == "hola\n"
    assert client.get("/api/logs/sesiones/2026-12-10_183012/..%2Fetc%2Fpasswd/descargar").status_code == 404
