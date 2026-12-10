"""Módulo Resumen: el plan de direcciones e interfaces sale de nemotel.env y de las configuraciones."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _lab(tmp_path, monkeypatch):
    config = tmp_path / "Config"
    config.mkdir()
    (config / "gnb_zmq.yaml").write_text(
        "ru_sdr:\n  device_driver: zmq\n  device_args: tx_port=tcp://127.0.0.1:2000,rx_port=tcp://127.0.0.1:2001,base_srate=23.04e6\n"
        "remote_control:\n  enabled: true\n  bind_addr: 172.19.1.1\n  port: 8001\n",
        encoding="utf-8",
    )
    (config / "ue_zmq.conf").write_text(
        "[rf]\ndevice_args = tx_port=tcp://127.0.0.1:2001,rx_port=tcp://127.0.0.1:2000,base_srate=23.04e6\n"
        "[usim]\nimsi = 001010123456780\n[gw]\nnetns = ue1\nip_devname = tun_srsue\n",
        encoding="utf-8",
    )
    for v in ("NEMOTEL_GNB_CONFIG", "NEMOTEL_UE_CONFIGS", "NEMOTEL_HOST_IP", "NEMOTEL_CORE_IP"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("NEMOTEL_LAB_CONFIG", str(config))


def test_el_plan_de_direcciones_de_la_guia(tmp_path, monkeypatch):
    _lab(tmp_path, monkeypatch)
    d = client.get("/api/resumen/direcciones").json()
    nodos = {n["id"]: n for n in d["nodos"]}
    assert nodos["host"]["ip"] == "10.53.1.1" and nodos["amf"]["ip"] == "10.53.1.2" and nodos["ogstun"]["ip"] == "10.45.1.1"
    assert "IMSI 001010123456780" in nodos["ue.ue1"]["detalle"]
    interfaces = {i["id"]: i for i in d["interfaces"]}
    assert interfaces["n2"]["protocolo"] == "SCTP" and interfaces["n2"]["puerto"] == "10.53.1.2:38412"
    assert interfaces["n3"]["puerto"] == "10.53.1.2:2152"
    assert interfaces["zmq_dl.ue1"]["puerto"] == "127.0.0.1:2000" and interfaces["zmq_ul.ue1"]["puerto"] == "127.0.0.1:2001"
    assert interfaces["metricas"]["puerto"] == "172.19.1.1:8001"


def test_las_direcciones_de_una_maquina_virtual_salen_de_nemotel_env(tmp_path, monkeypatch):
    _lab(tmp_path, monkeypatch)
    monkeypatch.setenv("NEMOTEL_CORE_IP", "10.99.0.2")
    d = client.get("/api/resumen/direcciones").json()
    assert {i["id"]: i["puerto"] for i in d["interfaces"]}["n2"] == "10.99.0.2:38412"


def test_sin_configuraciones_no_falla(tmp_path, monkeypatch):
    monkeypatch.setenv("NEMOTEL_LAB_CONFIG", str(tmp_path / "no-existe"))
    monkeypatch.delenv("NEMOTEL_GNB_CONFIG", raising=False)
    monkeypatch.delenv("NEMOTEL_UE_CONFIGS", raising=False)
    r = client.get("/api/resumen/direcciones")
    assert r.status_code == 200 and not any(n["id"].startswith("ue.") for n in r.json()["nodos"])
