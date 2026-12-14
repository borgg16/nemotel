"""Cambios de configuración desde el asistente (app/modules/asistente/configuracion.py).

Los ficheros son fragmentos de los ejemplos de OCUDU/srsRAN (gnb_zmq.yaml y ue_zmq.conf)."""

import json

import pytest

from app.modules.asistente import configuracion as cfg

GNB = """\
# Ejemplo de OCUDU con ZMQ
cu_cp:
  amf:
    addr: 10.53.1.2                 # The address or hostname of the AMF.
    port: 38412
    inactivity_timer: 5             # (anidada: no es la de cu_cp)
  inactivity_timer: 7200            # Sets the UE/PDU Session/DRB inactivity timer to 7200 seconds.

ru_sdr:
  device_driver: zmq                # The RF driver name.
  tx_gain: 0                        # Transmit gain of the RF.
  rx_gain: 0                        # Receive gain of the RF.

log:
  filename: /tmp/gnb.log            # Path of the log file.
  all_level: info                   # Logging level applied to all layers.

pcap:
  mac_enable: false                 # Set to true to enable MAC-layer PCAPs.
"""

UE = """\
# Example config for srsUE with ZMQ-based RF driver.

[rf]
freq_offset = 0
tx_gain = 50
rx_gain = 40

[pcap]
enable = nas,mac_nr
mac_nr_filename = /home/vega/Logs/ue_mac_nr.pcap

[log]
all_level = info
filename = /home/vega/Logs/ue.log

[gw]
netns = ue1
"""


CORE = """\
MONGODB_IP=127.0.0.1
OPEN5GS_IP=10.53.1.2
DEBUG=false
SUBSCRIBER_DB=001010123456780,00112233445566778899aabbccddeeff,opc,63bfa50ee6523365ff14c1f45f88737d,8000,9,10.45.1.2
NETWORK_NAME_FULL=OCUDU
MCC=001

# Timezone - this setting will also be conveyed by Open5GS towards UE; comment for UTC
TZ=Europe/Madrid
"""


@pytest.fixture()
def lab(tmp_path, monkeypatch):
    config = tmp_path / "Config"
    config.mkdir()
    (config / "gnb_zmq.yaml").write_text(GNB, encoding="utf-8")
    (config / "ue_zmq.conf").write_text(UE, encoding="utf-8")
    (tmp_path / "open5gs.env").write_text(CORE, encoding="utf-8")
    monkeypatch.setenv("NEMOTEL_CORE_ENV", str(tmp_path / "open5gs.env"))
    monkeypatch.setattr(cfg, "entorno_del_contenedor", lambda env=None: None)  # sin Docker
    monkeypatch.setenv("NEMOTEL_LAB_CONFIG", str(config))
    monkeypatch.delenv("NEMOTEL_UE_CONFIGS", raising=False)
    monkeypatch.delenv("NEMOTEL_GNB_CONFIG", raising=False)
    return config


def cambiadas(antes: str, despues: str) -> list[tuple[str, str]]:
    a, b = antes.splitlines(), despues.splitlines()
    assert len(a) == len(b)
    return [(x, y) for x, y in zip(a, b) if x != y]


# --- Lista cerrada y valores -------------------------------------------------------------------------


def test_solo_se_cambia_lo_de_la_lista_y_dentro_de_su_rango(lab):
    for elemento, nombre, valor, motivo in [
        ("gnb", "cell_cfg.band", "78", "no se puede cambiar"),
        ("gnb", "ru_sdr.tx_gain", "200", "entre 0 y 90"),
        ("gnb", "cu_cp.inactivity_timer", "1.5", "entero"),
        ("gnb", "log.all_level", "todo", "admite"),
        ("ue1", "pcap.enable", "none,nas", "admite none o una lista"),
        ("ue1", "ru_sdr.tx_gain", "10", "no se puede cambiar en un UE"),
        ("ue9", "log.all_level", "info", "No hay ningún elemento «ue9»"),
        ("gnb", "log.all_level", "INFO", "ya vale info"),
        ("ue1", "pcap.enable", "mac_nr,nas", "ya vale"),  # el orden de la lista no cuenta
    ]:
        with pytest.raises(cfg.ErrorConfiguracion, match=motivo):
            cfg.preparar(elemento, nombre, valor)


def test_los_valores_actuales(lab):
    v = cfg.valores()
    assert v["gnb"]["valores"]["cu_cp.inactivity_timer"] == "7200"  # la de cu_cp, no la anidada
    assert v["gnb"]["valores"]["pcap.mac_enable"] == "false"
    assert v["ue1"]["valores"] == {"log.all_level": "info", "pcap.enable": "nas,mac_nr", "rf.tx_gain": "50", "rf.rx_gain": "40"}


# --- Edición de una sola línea -------------------------------------------------------------------------


def test_cambia_solo_su_linea_y_conserva_el_comentario(lab):
    c = cfg.preparar("gnb", "log.all_level", "debug")
    assert cambiadas(GNB, c.nuevo) == [
        ("  all_level: info                   # Logging level applied to all layers.",
         "  all_level: debug                  # Logging level applied to all layers."),
    ]
    assert c.anterior == "info" and "-  all_level: info" in c.diff and "+  all_level: debug" in c.diff


def test_no_toca_una_clave_igual_mas_anidada(lab):
    c = cfg.preparar("gnb", "cu_cp.inactivity_timer", "600")
    [(antes, despues)] = cambiadas(GNB, c.nuevo)
    assert antes.startswith("  inactivity_timer: 7200") and despues.startswith("  inactivity_timer: 600 ")
    assert "    inactivity_timer: 5 " in c.nuevo


def test_ini_cambia_su_linea_y_anade_la_que_falta(lab):
    c = cfg.preparar("ue1", "rf.tx_gain", "45.5")
    assert cambiadas(UE, c.nuevo) == [("tx_gain = 50", "tx_gain = 45.5")]
    (lab / "ue_zmq.conf").write_text(UE.replace("all_level = info\n", ""), encoding="utf-8")
    c = cfg.preparar("ue1", "log.all_level", "warning")
    assert "[log]\nall_level = warning\nfilename" in c.nuevo


def test_yaml_anade_la_clave_o_la_seccion_que_falta(lab):
    c = cfg.preparar("gnb", "pcap.ngap_enable", "true")
    assert "pcap:\n  ngap_enable: true\n  mac_enable: false" in c.nuevo
    (lab / "gnb_zmq.yaml").write_text(GNB.split("pcap:")[0], encoding="utf-8")
    c = cfg.preparar("gnb", "pcap.mac_enable", "true")
    assert c.nuevo.endswith("\npcap:\n  mac_enable: true\n")


# --- Aplicar y revertir ----------------------------------------------------------------------------------


def test_aplicar_guarda_copia_y_revertir_la_restaura(lab, tmp_path):
    respaldos = tmp_path / "resp"
    diff = cfg.preparar("gnb", "ru_sdr.tx_gain", "10").diff
    mensaje = cfg.aplicar("p1", "gnb", "ru_sdr.tx_gain", "10", diff, respaldos)
    assert "0 → 10" in mensaje and "reiniciar el gNB" in mensaje
    assert cfg.valores()["gnb"]["valores"]["ru_sdr.tx_gain"] == "10"
    assert (respaldos / "p1" / "original").read_text(encoding="utf-8") == GNB
    assert json.loads((respaldos / "p1" / "cambio.json").read_text())["anterior"] == "0"

    r = cfg.revertir("p1", respaldos)
    assert "vuelve a 0" in r.mensaje and r.verificada and r.detalle == "el fichero de gnb vuelve a tener ru_sdr.tx_gain = 0"
    assert (lab / "gnb_zmq.yaml").read_text(encoding="utf-8") == GNB


def test_no_se_aplica_si_el_fichero_cambio_desde_la_propuesta(lab, tmp_path):
    diff = cfg.preparar("gnb", "ru_sdr.tx_gain", "10").diff
    (lab / "gnb_zmq.yaml").write_text(GNB.replace("tx_gain: 0 ", "tx_gain: 5 "), encoding="utf-8")
    with pytest.raises(cfg.ErrorConfiguracion, match="ha cambiado desde que se propuso"):
        cfg.aplicar("p1", "gnb", "ru_sdr.tx_gain", "10", diff, tmp_path / "resp")
    assert not (tmp_path / "resp" / "p1").exists()


def test_no_se_revierte_si_alguien_lo_toco_despues(lab, tmp_path):
    respaldos = tmp_path / "resp"
    cfg.aplicar("p1", "ue1", "log.all_level", "debug", None, respaldos)
    tocado = (lab / "ue_zmq.conf").read_text(encoding="utf-8").replace("rx_gain = 40", "rx_gain = 30")
    (lab / "ue_zmq.conf").write_text(tocado, encoding="utf-8")
    with pytest.raises(cfg.ErrorConfiguracion, match="ha cambiado después"):
        cfg.revertir("p1", respaldos)
    assert (lab / "ue_zmq.conf").read_text(encoding="utf-8") == tocado
    with pytest.raises(cfg.ErrorConfiguracion, match="No hay copia"):
        cfg.revertir("otro", respaldos)
    with pytest.raises(cfg.ErrorConfiguracion, match="no válido"):
        cfg.revertir("../../etc", respaldos)


# --- De la conversación a la tarjeta y al fichero ----------------------------------------------------------


@pytest.fixture()
def asistente(lab):
    pytest.importorskip("langgraph")
    from fastapi.testclient import TestClient
    from langchain_core.messages import AIMessage

    from app.main import app
    from app.modules.asistente import router as router_asistente
    from app.modules.asistente.agente import Asistente
    from app.modules.asistente.ajustes import AjustesAsistente
    from app.modules.asistente.auditoria import Auditoria
    from tests.conftest import PANTALLA

    class Modelo:
        def __init__(self, perfil):
            self.perfil, self.llamadas = perfil, []

        def bind_tools(self, herramientas):
            return self

        async def ainvoke(self, mensajes, *a, **k):
            self.llamadas.append(list(mensajes))
            meta = {"nivel_perfil": self.perfil}
            if len(self.llamadas) == 1:
                llamada = {"name": "cambiar_configuracion", "id": "c1",
                           "args": {"elemento": "gnb", "parametro": "log.all_level", "valor": "debug"}}
                return AIMessage(content="", response_metadata=meta, tool_calls=[llamada])
            return AIMessage(content="Hecho. ¿Reinicio el gNB?", response_metadata=meta)

    def crear(perfil="avanzado"):
        modelo = Modelo(perfil)
        a = Asistente(app, modelo, AjustesAsistente(), Auditoria(None))
        app.dependency_overrides[router_asistente.obtener_asistente] = lambda: a
        router_asistente._auditoria = a.auditoria  # la que usa /propuestas/{id}/revertir
        c = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 5), headers=PANTALLA)
        return c, a, modelo

    yield crear
    app.dependency_overrides.clear()
    router_asistente._auditoria = None


def sse(r):
    return [json.loads(l[5:]) for l in r.text.splitlines() if l.startswith("data:")]


def test_proponer_aplicar_verificar_y_revertir(asistente, lab):
    from langchain_core.messages import ToolMessage

    c, a, modelo = asistente()
    ev = sse(c.post("/api/asistente/chat", json={"texto": "Pon el log del gNB en debug"}))
    propuesta = next(e["propuesta"] for e in ev if e["tipo"] == "propuesta")
    assert "+  all_level: debug" in propuesta["diff"] and propuesta["riesgo"] == "bajo"
    assert (lab / "gnb_zmq.yaml").read_text(encoding="utf-8") == GNB  # nada escrito sin aprobar

    ev = sse(c.post(f"/api/asistente/hilos/{ev[-1]['hilo_id']}/aprobar", json={"propuesta_id": "c1"}))
    final = [e["propuesta"] for e in ev if e["tipo"] == "verificacion"][-1]
    assert (final["estado"], final["verificacion"]) == ("aplicada", "verificada")
    assert "all_level: debug" in (lab / "gnb_zmq.yaml").read_text(encoding="utf-8")
    decision = [m for m in modelo.llamadas[-1] if isinstance(m, ToolMessage)][-1].content
    assert "Tendrá efecto al reiniciar el gNB" in decision

    assert c.post("/api/asistente/propuestas/c1/revertir", headers={"X-Nemotel": ""}).status_code == 403
    r = c.post("/api/asistente/propuestas/c1/revertir")
    assert r.status_code == 200 and r.json()["estado"] == "revertida"
    assert (r.json()["verificacion"], r.json()["verificacion_detalle"]) == (
        "verificada", "el fichero de gnb vuelve a tener log.all_level = info")
    assert (lab / "gnb_zmq.yaml").read_text(encoding="utf-8") == GNB
    assert c.post("/api/asistente/propuestas/c1/revertir").status_code == 409  # ya revertido


def test_un_nivel_basico_no_puede_cambiar_la_configuracion(asistente, lab):
    c, a, modelo = asistente("basico")
    ev = sse(c.post("/api/asistente/chat", json={"texto": "Pon el log del gNB en debug"}))
    assert not [e for e in ev if e["tipo"] == "propuesta"]


def test_la_ruta_de_lectura(asistente, lab):
    c, _, _ = asistente()
    d = c.get("/api/asistente/configuracion").json()
    assert {"gnb", "ue1"} <= set(d["elementos"]) and d["elementos"]["ue1"]["valores"]["rf.rx_gain"] == "40"
    assert any(p["nombre"] == "ru_sdr.tx_gain" and p["valores"] == "0 a 90" for p in d["parametros"])


# --- Core (open5gs.env) ------------------------------------------------------------------------------------


def test_core_solo_lo_que_no_rompe_el_laboratorio(lab):
    for nombre, valor, motivo in [
        ("MCC", "214", "no se puede cambiar en el core"),  # debe coincidir con gNB, UE y abonados
        ("UE_IP_BASE", "10.46.0", "no se puede cambiar"),
        ("SUBSCRIBER_DB", "x", "no se puede cambiar"),
        ("TZ", "Marte/Olympus", "zona horaria"),
        ("NETWORK_NAME_FULL", "con espacios", "sin espacios"),
        ("DEBUG", "FALSE", "ya vale false"),
    ]:
        with pytest.raises(cfg.ErrorConfiguracion, match=motivo):
            cfg.preparar("core", nombre, valor)


def test_core_cambia_su_linea_y_el_diff_no_ensena_las_claves(lab):
    c = cfg.preparar("core", "DEBUG", "true")
    assert cambiadas(CORE, c.nuevo) == [("DEBUG=false", "DEBUG=true")]
    assert "SUBSCRIBER_DB=(oculto)" in c.diff and "00112233" not in c.diff and "63bfa50e" not in c.diff
    c = cfg.preparar("core", "TZ", "UTC")
    assert cambiadas(CORE, c.nuevo) == [("TZ=Europe/Madrid", "TZ=UTC")]
    c = cfg.preparar("core", "NETWORK_NAME_SHORT", "NEMOTEL")  # no estaba: se añade al final
    assert c.nuevo == CORE + "NETWORK_NAME_SHORT=NEMOTEL\n"


def test_core_dice_que_se_aplica_al_recrear_el_contenedor(lab, tmp_path):
    mensaje = cfg.aplicar("p1", "core", "DEBUG", "true", None, tmp_path / "resp")
    assert "reiniciar el core (se recrea su contenedor" in mensaje
    assert cfg.valores()["core"]["valores"]["DEBUG"] == "true"


def test_core_cambios_pendientes_de_reiniciar(lab, monkeypatch):
    cfg.aplicar("p1", "core", "DEBUG", "true", None, lab.parent / "resp")
    monkeypatch.setattr(cfg, "entorno_del_contenedor", lambda env=None: {"DEBUG": "false", "TZ": "Europe/Madrid",
                                                                       "NETWORK_NAME_FULL": "OCUDU"})
    core = cfg.valores()["core"]
    assert core["en_uso"]["DEBUG"] == "false" and core["pendiente_de_reiniciar"] == ["DEBUG"]
    assert "SUBSCRIBER_DB" not in core["en_uso"]  # del contenedor solo se lee lo de la lista


def test_con_sudo_busca_en_la_carpeta_de_quien_lo_lanzo(tmp_path, monkeypatch):
    from app.modules.seguridad_ue import ajustes as su_ajustes

    casa = tmp_path / "casa"
    (casa / "Config").mkdir(parents=True)
    (casa / "Config" / "gnb_zmq.yaml").write_text(GNB, encoding="utf-8")
    monkeypatch.setattr(su_ajustes, "carpeta_personal", lambda: casa)
    env = {"HOME": "/root", "SUDO_USER": "vega"}
    assert cfg.ficheros(env)["gnb"] == casa / "Config" / "gnb_zmq.yaml"
    assert cfg.ficheros({"HOME": str(casa)})["gnb"] == casa / "Config" / "gnb_zmq.yaml"  # sin sudo, igual
