"""Pruebas del módulo Logs: intérpretes, agrupación, filtros rápidos, fuentes del laboratorio, lectura
incremental, tshark y rutas. Son herméticas: el laboratorio se simula en una carpeta temporal y Docker y
tshark se sustituyen por funciones falsas (salvo la prueba que valida los filtros con el tshark real, que se
salta si no está instalado)."""

import shutil
import struct
import subprocess
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.modules.logs import capturas as cap
from app.modules.logs import filtros as fl
from app.modules.logs import fuentes as fu
from app.modules.logs import incremental, lectura, parsers
from app.modules.logs.collectors import mock, real
from app.modules.logs.schemas import ORDEN_NIVEL

client = TestClient(app, base_url="http://127.0.0.1")
AHORA = datetime(2026, 12, 9, 17, 30, tzinfo=timezone.utc)

GNB_LOG = """\
2026-12-09T17:06:13.437429 [GNB     ] [I] Built in Release mode using commit 0b806b928a on branch dev
2026-12-09T17:06:13.438577 [CONFIG  ] [I] gNB input configuration (only non-default values):
log:
  filename: /tmp/gnb.log
2026-12-09T17:06:14.684439 [GNB     ] [W] CPU0 scaling governor is not set to performance
2026-12-09T17:06:14.684461 [GNB     ] [W] CPU1 scaling governor is not set to performance
2026-12-09T17:06:15.100000 [NGAP    ] [I] Tx PDU ue=0 ran_ue=0: InitialUEMessage
2026-12-09T17:06:15.200000 [PHY     ] [I] [   906.6] PUCCH: rnti=0x4601 format=2 sinr=7.3dB
2026-12-09T17:06:15.300000 [RLC     ] [E] ue=0 DRB1 UL: Max number of RLC retransmissions reached
"""


@pytest.fixture(autouse=True)
def _limpio():
    incremental.olvidar()
    lectura._DOCKER.clear()
    yield
    incremental.olvidar()
    lectura._DOCKER.clear()


@pytest.fixture
def lab(tmp_path, monkeypatch):
    """Un laboratorio falso: configuración del gNB, dos UEs y sus registros."""
    config, logs = tmp_path / "Config", tmp_path / "Logs"
    config.mkdir()
    logs.mkdir()
    (config / "gnb_zmq.yaml").write_text(
        f"log:\n  filename: {logs}/gnb.log\npcap:\n  mac_enable: true\n  mac_filename: {logs}/gnb_mac.pcap\n"
        f"  ngap_enable: false\n  ngap_filename: {logs}/gnb_ngap.pcap\n"
    )
    for n, ns in ((1, "ue1"), (2, "ue2")):
        (config / f"ue_zmq{'' if n == 1 else '_2'}.conf").write_text(
            f"[pcap]\nenable = nas,mac_nr\nmac_nr_filename = {logs}/ue{n}_mac.pcap\nnas_filename = {logs}/ue{n}_nas.pcap\n"
            f"[log]\nall_level = info\nfilename = {logs}/ue{n}.log  # comentario\n"
            f"[usim]\nimsi = 00101012345678{n}\n[gw]\nnetns = {ns}\n"
        )
    (config / "ue_zmq_3.conf").write_text("[gw]\nnetns = ue;3\n")  # valor raro: se ignora entero
    (logs / "gnb.log").write_text(GNB_LOG)
    (logs / "gnb_mac.pcap").write_bytes(b"")
    (logs / "ue1.log").write_text("2026-12-09T17:06:17.000000 [NAS5G  ] [I] Sending Registration Request\n")
    (logs / "ue_ue1_consola.log").write_text("Attaching UE...\nRRC Connected\nPDU Session Establishment successful. IP: 10.45.1.2\n")
    (logs / "nemotel_control.log").write_text(
        "2026-12-09T17:05:26Z usuario=lab accion=parar_ue resultado=ok UE ue1 detenido\n"
        "2026-12-09T17:06:26Z usuario=lab accion=reiniciar_ue resultado=error el UE no se registró\n"
    )
    env = {"HOME": str(tmp_path), "NEMOTEL_LAB_DIR": str(tmp_path)}
    for k in ("NEMOTEL_LAB_CONFIG", "NEMOTEL_LAB_LOGS", "NEMOTEL_GNB_CONFIG", "NEMOTEL_UE_CONFIGS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("NEMOTEL_LAB_DIR", str(tmp_path))
    return tmp_path, env


# --- Intérpretes ---------------------------------------------------------------------------------------------


def test_el_registro_del_gnb_se_interpreta_con_fecha_utc_capa_y_nivel():
    evs = parsers.eventos_srsran(GNB_LOG.splitlines(), "gnb", "gnb")
    assert [e.capa for e in evs] == ["GNB", "CONFIG", "GNB", "GNB", "NGAP", "PHY", "RLC"]
    assert evs[0].ts == datetime(2026, 12, 9, 17, 6, 13, 437429, tzinfo=timezone.utc)
    assert [e.nivel for e in evs][2:] == ["warning", "warning", "info", "info", "serious"]
    # el slot entre corchetes no forma parte del mensaje
    assert evs[5].mensaje.startswith("PUCCH: rnti=0x4601")


def test_las_lineas_sin_cabecera_continuan_el_evento_anterior():
    config = parsers.eventos_srsran(GNB_LOG.splitlines(), "gnb", "gnb")[1]
    assert config.crudo.splitlines()[1:] == ["log:", "  filename: /tmp/gnb.log"]


def test_descartar_el_ruido_al_leer_aparta_la_cabecera_y_sus_continuaciones():
    lineas = GNB_LOG.splitlines()
    evs = parsers.eventos_srsran(lineas, "gnb", "gnb", descartar=lambda capa: capa in ("PHY", "CONFIG"))
    assert "PHY" not in [e.capa for e in evs] and "CONFIG" not in [e.capa for e in evs]
    # las continuaciones de CONFIG no se pegan al evento anterior
    assert evs[0].crudo.count("\n") == 0


def test_la_capa_rapida_coincide_con_la_de_la_expresion_regular():
    for linea in GNB_LOG.splitlines():
        m = parsers.SRSRAN.match(linea)
        assert parsers.capa_rapida_srsran(linea) == (m["capa"].strip() if m else None)


def test_el_core_quita_los_colores_y_la_referencia_al_codigo_y_deduce_el_ano():
    linea = "\x1b[32m12/09 18:06:18.718\x1b[0m: [\x1b[33mupf\x1b[0m] \x1b[1;33mERROR\x1b[0m: Invalid packet [IP version:6] (../src/upf/gtp-path.c:622)"
    hex_ = "0000: 60000000 00083aff fe800000 00000000   `.....:........."
    (e,) = parsers.eventos_open5gs([linea, hex_], ahora=AHORA)
    assert (e.capa, e.nivel, e.mensaje) == ("upf", "serious", "Invalid packet [IP version:6]")
    assert e.ts.year == 2026 and "\x1b" not in e.crudo and e.crudo.endswith("`.....:.........")


def test_una_fecha_del_core_que_quedaria_en_el_futuro_es_del_ano_anterior():
    (e,) = parsers.eventos_open5gs(["12/31 23:00:00.000: [amf] INFO: x"], ahora=datetime(2027, 1, 1, 10, tzinfo=timezone.utc))
    assert e.ts.year == 2026


def test_fatal_del_core_es_critico():
    (e,) = parsers.eventos_open5gs(["12/09 18:04:23.168: [thread] FATAL: thread still running after 3 seconds (../lib/core/ogs-thread.c:129)"], ahora=AHORA)
    assert e.nivel == "critical"


def test_la_consola_deduce_el_nivel_del_texto_y_aparta_las_tablas_de_metricas():
    evs = parsers.eventos_consola(
        ["Attaching UE...", "Cell Selection - Completed with failure", "Connection timeout", "   1 4601 |  15 1.0    0      0", ""],
        "ue.ue1.consola", "ue",
    )
    assert [e.nivel for e in evs] == ["info", "serious", "warning", "debug"]


def test_el_control_marca_como_grave_una_accion_fallida():
    evs = parsers.eventos_control(["2026-12-09T17:06:26Z usuario=lab accion=reiniciar_ue resultado=error el UE no se registró", "basura"])
    assert len(evs) == 1
    assert (evs[0].nivel, evs[0].capa) == ("serious", "reiniciar_ue")
    assert evs[0].mensaje == "reiniciar_ue (lab): el UE no se registró"


def test_agrupar_une_las_repeticiones_y_conserva_la_primera_fecha():
    evs = parsers.eventos_srsran(GNB_LOG.splitlines(), "gnb", "gnb")
    grupos = parsers.agrupar(evs)
    cpu = [g for g in grupos if "scaling governor" in g.mensaje]
    assert len(cpu) == 1 and cpu[0].repeticiones == 2
    assert cpu[0].mensaje.startswith("CPU1") and cpu[0].primera == evs[2].ts
    assert len(grupos) == len(evs) - 1


def test_el_resumen_del_ue_dice_si_esta_conectado_y_con_que_ip():
    r = parsers.resumen_ue("ue1", "1", ["Attaching UE...", "RRC Connected", "PDU Session Establishment successful. IP: 10.45.1.2"])
    assert (r.estado.value, r.ip, r.resumen) == ("ok", "10.45.1.2", "Conectado con IP 10.45.1.2")


def test_el_resumen_del_ue_avisa_de_un_fallo_y_de_que_no_hay_consola():
    r = parsers.resumen_ue("ue1", None, ["Attaching UE...", "Cell Selection - Completed with failure"])
    assert r.estado.value == "serious" and "failure" in r.resumen
    assert parsers.resumen_ue("ue1", None, None).estado.value == "nodata"
    # un arranque nuevo borra la IP del anterior
    r = parsers.resumen_ue("ue1", None, ["Attaching UE...", "PDU Session Establishment successful. IP: 10.45.1.2", "Attaching UE..."])
    assert r.ip is None and r.estado.value == "warning"


# --- Filtros rápidos -------------------------------------------------------------------------------------------


def test_los_filtros_rapidos_tienen_id_unico_y_al_menos_una_cara():
    ids = [f.id for f in fl.FILTROS]
    assert len(ids) == len(set(ids))
    assert all(f.logs or f.wireshark for f in fl.FILTROS)


def test_rrc_es_el_filtro_que_se_uso_al_instalar_el_laboratorio():
    assert fl.filtro("rrc").wireshark == "nr-rrc"


def test_los_conjuntos_de_wireshark_llevan_comas():
    # tshark 4.6 rechaza «in {0x41 0x42}»: hay que separar con comas
    import re

    for f in fl.FILTROS:
        for conjunto in re.findall(r"\{([^}]*)\}", f.wireshark or ""):
            assert "," in conjunto, f.id


def _evento(**kw):
    base = dict(id="x:1", fuente="gnb", bloque="gnb", nivel="info", capa="RRC", mensaje="m", crudo="m")
    base.update(kw)
    from app.modules.logs.schemas import Evento

    return Evento(**base)


def test_el_criterio_combina_nivel_capa_texto_y_ruido():
    c = fl.Criterio(nivel_min="warning", texto="Fallo", ocultar_ruido=True)
    assert c.admite(_evento(nivel="serious", crudo="un FALLO de RRC"))
    assert not c.admite(_evento(nivel="info", crudo="fallo"))
    assert c.admite(_evento(nivel="info", crudo="fallo"), con_nivel=False)
    assert not c.admite(_evento(nivel="serious", capa="PHY1-NR", crudo="fallo"))  # PHY* es ruido
    assert "PHY*" in c.descartables()


def test_un_filtro_con_capas_y_patron_acepta_cualquiera_de_los_dos():
    c = fl.Criterio(rapido=fl.filtro("ngap").logs)
    assert c.admite(_evento(capa="NGAP", crudo="Tx PDU: NGSetupRequest"))
    assert c.admite(_evento(bloque="core", capa="gmm", crudo="gNB-N2 accepted"))
    assert not c.admite(_evento(capa="RRC", crudo="rrcSetup"))


def test_acciones_del_operador_solo_lee_el_bloque_de_control():
    c = fl.Criterio(rapido=fl.filtro("control").logs)
    assert not c.admite(_evento(bloque="gnb"))
    assert c.admite(_evento(bloque="control", capa="parar_ue"))


def _pcap_vacio(ruta):
    # cabecera global de un pcap sin paquetes (enlace 1, Ethernet)
    ruta.write_bytes(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))
    return ruta


@pytest.mark.skipif(shutil.which("tshark") is None, reason="tshark no está instalado")
@pytest.mark.parametrize("f", [f for f in fl.FILTROS if f.wireshark], ids=lambda f: f.id)
def test_tshark_acepta_cada_filtro_rapido(f, tmp_path):
    lista, truncado, aviso = cap.paquetes(_pcap_vacio(tmp_path / "v.pcap"), f.wireshark, 10)
    assert lista == [] and not truncado and aviso is None


@pytest.mark.skipif(shutil.which("tshark") is None, reason="tshark no está instalado")
def test_tshark_rechaza_un_filtro_mal_escrito(tmp_path):
    with pytest.raises(cap.ErrorFiltro, match="unexpected"):
        cap.paquetes(_pcap_vacio(tmp_path / "v.pcap"), "esto no es un filtro", 10)


# --- Fuentes del laboratorio -----------------------------------------------------------------------------------


def test_descubre_los_registros_las_capturas_y_los_ues_de_la_configuracion(lab):
    _tmp, env = lab
    registros, capturas, ues = fu.descubrir(env)
    ids = [d.fuente.id for d in registros]
    assert ids == ["gnb", "gnb.consola", "core", "ue.ue1", "ue.ue1.consola", "ue.ue2", "ue.ue2.consola", "control", "portal"]
    assert [u.id for u in ues] == ["ue1", "ue2"]  # ue;3 se ignora
    estados = {d.fuente.id: d.fuente.estado.value for d in registros}
    assert estados["gnb"] == "ok" and estados["ue.ue2"] == "nodata" and estados["gnb.consola"] == "nodata"
    cap_ids = {d.fuente.id: d.fuente for d in capturas}
    assert cap_ids["gnb.ngap"].estado.value == "na"  # desactivada en la configuración
    assert cap_ids["gnb.mac"].detalle.startswith("Vacía")
    assert ues[0].log.name == "ue1.log"  # el comentario en línea no forma parte de la ruta


def test_las_rutas_respetan_las_variables_del_laboratorio(tmp_path):
    r = fu.rutas({"HOME": str(tmp_path), "NEMOTEL_LAB_LOGS": "/x/Logs", "NEMOTEL_UE_CONFIGS": "~/u*.conf", "NEMOTEL_CORE_CONTAINER": "c"})
    assert str(r.logs) == "/x/Logs" and r.core == "c" and not r.ue_patron.startswith("~")


# --- Lectura -----------------------------------------------------------------------------------------------------


def _construir(lineas, pos):
    return parsers.eventos_srsran(lineas, "gnb", "gnb", posiciones=pos)


def test_la_lectura_incremental_solo_interpreta_lo_nuevo(tmp_path):
    ruta = tmp_path / "g.log"
    ruta.write_text(GNB_LOG)
    llamadas = []

    def contar(lineas, pos):
        llamadas.append(len(lineas))
        return _construir(lineas, pos)

    evs, _leidos, desde_inicio = incremental.leer(ruta, 1 << 20, ("srsran",), contar)
    assert len(evs) == 7 and desde_inicio
    with ruta.open("a") as f:
        f.write("2026-12-09T17:07:00.000000 [RRC     ] [I] nuevo\n2026-12-09T17:07:01.000000 [RRC     ] [I] a medi")
    evs, _l, _d = incremental.leer(ruta, 1 << 20, ("srsran",), contar)
    assert llamadas == [len(GNB_LOG.splitlines()), 1]  # solo la línea completa nueva
    assert evs[-1].mensaje == "nuevo"
    # los ids son posiciones en bytes: estables entre lecturas
    assert evs[0].id == "gnb:0"


def test_si_el_fichero_se_trunca_se_vuelve_a_leer_desde_el_principio(tmp_path):
    ruta = tmp_path / "g.log"
    ruta.write_text(GNB_LOG)
    incremental.leer(ruta, 1 << 20, ("s",), _construir)
    ruta.write_text("2026-12-09T18:00:00.000000 [GNB     ] [I] arranque nuevo\n")
    evs, _l, _d = incremental.leer(ruta, 1 << 20, ("s",), _construir)
    assert [e.mensaje for e in evs] == ["arranque nuevo"]


def test_la_ventana_descarta_lo_que_queda_atras(tmp_path):
    ruta = tmp_path / "g.log"
    linea = "2026-12-09T17:06:13.000000 [RRC     ] [I] {}\n"
    ruta.write_text("".join(linea.format(i) for i in range(100)))
    tam = len(linea.format(0))
    evs, leidos, desde_inicio = incremental.leer(ruta, tam * 10, ("s",), _construir)
    assert not desde_inicio and leidos <= tam * 10 and 8 <= len(evs) <= 10
    assert evs[-1].mensaje == "99"


def test_leer_cola_descarta_la_primera_linea_cortada(tmp_path):
    ruta = tmp_path / "c.log"
    ruta.write_text("primera larga\nsegunda\ntercera\n")
    assert lectura.leer_cola(ruta, 12).lineas == ["tercera"] or lectura.leer_cola(ruta, 16).lineas == ["segunda", "tercera"]


def test_docker_logs_junta_las_salidas_y_explica_los_fallos():
    def falso(args, **kw):
        assert args[:3] == ["docker", "logs", "--tail"] and kw["stderr"] is subprocess.STDOUT
        return subprocess.CompletedProcess(args, 0, stdout="a\nb\n")

    assert lectura.logs_contenedor("c", 10, ejecutar=falso) == ["a", "b"]

    def no_existe(args, **kw):
        return subprocess.CompletedProcess(args, 1, stdout="Error response from daemon: No such container: c\n")

    with pytest.raises(RuntimeError, match="No such container"):
        lectura.logs_contenedor("c", 10, ejecutar=no_existe)

    def sin_docker(args, **kw):
        raise FileNotFoundError("docker")

    with pytest.raises(RuntimeError, match="no está instalado"):
        lectura.logs_contenedor("c", 10, ejecutar=sin_docker)


# --- tshark (simulado) ----------------------------------------------------------------------------------------


def test_un_paquete_se_interpreta_con_direccion_rnti_y_aviso():
    p = cap._paquete("6\t1796835978.326\t559\t0\t0x4601\tNR RRC/NAS-5GS\tRRC Setup Complete,  Registration request\t\t")
    assert (p.numero, p.direccion, p.rnti, p.info, p.aviso) == (6, "UL", "0x4601", "RRC Setup Complete, Registration request", None)
    malo = cap._paquete("1\t1\t10\t1\t0xffff\tRLC-NR\tx\t8388608\t_ws.malformed")
    assert malo.aviso.value == "serious"
    assert cap._paquete("1\t1\t10\t\t\tNGAP\tx\t6291456\t").aviso.value == "warning"
    assert cap._paquete("cabecera\tbasura") is None


def test_una_captura_a_medio_escribir_devuelve_sus_paquetes_y_avisa(tmp_path, monkeypatch):
    ruta = tmp_path / "m.pcap"
    ruta.write_bytes(b"x")
    monkeypatch.setattr(cap, "tshark_bin", lambda: "/usr/bin/tshark")

    def falso(args, **kw):
        assert "-Y" in args and args[args.index("-Y") + 1] == "nr-rrc"
        assert "uat:user_dlts:" + cap.DLT_USUARIO[1] in args  # DLT 149 → udp
        salida = "\n".join(f"{n}\t1.0\t10\t1\t0x4601\tNR RRC\tSIB1\t\t" for n in range(1, 6))
        return subprocess.CompletedProcess(args, 14, stdout=salida, stderr="appears to have been cut short")

    lista, truncado, aviso = cap.paquetes(ruta, "nr-rrc", 3, ejecutar=falso)
    assert [p.numero for p in lista] == [1, 2, 3] and truncado and "escribiendo" in aviso


def test_un_filtro_rechazado_por_tshark_es_error_de_filtro(tmp_path, monkeypatch):
    ruta = tmp_path / "m.pcap"
    ruta.write_bytes(b"x")
    monkeypatch.setattr(cap, "tshark_bin", lambda: "/usr/bin/tshark")
    falso = lambda args, **kw: subprocess.CompletedProcess(args, 4, stdout="", stderr='tshark: "no" was unexpected in this context.')  # noqa: E731
    with pytest.raises(cap.ErrorFiltro, match="unexpected"):
        cap.paquetes(ruta, "esto no", 3, ejecutar=falso)


def test_sin_tshark_se_explica_como_instalarlo(tmp_path, monkeypatch):
    ruta = tmp_path / "m.pcap"
    ruta.write_bytes(b"x")
    monkeypatch.setattr(cap, "tshark_bin", lambda: None)
    with pytest.raises(cap.ErrorCaptura, match="apt install tshark"):
        cap.paquetes(ruta, None, 3)


def test_la_orden_de_wireshark_esta_entrecomillada_para_copiarla():
    orden = cap.orden_wireshark(__import__("pathlib").Path("/a b/m.pcap"), "nr-rrc || ngap")
    assert orden.startswith("wireshark ") and "'/a b/m.pcap'" in orden and "-Y 'nr-rrc || ngap'" in orden


def test_el_filtro_de_wireshark_no_admite_saltos_de_linea():
    with pytest.raises(cap.ErrorFiltro):
        cap.validar_filtro("ngap\nrm -rf /")


# --- Fuente de ejemplo -----------------------------------------------------------------------------------------


def test_los_datos_de_ejemplo_cuentan_el_registro_del_ue():
    e = mock.eventos(None, fl.Criterio(rapido=fl.filtro("registro").logs), limite=100, max_bytes=1, agrupar=True, ahora=AHORA)
    assert e.source == "mock" and e.coincidencias > 0
    assert {x.bloque for x in e.eventos} >= {"gnb", "core", "ue"}
    assert all(x.capa not in ("PHY", "PHY1-NR") for x in e.eventos)


def test_el_recuento_por_nivel_no_depende_del_nivel_elegido():
    todos = mock.eventos(None, fl.Criterio(ocultar_ruido=True), limite=500, max_bytes=1, agrupar=False, ahora=AHORA)
    graves = mock.eventos(None, fl.Criterio(ocultar_ruido=True, nivel_min="serious"), limite=500, max_bytes=1, agrupar=False, ahora=AHORA)
    assert todos.recuento == graves.recuento
    assert graves.coincidencias == graves.recuento["serious"] + graves.recuento["critical"]
    assert all(ORDEN_NIVEL[x.nivel] >= ORDEN_NIVEL["serious"] for x in graves.eventos)


def test_los_eventos_van_del_mas_reciente_al_mas_antiguo():
    e = mock.eventos(None, fl.Criterio(), limite=500, max_bytes=1, agrupar=False, ahora=AHORA)
    fechas = [x.ts for x in e.eventos if x.ts]
    assert fechas == sorted(fechas, reverse=True)


def test_los_paquetes_de_ejemplo_aplican_el_filtro_rapido():
    p = mock.paquetes("gnb.mac", fl.filtro("registro").wireshark, limite=100, filtro_id="registro", ahora=AHORA)
    assert [x.numero for x in p.paquetes] == [6, 17, 27, 29]
    assert "Registration" in p.paquetes[0].info


# --- Fuente real con el laboratorio falso -------------------------------------------------------------------------


def test_la_fuente_real_lee_gnb_ue_control_y_core(lab, monkeypatch):
    _tmp, env = lab
    monkeypatch.setattr(lectura, "logs_contenedor", lambda c, n: ["12/09 18:06:18.651: [smf] INFO: UE SUPI[imsi-001010123456780] IPv4[10.45.1.2] (../src/smf/x.c:1)"])
    e = real.eventos(None, fl.Criterio(ocultar_ruido=True), limite=100, max_bytes=1 << 20, agrupar=False, ahora=AHORA, env=env)
    fuentes = {x.fuente for x in e.eventos}
    assert fuentes == {"gnb", "core", "ue.ue1", "control"}
    assert "PHY" not in {x.capa for x in e.eventos}
    estados = {lect.fuente: lect.estado.value for lect in e.lecturas}
    assert estados["ue.ue2"] == "nodata"  # el UE 2 no se ha arrancado: se dice, no se inventa


def test_si_docker_falla_el_core_queda_sin_datos_y_lo_demas_sigue(lab, monkeypatch):
    _tmp, env = lab

    def falla(c, n):
        raise RuntimeError("Docker no respondió a tiempo")

    monkeypatch.setattr(lectura, "logs_contenedor", falla)
    e = real.eventos(["core", "gnb"], fl.Criterio(), limite=100, max_bytes=1 << 20, agrupar=False, env=env)
    lect = {x.fuente: x for x in e.lecturas}
    assert lect["core"].estado.value == "nodata" and "a tiempo" in lect["core"].detalle
    assert any(x.fuente == "gnb" for x in e.eventos)


def test_la_fuente_real_resume_cada_ue(lab):
    _tmp, env = lab
    f = real.fuentes(env=env)
    resumen = {u.id: u for u in f.ues}
    assert resumen["ue1"].ip == "10.45.1.2" and resumen["ue2"].estado.value == "nodata"


def test_una_fuente_que_no_existe_es_desconocida(lab):
    _tmp, env = lab
    with pytest.raises(fu.Desconocida):
        real.eventos(["no-existe"], fl.Criterio(), limite=10, max_bytes=100, agrupar=False, env=env)


# --- Rutas -----------------------------------------------------------------------------------------------------------


def test_las_rutas_responden_con_datos_de_ejemplo(monkeypatch):
    monkeypatch.setenv("NEMOTEL_SOURCE", "mock")
    assert client.get("/api/logs/fuentes").json()["source"] == "mock"
    assert len(client.get("/api/logs/filtros").json()["filtros"]) == len(fl.FILTROS)
    r = client.get("/api/logs/eventos", params={"filtro": "errores", "q": "invalid"})
    assert r.status_code == 200 and all("invalid" in e["crudo"].lower() for e in r.json()["eventos"])
    r = client.get("/api/logs/paquetes", params={"captura": "gnb.mac", "filtro": "pdu"})
    assert r.status_code == 200 and r.json()["filtro_wireshark"] == fl.filtro("pdu").wireshark
    assert client.get("/api/logs/paquetes/gnb.mac/6").json()["numero"] == 6


@pytest.mark.parametrize(
    ("url", "codigo", "texto"),
    [
        ("/api/logs/eventos?filtro=nada", 422, "No existe el filtro"),
        ("/api/logs/eventos?filtro=subida", 422, "solo se aplica a las capturas"),
        ("/api/logs/paquetes?captura=gnb.mac&filtro=control", 422, "solo se aplica a los registros"),
        ("/api/logs/eventos?fuentes=gnb,zz", 404, "zz"),
        ("/api/logs/paquetes?captura=zz", 404, "zz"),
        ("/api/logs/paquetes/gnb.mac/999", 404, "999"),
        ("/api/logs/eventos?nivel=muy", 422, None),
        ("/api/logs/paquetes/gnb.mac/0", 422, None),
    ],
)
def test_las_peticiones_erroneas_responden_con_un_motivo(monkeypatch, url, codigo, texto):
    monkeypatch.setenv("NEMOTEL_SOURCE", "mock")
    r = client.get(url)
    assert r.status_code == codigo
    if texto:
        assert texto in r.json()["detail"]


def test_la_ruta_de_paquetes_reales_explica_un_filtro_no_valido(lab, monkeypatch):
    tmp, _env = lab
    monkeypatch.setenv("NEMOTEL_SOURCE", "real")
    (tmp / "Logs" / "gnb_mac.pcap").write_bytes(b"algo")
    monkeypatch.setattr(cap, "paquetes", lambda *a, **k: (_ for _ in ()).throw(cap.ErrorFiltro('"no" was unexpected')))
    r = client.get("/api/logs/paquetes", params={"captura": "gnb.mac", "wireshark": "esto no"})
    assert r.status_code == 422 and r.json()["detail"].startswith("Filtro de Wireshark no válido")


def test_una_captura_vacia_no_llama_a_tshark(lab, monkeypatch):
    monkeypatch.setenv("NEMOTEL_SOURCE", "real")
    monkeypatch.setattr(cap, "paquetes", lambda *a, **k: pytest.fail("no debería llamar a tshark"))
    r = client.get("/api/logs/paquetes", params={"captura": "gnb.mac"})
    assert r.status_code == 200 and r.json()["paquetes"] == [] and r.json()["aviso"].startswith("Vacía")


def test_registro_del_ue_no_confunde_el_registro_en_el_nrf_ni_el_tunel():
    c = fl.Criterio(rapido=fl.filtro("registro").logs)
    assert not c.admite(_evento(bloque="core", capa="sbi", crudo="[3999261a-ef4b-41f1-91ec-5b92a2588315] Retry registration with NRF"))
    assert not c.admite(_evento(capa="CU-UP", crudo="ue=0: Attaching dl_teid={Addr=127.0.10.2} to F1-U tunnel"))
    for texto in ("Registration request", "Sending Registration Complete", "Requesting IMSI attach (IMSI=1)", "Tx PDU: InitialUEMessage"):
        assert c.admite(_evento(capa="NAS5G", crudo=texto)), texto


def test_agrupar_ignora_los_uuid_de_las_funciones_del_core():
    evs = parsers.eventos_open5gs(
        [f"12/03 19:59:25.49{i}: [sbi] WARNING: [{u}] Retry registration with NRF (../lib/sbi/nf-sm.c:1)"
         for i, u in enumerate(["3999261a-ef4b-41f1-91ec-5b92a2588315", "3974a880-ef4b-41f1-b7e9-1d19fd01356b"])],
        ahora=AHORA,
    )
    (g,) = parsers.agrupar(evs)
    assert g.repeticiones == 2


# --- Correcciones de las revisiones (seguridad, concurrencia, robustez) ---------------------------------------


def test_los_logs_solo_se_sirven_con_un_host_local(monkeypatch):
    monkeypatch.setenv("NEMOTEL_SOURCE", "mock")
    ajeno = TestClient(app, base_url="http://evil.example")
    r = ajeno.get("/api/logs/fuentes")
    assert r.status_code == 403 and "127.0.0.1" in r.json()["detail"]
    assert TestClient(app, base_url="http://localhost:8000").get("/api/logs/filtros").status_code == 200


def test_la_profundidad_solo_admite_valores_fijos(monkeypatch):
    monkeypatch.setenv("NEMOTEL_SOURCE", "mock")
    assert client.get("/api/logs/eventos", params={"profundidad_mb": 16}).status_code == 200
    r = client.get("/api/logs/eventos", params={"profundidad_mb": 17})
    assert r.status_code == 422 and "8, 16, 32, 48 o 64" in r.json()["detail"]


def test_una_configuracion_del_gnb_que_no_es_un_diccionario_no_rompe_las_rutas(lab):
    tmp, env = lab
    (tmp / "Config" / "gnb_zmq.yaml").write_text("- solo\n- una lista\n")
    registros, _capturas, _ues = fu.descubrir(env)
    assert any(d.fuente.id == "gnb" for d in registros)


def test_sin_ruta_en_la_configuracion_el_ue_se_busca_en_la_carpeta_del_laboratorio(lab):
    tmp, env = lab
    (tmp / "Config" / "ue_zmq_2.conf").write_text("[gw]\nnetns = ue2\n")
    ue2 = next(u for u in fu.ues(fu.rutas(env)) if u.id == "ue2")
    assert str(ue2.log).startswith(str(tmp / "Logs")) and all(str(p).startswith(str(tmp / "Logs")) for p in ue2.capturas.values())


def test_si_se_reescribe_en_el_mismo_sitio_con_el_mismo_tamano_se_detecta_por_la_huella(tmp_path):
    ruta = tmp_path / "g.log"
    a = "2026-12-09T17:00:00.000000 [GNB     ] [I] arranque A\n"
    b = "2026-12-09T18:00:00.000000 [GNB     ] [I] arranque B\n"
    ruta.write_text(a)
    incremental.leer(ruta, 1 << 20, ("s",), _construir)
    with ruta.open("r+") as f:  # mismo inodo y mismo tamaño, otro contenido
        f.write(b)
    evs, _l, _d = incremental.leer(ruta, 1 << 20, ("s",), _construir)
    assert [e.mensaje for e in evs] == ["arranque B"]


def test_dos_lecturas_a_la_vez_no_duplican_eventos(tmp_path):
    import threading

    ruta = tmp_path / "g.log"
    ruta.write_text(GNB_LOG)
    incremental.leer(ruta, 1 << 20, ("s",), _construir)
    with ruta.open("a") as f:
        f.write("".join(f"2026-12-09T17:07:{i:02d}.000000 [RRC     ] [I] n{i}\n" for i in range(50)))
    resultados = []
    hilos = [threading.Thread(target=lambda: resultados.append(incremental.leer(ruta, 1 << 20, ("s",), _construir)[0])) for _ in range(8)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    for evs in resultados:
        assert len(evs) == 57 and len({e.id for e in evs}) == 57


def test_docker_logs_se_guarda_un_momento(monkeypatch):
    llamadas = []

    def falso(args, **kw):
        llamadas.append(1)
        return subprocess.CompletedProcess(args, 0, stdout="a\n")

    t = [100.0]
    for _ in range(3):
        lectura.logs_contenedor("c", 10, ejecutar=falso, reloj=lambda: t[0])
    t[0] += lectura.DOCKER_TTL + 0.1
    lectura.logs_contenedor("c", 10, ejecutar=falso, reloj=lambda: t[0])
    assert len(llamadas) == 2


def test_los_ids_del_core_no_cambian_aunque_lleguen_lineas_nuevas():
    lineas = [f"12/09 17:0{i}:00.000: [amf] INFO: linea {i} (../src/amf/x.c:1)" for i in range(4)]
    antes = parsers.eventos_open5gs(lineas[:3], ahora=AHORA)
    despues = parsers.eventos_open5gs(lineas[1:], ahora=AHORA)  # --tail desplaza la ventana
    assert {e.id for e in antes[1:]} == {e.id for e in despues[:2]}
    dobles = parsers.eventos_open5gs([lineas[0], lineas[0]], ahora=AHORA)
    assert len({e.id for e in dobles}) == 2


def test_tshark_se_para_al_pasar_del_limite(tmp_path, monkeypatch):
    """En streaming, la salida de una captura enorme no se guarda entera: se corta al pasar del límite."""
    guion = tmp_path / "tshark"
    guion.write_text("#!/bin/sh\ni=1\nwhile [ $i -le 100000 ]; do printf '%s\\t1.0\\t10\\t1\\t0x4601\\tNR RRC\\tSIB1\\t\\t\\n' $i; i=$((i+1)); done\n")
    guion.chmod(0o755)
    monkeypatch.setattr(cap, "tshark_bin", lambda: str(guion))
    captura = tmp_path / "c.pcap"
    captura.write_bytes(b"x")
    lista, truncado, _aviso = cap.paquetes(captura, None, 5, timeout=10)
    assert [p.numero for p in lista] == [1, 2, 3, 4, 5] and truncado
