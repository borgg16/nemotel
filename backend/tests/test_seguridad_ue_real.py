"""Pruebas de la parte real del módulo Seguridad UE, sin laboratorio: el log de srsue, el
WebSocket del gNB, la fuente real, el historial en SQLite y el control del laboratorio.

El equipo se simula (procesos, docker, ss, ip netns, tc e iperf3), así que se puede comprobar
la secuencia de Edison y las acciones sin sudo y sin lanzar nada.
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.modules.seguridad_ue.ajustes import AjustesSeguridad
from app.modules.seguridad_ue.collectors import registros_ue
from app.modules.seguridad_ue.collectors.gnb_ues import ColectorUEs, TraficoUE, rnti_hex
from app.modules.seguridad_ue.collectors.real import FuenteReal, dnn_de_config, ultimo_rnti
from app.modules.seguridad_ue.historial import Historial
from app.modules.seguridad_ue.laboratorio import Laboratorio, NoPermitido, NoPosible, Ocupado
from app.modules.seguridad_ue.schemas import AccionLab, Direccion, Protocolo

AHORA = datetime(2026, 12, 2, 10, 0, 0, tzinfo=timezone.utc)
IMSI = "001010123456780"
MUESTRA = Path(__file__).parent / "fixtures" / "gnb_ws_muestra.json"


def linea(segundos_antes: float, texto: str, capa: str = "NAS5G  ") -> str:
    ts = (AHORA - timedelta(seconds=segundos_antes)).replace(tzinfo=None)
    return f"{ts.isoformat(timespec='microseconds')} [{capa}] [I] {texto}"


REGISTRO_OK = [
    linea(30.0, "Sending Registration Request"),
    linea(28.8, "Random Access Complete.     c-rnti=0x4601, ta=0", "RRC-NR "),
    linea(28.7, "RRC Connected", "RRC-NR "),
    linea(28.1, "PDU Session Establishment successful. IP: 10.45.1.2"),
]


@pytest.fixture()
def ajustes(tmp_path):
    (tmp_path / "gnb_zmq.yaml").write_text("metrics:\n  addr: 172.19.1.1\n", encoding="utf-8")
    (tmp_path / "ue_zmq.conf").write_text(
        f"[usim]\nimsi = {IMSI}\n\n[nas]\napn = internet\n\n[log]\nfilename = {tmp_path}/ue.log\n", encoding="utf-8"
    )
    return AjustesSeguridad(
        gnb_config=tmp_path / "gnb_zmq.yaml",
        ue_config=tmp_path / "ue_zmq.conf",
        logs=tmp_path / "Logs",
        ocudu_docker=tmp_path,
        db=tmp_path / "seguridad_ue.db",
        control=True,
        ue_log_env=None,
    )


# --- ue.log: intentos de registro (lógica del portal de Edison) ------------------------------


def test_un_registro_correcto_tiene_sus_fases_rnti_e_ip():
    [i] = registros_ue.intentos(REGISTRO_OK, AHORA)
    assert (i.ok, i.causa, i.rnti, i.ip) == (True, "", "0x4601", "10.45.1.2")
    assert [n for n, _s in i.fases] == ["Búsqueda y acceso aleatorio", "Conexión RRC", "Registro y sesión PDU"]
    assert [s for _n, s in i.fases] == [1.2, 0.1, 0.6]


def test_un_rechazo_del_core_es_un_fallo_con_su_causa():
    lineas = [linea(20, "Sending Registration Request"), linea(19, "Received Registration Reject")]
    [i] = registros_ue.intentos(lineas, AHORA)
    assert i.ok is False and "Registration Reject" in i.causa
    assert i.fases[-1][0] == "Hasta el fallo"


def test_un_intento_sin_respuesta_cuenta_como_fallo_pasados_dos_minutos():
    lineas = [linea(200, "Sending Registration Request")]
    assert registros_ue.intentos(lineas, AHORA - timedelta(seconds=100)) == []
    [i] = registros_ue.intentos(lineas, AHORA)
    assert (i.ok, i.causa) == (False, "Sin respuesta en 2 minutos")


def test_imsi_dnn_y_ultimo_rnti_salen_de_la_configuracion_y_del_log(ajustes):
    assert registros_ue.imsi_de_config(ajustes.ue_config) == IMSI
    assert dnn_de_config(ajustes.ue_config) == "internet"
    assert ultimo_rnti(REGISTRO_OK) == "0x4601"
    assert registros_ue.imsi_de_config(Path("/no/existe.conf")) is None


def test_leer_devuelve_solo_el_final_de_un_log_grande(tmp_path):
    ruta = tmp_path / "ue.log"
    ruta.write_text("a" * 100 + "\n" + "fin\n", encoding="utf-8")
    assert registros_ue.leer(ruta, max_bytes=4) == ["fin"]
    assert registros_ue.leer(tmp_path / "no-existe.log") == []


def test_el_log_del_ue_sale_de_ue_zmq_conf_o_de_la_variable(ajustes, tmp_path):
    assert ajustes.ue_log == tmp_path / "ue.log"
    otro = AjustesSeguridad(ue_config=ajustes.ue_config, logs=tmp_path / "Logs", ue_log_env="/tmp/otro.log")
    assert otro.ue_log == Path("/tmp/otro.log")
    sin_conf = AjustesSeguridad(ue_config=tmp_path / "no.conf", logs=tmp_path / "Logs", ue_log_env=None)
    assert sin_conf.ue_log == tmp_path / "Logs" / "ue.log"


# --- WebSocket del gNB: tráfico por UE --------------------------------------------------------


class Reloj:
    def __init__(self, t: float = 1000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


def test_el_colector_lee_los_ues_de_la_muestra_real_del_gnb():
    reloj = Reloj()
    colector = ColectorUEs("ws://no-se-usa", reloj=reloj)
    assert colector.edad() is None and colector.ues() == []
    for mensaje in json.loads(MUESTRA.read_text(encoding="utf-8")):
        colector.procesar(mensaje)  # el primero no trae «cells» y se ignora
    [ue] = colector.ues()
    assert (ue.rnti, ue.ul_mbps, ue.dl_mbps) == ("0x4601", 0.0, 0.0)
    reloj.t += 6
    assert colector.ues() == []  # sin mensajes recientes el UE deja de listarse
    assert colector.edad() == 6


def test_el_colector_promedia_lo_actual_y_agrupa_la_serie_en_intervalos():
    reloj = Reloj(100.0)
    colector = ColectorUEs("ws://no-se-usa", reloj=reloj)
    for i in range(20):  # un mensaje por segundo, de t=100 a t=119
        reloj.t = 100.0 + i
        mbps = 1.0 if i < 10 else 3.0
        colector.procesar({"cells": [{"ue_list": [{"rnti": 17921, "ul_brate": mbps * 1e6, "dl_brate": 5e5}]}]})
    [ue] = colector.ues()
    assert ue.ul_mbps == 3.0 and ue.dl_mbps == 0.5
    assert ue.serie_ul == [(100.0, 1.0), (110.0, 3.0)]
    assert rnti_hex(17921) == "0x4601" and rnti_hex(None) is None


def test_un_ue_que_vuelve_a_conectarse_empieza_sin_historial():
    reloj = Reloj(100.0)
    colector = ColectorUEs("ws://no-se-usa", reloj=reloj)
    mensaje = {"cells": [{"ue_list": [{"rnti": 17921, "ul_brate": 2e7, "dl_brate": 0}]}]}
    for i in range(5):
        reloj.t = 100.0 + i
        colector.procesar(mensaje)
    reloj.t = 104.0 + 11  # 11 s sin aparecer: el UE se reinició
    colector.procesar({"cells": [{"ue_list": [{"rnti": 17921, "ul_brate": 1e6, "dl_brate": 0}]}]})
    [ue] = colector.ues()
    assert ue.serie_ul == [(110.0, 1.0)] and ue.ul_mbps == 1.0


# --- Historial en SQLite ----------------------------------------------------------------------


def test_el_historial_guarda_cada_intento_una_sola_vez(tmp_path):
    h = Historial(tmp_path / "h.db")
    intentos = registros_ue.intentos(REGISTRO_OK, AHORA)
    h.guardar_intentos(intentos, IMSI)
    h.guardar_intentos(intentos, IMSI)
    [r] = h.registros()
    assert (r["ok"], r["rnti"], r["ip"], r["imsi"], r["duracion_s"]) == (True, "0x4601", "10.45.1.2", IMSI, 1.9)
    assert r["inicio"] == "2026-12-02T09:59:30Z"
    assert [f["nombre"] for f in r["fases"]] == ["Búsqueda y acceso aleatorio", "Conexión RRC", "Registro y sesión PDU"]


def test_el_historial_guarda_eventos_y_bloqueos(tmp_path):
    h = Historial(tmp_path / "h.db", reloj=lambda: AHORA)
    h.evento("estado", "normal → sospechoso", ue="imsi-1")
    h.evento("accion", "bloquear: UE bloqueado", ue="imsi-1", resultado="ok")
    assert [e["detalle"] for e in h.eventos()] == ["bloquear: UE bloqueado", "normal → sospechoso"]
    h.bloquear(IMSI, "0x4601", "Exceso de subida")
    assert h.esta_bloqueado(IMSI) and h.bloqueados()[0]["motivo"] == "Exceso de subida"
    h.liberar(IMSI)
    assert not h.esta_bloqueado(IMSI) and not h.esta_bloqueado(None)


def test_el_historial_persiste_entre_reinicios(tmp_path):
    Historial(tmp_path / "h.db").bloquear(IMSI, None, "prueba")
    assert Historial(tmp_path / "h.db").esta_bloqueado(IMSI)


def test_sin_fichero_el_historial_vive_en_memoria():
    h = Historial(None)
    h.evento("control", "hola")
    assert h.disponible and h.eventos()[0]["detalle"] == "hola"


def test_si_la_base_de_datos_no_se_puede_abrir_el_historial_se_desactiva_con_su_motivo(tmp_path):
    (tmp_path / "fichero").write_text("no soy una carpeta", encoding="utf-8")
    h = Historial(tmp_path / "fichero" / "h.db")
    assert h.disponible is False and "No se puede usar" in h.motivo
    h.evento("control", "no rompe")  # se ignora sin lanzar errores
    assert h.eventos() == [] and h.esta_bloqueado(IMSI) is False


# --- Fuente real: une el tráfico del gNB, ue.log y los bloqueos ----------------------------


class ColectorFalso:
    def __init__(self, ues, conectado=True):
        self._ues, self._conectado = ues, conectado

    def ues(self):
        return self._ues

    def conectado(self):
        return self._conectado

    def edad(self):
        return 1.0 if self._conectado else None


def fuente(ajustes, ues, lineas, conectado=True, limitado=False):
    historial = Historial(None)
    real = FuenteReal(
        ajustes, ColectorFalso(ues, conectado), historial, leer_log=lambda _ruta: lineas, limitado=lambda: limitado
    )
    return real, historial


def trafico(rnti: str, ul: float = 1.0) -> TraficoUE:
    t0 = AHORA.timestamp() - 60
    return TraficoUE(rnti=rnti, ul_mbps=ul, dl_mbps=2.0, serie_ul=[(t0 + 10 * i, ul) for i in range(6)])


def test_la_fuente_real_reconoce_al_ue_del_laboratorio_por_su_c_rnti(ajustes):
    real, historial = fuente(ajustes, [trafico("0x4601"), trafico("0x4602")], REGISTRO_OK)
    lab, otro = real.observaciones(AHORA)
    assert (lab.id, lab.imsi, lab.ip, lab.dnn, lab.rnti) == (f"imsi-{IMSI}", IMSI, "10.45.1.2", "internet", "0x4601")
    assert (lab.registros_ultimo_min, lab.fallos_registro_ultimo_min, lab.controlable) == (1, 0, True)
    assert len(lab.serie_ul) == 6 and lab.serie_ul[0].ts.tzinfo is not None
    assert (otro.id, otro.imsi, otro.registros_ultimo_min, otro.controlable) == ("rnti-0x4602", None, None, False)
    assert len(historial.registros()) == 1 and real.avisos == []


def test_la_fuente_real_marca_el_limite_del_ue_del_laboratorio(ajustes):
    real, _h = fuente(ajustes, [trafico("0x4601")], REGISTRO_OK, limitado=True)
    assert real.observaciones(AHORA)[0].limitado is True


def test_un_ue_bloqueado_sigue_apareciendo_aunque_no_este_en_la_celda(ajustes):
    real, historial = fuente(ajustes, [], REGISTRO_OK)
    historial.bloquear(IMSI, "0x4601", "Tormenta de señalización")
    historial.bloquear("001010000000009", None, "Exceso de subida")
    lab, otro = real.observaciones(AHORA)
    assert (lab.id, lab.bloqueado, lab.controlable) == (f"imsi-{IMSI}", True, True)
    assert (otro.id, otro.bloqueado, otro.controlable) == ("imsi-001010000000009", True, True)


def test_un_ue_que_no_consigue_registrarse_aparece_con_sus_fallos(ajustes):
    lineas = []
    for i in range(4):
        lineas += [linea(50 - 10 * i, "Sending Registration Request"), linea(49 - 10 * i, "Registration Reject")]
    real, _h = fuente(ajustes, [], lineas)
    [lab] = real.observaciones(AHORA)
    assert (lab.registros_ultimo_min, lab.fallos_registro_ultimo_min, lab.ul_mbps) == (4, 4, None)


def test_la_fuente_real_explica_por_que_faltan_datos(ajustes):
    real, _h = fuente(ajustes, [], [], conectado=False)
    assert real.observaciones(AHORA) == []
    assert any("ue.log" in a for a in real.avisos)
    assert any("WebSocket" in a for a in real.avisos)


# --- Control del laboratorio con un equipo simulado -----------------------------------------


class Proceso:
    def __init__(self):
        self.vivo = True

    def poll(self):
        return None if self.vivo else 0

    def kill(self):
        self.vivo = False


IPERF_UDP = """[ ID] Interval           Transfer     Bitrate         Jitter    Lost/Total Datagrams
[  5]   0.00-30.00  sec  71.5 MBytes  20.0 Mbits/sec  0.000 ms  0/51772 (0%)  sender
[  5]   0.00-30.04  sec  70.9 MBytes  19.8 Mbits/sec  0.412 ms  259/51772 (0.5%)  receiver"""


class Equipo:
    """Simula lo que el laboratorio pregunta y cambia en el equipo, y apunta cada orden."""

    def __init__(self):
        self.vivos: set[str] = set()
        self.core = True
        self.ip_ue: str | None = None
        self.tbf = False
        self.ordenes: list[str] = []

    def sh(self, orden: str, timeout: float = 120):
        self.ordenes.append(orden)
        if orden.startswith("pgrep -x "):
            return (0, "123") if orden.split()[-1] in self.vivos else (1, "")
        if orden.startswith(("pkill -INT -x ", "pkill -KILL -x ")):
            nombre = orden.split()[-1]
            self.vivos.discard(nombre)
            if nombre == "srsue":
                self.ip_ue, self.tbf = None, False  # tun_srsue desaparece con el UE
            return 0, ""
        if orden.startswith("docker inspect"):
            return 0, "true" if self.core else "false"
        if orden == "ss -Sn":
            return 0, "ESTAB 0 0 10.53.1.1:38412 10.53.1.2:38412" if "gnb" in self.vivos else "State Recv-Q"
        if "ip -4 -o addr show tun_srsue" in orden:
            return (0, f"7: tun_srsue    inet {self.ip_ue}/24 scope global") if self.ip_ue else (1, "no existe")
        if "tc qdisc show" in orden:
            return 0, "qdisc tbf 8001: root refcnt 2 rate 1Mbit" if self.tbf else "qdisc fq_codel 0: root"
        if "tc qdisc replace" in orden:
            self.tbf = True
        if "tc qdisc del" in orden:
            self.tbf = False
        if " iperf3 -c " in orden:
            return 0, IPERF_UDP
        return 0, ""

    def lanzar(self, orden: str, consola: Path):
        self.ordenes.append(f"lanzar {orden}")
        nombre = orden.split()[0]
        if nombre == "gnb":
            consola.parent.mkdir(parents=True, exist_ok=True)
            with open(consola, "a", encoding="utf-8") as f:
                f.write("==== gNB started ===\n")
            self.vivos.add("gnb")
        elif nombre == "srsue":
            self.vivos.add("srsue")
            self.ip_ue = "10.45.1.2"
        return Proceso()

    def indice(self, texto: str) -> int:
        return next(i for i, o in enumerate(self.ordenes) if texto in o)


def laboratorio(ajustes, equipo, historial=None, reales=True, root=True):
    return Laboratorio(
        ajustes,
        historial or Historial(None),
        datos_reales=reales,
        sh=equipo.sh,
        lanzar_proceso=equipo.lanzar,
        dormir=lambda _s: None,
        es_root=lambda: root,
        en_segundo_plano=False,
    )


@pytest.mark.parametrize(
    "reales, control, root, texto",
    [
        (False, True, True, "NEMOTEL_SOURCE=real"),
        (True, False, True, "NEMOTEL_SEGURIDAD_CONTROL=1"),
        (True, True, False, "sudo"),
    ],
)
def test_sin_permiso_no_se_ejecuta_nada(ajustes, reales, control, root, texto):
    equipo = Equipo()
    lab = Laboratorio(
        AjustesSeguridad(**{**ajustes.__dict__, "control": control}),
        Historial(None),
        datos_reales=reales,
        sh=equipo.sh,
        lanzar_proceso=equipo.lanzar,
        es_root=lambda: root,
        en_segundo_plano=False,
    )
    assert texto in lab.motivo_desactivado()
    with pytest.raises(NoPermitido):
        lab.controlar(AccionLab.iniciar_ue)
    with pytest.raises(NoPermitido):
        lab.simular(Direccion.subida, Protocolo.udp, 20, 30)
    with pytest.raises(NoPermitido):
        lab.bloquear("imsi", IMSI, None, "prueba")
    assert equipo.ordenes == []


def test_iniciar_el_ue_sigue_la_secuencia_de_edison(ajustes):
    equipo, historial = Equipo(), Historial(None)
    lab = laboratorio(ajustes, equipo, historial)
    mensaje = lab.controlar(AccionLab.iniciar_ue)
    assert mensaje == "iniciar_ue: UE registrado con IP 10.45.1.2 y ruta por defecto creada"
    assert equipo.indice("lanzar gnb -c") < equipo.indice("lanzar srsue")
    assert equipo.indice("ip route replace 10.45.0.0/16 via 10.53.1.2") < equipo.indice("lanzar srsue")
    assert "ip netns exec ue1 ip route replace default via 10.45.1.1 dev tun_srsue" in equipo.ordenes
    [evento] = historial.eventos()
    assert (evento["tipo"], evento["resultado"]) == ("control", "ok")
    estado = lab.estado()
    assert (estado.core, estado.gnb, estado.n2, estado.ue, estado.ue_ip, estado.ocupado) == (
        True, True, True, True, "10.45.1.2", False,
    )


def test_con_zmq_un_segundo_ue_necesita_un_gnb_recien_arrancado(ajustes):
    equipo = Equipo()
    lab = laboratorio(ajustes, equipo)
    lab.controlar(AccionLab.iniciar_ue)
    equipo.ordenes.clear()
    lab.controlar(AccionLab.reiniciar_ue)
    assert equipo.indice("pkill -INT -x srsue") < equipo.indice("pkill -INT -x gnb") < equipo.indice("lanzar gnb")


def test_sin_core_el_gnb_no_se_inicia_y_el_error_queda_registrado(ajustes):
    equipo, historial = Equipo(), Historial(None)
    equipo.core = False
    lab = laboratorio(ajustes, equipo, historial)
    assert "el core no está en marcha" in lab.controlar(AccionLab.iniciar_gnb)
    assert historial.eventos()[0]["resultado"] == "error"
    assert not any(o.startswith("lanzar") for o in equipo.ordenes)
    assert lab.estado().ocupado is False  # el turno se libera aunque falle


def test_sin_la_red_de_metricas_el_gnb_no_se_inicia(ajustes):
    equipo = Equipo()
    original = equipo.sh
    equipo.sh = lambda orden, timeout=120: (1, "") if "172.19.1.1" in orden else original(orden, timeout)
    lab = laboratorio(ajustes, equipo)
    assert "falta la red de métricas" in lab.controlar(AccionLab.iniciar_gnb)


def test_solo_una_accion_a_la_vez(ajustes):
    lab = laboratorio(ajustes, Equipo())
    lab._ocupado.acquire()
    with pytest.raises(Ocupado):
        lab.controlar(AccionLab.parar_ue)


def test_bloquear_para_el_ue_e_impide_iniciarlo_hasta_liberarlo(ajustes):
    equipo, historial = Equipo(), Historial(None)
    lab = laboratorio(ajustes, equipo, historial)
    lab.controlar(AccionLab.iniciar_ue)
    assert "bloqueado" in lab.bloquear(f"imsi-{IMSI}", IMSI, "0x4601", "Exceso de subida")
    assert "srsue" not in equipo.vivos and historial.esta_bloqueado(IMSI)
    assert "está bloqueado" in lab.controlar(AccionLab.iniciar_ue)
    assert "srsue" not in equipo.vivos
    assert "UE registrado" in lab.liberar(f"imsi-{IMSI}", IMSI)
    assert "srsue" in equipo.vivos and not historial.esta_bloqueado(IMSI)
    eventos = historial.eventos()
    assert eventos[0]["tipo"] == "accion" and eventos[0]["ue"] == f"imsi-{IMSI}"


def test_limitar_pone_una_cola_en_la_subida_del_ue_y_liberar_la_quita(ajustes):
    equipo = Equipo()
    lab = laboratorio(ajustes, equipo)
    lab.controlar(AccionLab.iniciar_ue)
    assert lab.limitado() is False
    assert "limitada a 1 Mb/s" in lab.limitar(f"imsi-{IMSI}", IMSI)
    assert "ip netns exec ue1 tc qdisc replace dev tun_srsue root tbf rate 1mbit burst 32kbit latency 400ms" in equipo.ordenes
    assert lab.limitado() is True
    assert "límite de subida" in lab.liberar(f"imsi-{IMSI}", IMSI)
    assert lab.limitado() is False
    with pytest.raises(NoPosible):
        lab.liberar(f"imsi-{IMSI}", IMSI)  # ni bloqueado ni limitado


def test_solo_se_actua_sobre_el_ue_del_laboratorio(ajustes):
    lab = laboratorio(ajustes, Equipo())
    with pytest.raises(NoPosible):
        lab.bloquear("rnti-0x4602", None, "0x4602", "prueba")
    with pytest.raises(NoPosible):
        lab.limitar("imsi-001010000000009", "001010000000009")


def test_el_simulador_lanza_iperf3_desde_el_ue_y_resume_el_resultado(ajustes):
    equipo, historial = Equipo(), Historial(None)
    lab = laboratorio(ajustes, equipo, historial)
    with pytest.raises(NoPosible):
        lab.simular(Direccion.subida, Protocolo.udp, 20, 30)  # el UE aún no está conectado
    lab.controlar(AccionLab.iniciar_ue)
    assert lab.simular(Direccion.subida, Protocolo.udp, 20, 30) == "Simulando UDP de subida a 20 Mb/s durante 30 s"
    cliente = next(o for o in equipo.ordenes if " iperf3 -c " in o)
    assert cliente == "ip netns exec ue1 iperf3 -c 10.53.1.1 -p 5202 -t 30 -u -b 20M"
    assert any(o == "lanzar iperf3 -s -1 -p 5202" for o in equipo.ordenes)
    estado = lab.estado()
    assert estado.simulador_activo is False
    assert estado.simulador_mensaje == "Simulación terminada: 19.8 Mbits/sec, pérdida 0.5%"
    assert [e["tipo"] for e in historial.eventos()][:2] == ["simulador", "simulador"]


def test_el_simulador_en_tcp_de_bajada_usa_el_modo_inverso(ajustes):
    equipo = Equipo()
    lab = laboratorio(ajustes, equipo)
    lab.controlar(AccionLab.iniciar_ue)
    lab.simular(Direccion.bajada, Protocolo.tcp, 20, 10)
    cliente = next(o for o in equipo.ordenes if " iperf3 -c " in o)
    assert cliente.endswith("-t 10 -R") and " -u " not in cliente


def test_el_simulador_rechaza_valores_fuera_de_rango(ajustes):
    lab = laboratorio(ajustes, Equipo())
    for mbps, segundos in [(0, 30), (101, 30), (20, 4), (20, 301)]:
        with pytest.raises(NoPosible):
            lab.simular(Direccion.subida, Protocolo.udp, mbps, segundos)


def test_parar_el_simulador_no_se_mata_a_si_mismo(ajustes):
    equipo = Equipo()
    lab = laboratorio(ajustes, equipo)
    lab.parar_simulacion()
    assert "pkill -f '[i]perf3 .*-p 5202'" in equipo.ordenes


def test_con_sudo_la_virgulilla_es_la_carpeta_del_usuario(monkeypatch, tmp_path):
    from app.modules.seguridad_ue import ajustes as modulo

    monkeypatch.setattr(modulo, "carpeta_personal", lambda: tmp_path / "jacob")
    monkeypatch.setenv("NEMOTEL_LAB_DIR", "~/ARM")
    monkeypatch.delenv("NEMOTEL_GNB_CONFIG", raising=False)
    assert modulo.get_ajustes().gnb_config == tmp_path / "jacob" / "ARM" / "Config" / "gnb_zmq.yaml"


# --- Sesiones guardadas por lab.sh ------------------------------------------------------------


def guardar_sesion(carpeta: Path, nombre: str, lineas: list[str]) -> Path:
    import gzip

    sesion = carpeta / nombre
    sesion.mkdir(parents=True)
    with gzip.open(sesion / "ue.log.gz", "wt", encoding="utf-8") as f:
        f.write("\n".join(lineas) + "\n")
    (sesion / "gnb_consola.log.gz").write_bytes(gzip.compress(b"gNB started\nConnected to AMF\n"))
    (sesion / "ue_zmq.conf").write_text(f"[usim]\nimsi = {IMSI}\n", encoding="utf-8")
    return sesion


RECHAZO = [linea(20, "Sending Registration Request"), linea(19, "[E] Received Registration Reject")]


def test_las_sesiones_guardadas_se_listan_con_su_resumen(tmp_path):
    from app.modules.seguridad_ue.archivo import Archivo

    guardar_sesion(tmp_path, "2026-12-02_180000", REGISTRO_OK)
    guardar_sesion(tmp_path, "2026-12-03_203612", REGISTRO_OK + RECHAZO)
    (tmp_path / "no-es-una-sesion").mkdir()
    archivo = Archivo(tmp_path)
    assert archivo.ids() == ["2026-12-03_203612", "2026-12-02_180000"]
    assert [n for n, _b in archivo.ficheros("2026-12-03_203612")] == ["gnb_consola.log.gz", "ue.log.gz", "ue_zmq.conf"]
    resumen = archivo.resumen("2026-12-03_203612")
    assert [i.ok for i in resumen.intentos] == [True, False] and resumen.problemas == 1
    assert archivo.imsi("2026-12-03_203612") == IMSI
    assert Archivo(tmp_path / "no-existe").ids() == []


def test_los_ficheros_de_una_sesion_se_leen_filtrados(tmp_path):
    from app.modules.seguridad_ue.archivo import Archivo

    guardar_sesion(tmp_path, "2026-12-03_203612", REGISTRO_OK + RECHAZO)
    archivo = Archivo(tmp_path)
    todas, total = archivo.lineas("2026-12-03_203612", "ue.log.gz")
    assert total == 6 and todas[0] == REGISTRO_OK[0]
    assert archivo.lineas("2026-12-03_203612", "ue.log.gz", solo_problemas=True) == ([RECHAZO[1]], 1)
    assert archivo.lineas("2026-12-03_203612", "ue.log.gz", buscar="ip: 10.45")[1] == 1
    assert archivo.lineas("2026-12-03_203612", "ue.log.gz", limite=2) == (RECHAZO, 6)
    assert archivo.lineas("2026-12-03_203612", "ue_zmq.conf")[0][1] == f"imsi = {IMSI}"


@pytest.mark.parametrize(
    "sesion, fichero",
    [("2026-12-03_203612", "../../secreto"), ("..", "ue.log.gz"), ("2026-12-03_203612", "no-existe.log"), ("x", "y")],
)
def test_no_se_puede_leer_fuera_de_las_sesiones(tmp_path, sesion, fichero):
    from app.modules.seguridad_ue.archivo import Archivo

    guardar_sesion(tmp_path / "old", "2026-12-03_203612", REGISTRO_OK)
    (tmp_path / "secreto").write_text("no", encoding="utf-8")
    assert Archivo(tmp_path / "old").lineas(sesion, fichero) is None


def test_los_registros_de_las_sesiones_guardadas_pasan_al_historial_sin_duplicarse(tmp_path):
    from app.modules.seguridad_ue.archivo import Archivo

    guardar_sesion(tmp_path, "2026-12-03_203612", REGISTRO_OK + RECHAZO)
    archivo, historial = Archivo(tmp_path), Historial(None)
    for _ in range(2):  # en directo y desde la sesión guardada: el mismo intento solo una vez
        historial.guardar_intentos(registros_ue.intentos(REGISTRO_OK, AHORA), IMSI)
        historial.guardar_intentos(archivo.resumen("2026-12-03_203612").intentos, archivo.imsi("2026-12-03_203612"))
    assert [r["ok"] for r in historial.registros()] == [False, True]


# --- Secuencia de arranque con tiempos (T24) ----------------------------------------------------


class RelojLab:
    """Reloj falso: solo avanza cuando el laboratorio «duerme» (espera un segundo entre comprobaciones)."""

    def __init__(self):
        self.t = AHORA

    def __call__(self):
        return self.t

    def dormir(self, segundos):
        self.t += timedelta(seconds=segundos)


class EquipoLento(Equipo):
    """Como Equipo, pero el gNB tarda 4 s en escribir «gNB started», N2 llega 1 s después y el UE
    tarda 6 s en tener IP. Así cada paso de la secuencia tiene su duración."""

    def __init__(self, reloj):
        super().__init__()
        self.reloj = reloj
        self.lanzado: dict[str, datetime] = {}
        self.consola: Path | None = None
        self.ping_ok = True

    def sh(self, orden, timeout=120):
        if orden == "ss -Sn":
            listo = "gnb" in self.vivos and self.reloj.t >= self.lanzado["gnb"] + timedelta(seconds=5)
            self.ordenes.append(orden)
            return 0, "ESTAB 0 0 10.53.1.1:38412 10.53.1.2:38412" if listo else "State Recv-Q"
        if "ip -4 -o addr show tun_srsue" in orden and "srsue" in self.lanzado:
            if self.reloj.t < self.lanzado["srsue"] + timedelta(seconds=6):
                self.ordenes.append(orden)
                return 1, "no existe"
        if " ping -c 1 " in orden:
            self.ordenes.append(orden)
            return (0, "1 received") if self.ping_ok else (1, "100% packet loss")
        return super().sh(orden, timeout)

    def lanzar(self, orden, consola):
        nombre = orden.split()[0]
        self.lanzado[nombre] = self.reloj.t
        self.ordenes.append(f"lanzar {orden}")
        if nombre == "gnb":
            self.consola = consola
            self.escrito = False
            consola.parent.mkdir(parents=True, exist_ok=True)
            consola.touch()
        self.vivos.add(nombre)
        if nombre == "srsue":
            self.ip_ue = "10.45.1.2"
        return Proceso()


def laboratorio_lento(ajustes, historial=None):
    reloj = RelojLab()
    equipo = EquipoLento(reloj)
    original = reloj.dormir

    def dormir(segundos):
        original(segundos)
        # el gNB escribe «gNB started» a los 4 s de lanzarse
        if equipo.consola and not equipo.escrito and reloj.t >= equipo.lanzado["gnb"] + timedelta(seconds=4):
            with open(equipo.consola, "a", encoding="utf-8") as f:
                f.write("==== gNB started ===\n")
            equipo.escrito = True

    lab = Laboratorio(
        ajustes, historial or Historial(None), datos_reales=True, sh=equipo.sh, lanzar_proceso=equipo.lanzar,
        dormir=dormir, es_root=lambda: True, en_segundo_plano=False, reloj=reloj,
    )
    return lab, equipo, reloj


def pasos(secuencia):
    return {p.id: p for p in secuencia.pasos}


def test_iniciar_el_ue_apunta_cada_paso_con_su_tiempo_y_el_total(ajustes):
    lab, equipo, reloj = laboratorio_lento(ajustes)
    lab.controlar(AccionLab.iniciar_ue)
    sec = lab.estado().secuencia
    assert sec.estado == "ok" and sec.accion == "iniciar_ue"
    assert [p.id for p in sec.pasos] == ["parar", "gnb", "gnb_started", "n2", "red", "ue", "ip", "tunel", "ping"]
    p = pasos(sec)
    assert p["parar"].estado == "omitido"  # no había nada en marcha
    assert all(p[i].estado == "ok" for i in ("gnb", "gnb_started", "n2", "red", "ue", "ip", "tunel", "ping"))
    assert p["gnb_started"].duracion_s == 4 and p["n2"].duracion_s == 1 and p["ip"].duracion_s == 6
    # el total incluye los 2 s de margen tras N2; cada paso dice cuándo terminó desde el inicio
    assert sec.total_s == 13 and p["ping"].desde_inicio_s == 13
    assert p["n2"].desde_inicio_s == 5 and p["ip"].desde_inicio_s == 13
    assert sec.inicio == AHORA and sec.fin == AHORA + timedelta(seconds=13)


def test_la_secuencia_se_ve_en_curso_mientras_se_ejecuta(ajustes):
    lab, equipo, reloj = laboratorio_lento(ajustes)
    vistas = []
    original = equipo.sh

    def sh(orden, timeout=120):
        if "ip -4 -o addr show tun_srsue" in orden and lab._sec_activa is not None:
            vistas.append(lab.secuencia())
        return original(orden, timeout)

    equipo.sh = sh
    lab._sh = sh
    lab.controlar(AccionLab.iniciar_ue)
    en_curso = vistas[0]
    assert en_curso.estado == "en_curso"
    estados = {p.id: p.estado for p in en_curso.pasos}
    assert estados["n2"] == "ok" and estados["ip"] == "en_curso" and estados["tunel"] == "pendiente"


def test_si_el_ue_no_obtiene_ip_el_paso_queda_en_error_y_lo_demas_sin_ejecutar(ajustes):
    lab, equipo, reloj = laboratorio_lento(ajustes)
    equipo.lanzado["srsue"] = AHORA + timedelta(days=1)  # la IP no llega nunca

    def lanzar(orden, consola, original=equipo.lanzar):
        r = original(orden, consola)
        if orden.startswith("srsue"):
            equipo.lanzado["srsue"] = AHORA + timedelta(days=1)
        return r

    lab._lanzar = lanzar
    assert "el UE no obtuvo IP en 90 s" in lab.controlar(AccionLab.iniciar_ue)
    sec = lab.estado().secuencia
    p = pasos(sec)
    assert sec.estado == "error" and "no obtuvo IP" in sec.mensaje
    assert p["ip"].estado == "error" and p["ip"].duracion_s == 90
    assert (p["tunel"].estado, p["ping"].estado) == ("pendiente", "pendiente")


def test_sin_core_la_secuencia_falla_sin_lanzar_nada(ajustes):
    lab, equipo, reloj = laboratorio_lento(ajustes)
    equipo.core = False
    lab.controlar(AccionLab.iniciar_gnb)
    sec = lab.estado().secuencia
    assert sec.estado == "error" and "core" in sec.mensaje
    assert [p.estado for p in sec.pasos] == ["pendiente", "pendiente", "pendiente"]


def test_un_ping_que_falla_es_un_aviso_y_el_arranque_sale_bien(ajustes):
    lab, equipo, reloj = laboratorio_lento(ajustes)
    equipo.ping_ok = False
    lab.controlar(AccionLab.iniciar_ue)
    sec = lab.estado().secuencia
    assert sec.estado == "ok" and pasos(sec)["ping"].estado == "aviso"


def test_la_ultima_secuencia_se_conserva_hasta_el_siguiente_intento_y_tras_reiniciar(ajustes, tmp_path):
    historial = Historial(tmp_path / "h.db")
    lab, equipo, reloj = laboratorio_lento(ajustes, historial)
    lab.controlar(AccionLab.iniciar_ue)
    primera = lab.estado().secuencia
    reloj.dormir(60)
    assert lab.estado().secuencia == primera  # sigue ahí mientras no haya otro intento
    # El backend se reinicia: la última secuencia sale del historial
    otro, _e, _r = laboratorio_lento(ajustes, Historial(tmp_path / "h.db"))
    assert otro.estado().secuencia == primera
    # Un intento nuevo la sustituye
    lab.controlar(AccionLab.reiniciar_ue)
    segunda = lab.estado().secuencia
    assert segunda.accion == "reiniciar_ue" and segunda.inicio > primera.inicio
    assert pasos(segunda)["parar"].estado == "ok"  # esta vez sí había UE y gNB que parar
    assert [s["accion"] for s in historial.secuencias()] == ["reiniciar_ue", "iniciar_ue"]


def test_reiniciar_el_gnb_con_ue_no_pierde_el_paso_de_parar(ajustes):
    lab, equipo, reloj = laboratorio_lento(ajustes)
    lab.controlar(AccionLab.iniciar_ue)
    lab.controlar(AccionLab.reiniciar_gnb)
    sec = lab.estado().secuencia
    p = pasos(sec)
    assert sec.accion == "reiniciar_gnb" and sec.estado == "ok"
    assert p["parar"].estado == "ok" and p["gnb_started"].estado == "ok" and p["ip"].estado == "ok"


def test_parar_no_crea_secuencia(ajustes):
    lab, equipo, reloj = laboratorio_lento(ajustes)
    lab.controlar(AccionLab.parar_ue)
    assert lab.estado().secuencia is None


def test_las_secuencias_de_ejemplo_cumplen_el_contrato():
    from app.modules.seguridad_ue.collectors import mock
    from app.modules.seguridad_ue.schemas import Secuencia

    ejemplos = [Secuencia(**s) for s in mock.secuencias_ejemplo(AHORA)]
    assert [s.estado for s in ejemplos] == ["ok", "ok", "error", "ok"]
    for s in ejemplos:
        if s.estado == "ok":
            assert s.total_s == pytest.approx(sum(p.duracion_s or 0 for p in s.pasos), abs=0.05)


# --- Levantar y detener todo (T15) ----------------------------------------------------------------


class EquipoTodo(Equipo):
    """Equipo con el core y la monitorización parados al principio: docker compose los arranca."""

    def __init__(self):
        super().__init__()
        self.core = False
        self.metricas = False
        self.nat: list[str] = []
        self.iperf = False

    def sh(self, orden, timeout=120):
        if orden.endswith("docker compose up -d 5gc"):
            self.ordenes.append(orden)
            self.core = True
            return 0, ""
        if "docker compose -f docker-compose.ui.yml up -d" in orden:
            self.ordenes.append(orden)
            self.metricas = True
            return 0, ""
        if "grep -qw 172.19.1.1" in orden:
            self.ordenes.append(orden)
            return (0, "") if self.metricas else (1, "")
        if orden.endswith("docker compose down") or "docker compose -f docker-compose.ui.yml down" in orden:
            self.ordenes.append(orden)
            self.core = self.core and "ui.yml" in orden
            self.metricas = False
            return 0, ""
        if orden.startswith("docker ps"):
            self.ordenes.append(orden)
            return 0, "open5gs_5gc\ntelegraf\ngrafana"
        if orden == "ip route show default":
            self.ordenes.append(orden)
            return 0, "default via 192.168.1.1 dev enp0s3 proto dhcp"
        if orden.startswith("iptables -t nat -C"):
            self.ordenes.append(orden)
            return (0, "") if self.nat else (1, "")
        if orden.startswith("iptables -t nat -A"):
            self.nat.append(orden.split(" -o ")[1].split()[0])
        if orden.startswith("iptables -t nat -D"):
            self.nat.clear()
        if orden.startswith("pgrep -f '[i]perf3"):
            self.ordenes.append(orden)
            return (0, "999") if self.iperf else (1, "")
        return super().sh(orden, timeout)


@pytest.fixture()
def con_ocudu(ajustes, tmp_path):
    (tmp_path / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
    (tmp_path / "docker-compose.ui.yml").write_text("services: {}\n", encoding="utf-8")
    return ajustes


def test_levantar_todo_arranca_core_metricas_gnb_ue_telegraf_y_nat_en_orden(con_ocudu):
    equipo = EquipoTodo()
    lab = laboratorio(con_ocudu, equipo)
    mensaje = lab.controlar(AccionLab.levantar_todo)
    assert "laboratorio levantado" in mensaje and "10.45.1.2" in mensaje
    orden = [
        "docker compose up -d 5gc", "docker compose -f docker-compose.ui.yml up -d", "lanzar gnb -c",
        "lanzar srsue", "ip route replace default via 10.45.1.1", "docker restart telegraf", "iptables -t nat -A",
    ]
    indices = [equipo.indice(t) for t in orden]
    assert indices == sorted(indices)
    sec = lab.estado().secuencia
    assert sec.accion == "levantar_todo" and sec.estado == "ok"
    estados = {p.id: p.estado for p in sec.pasos}
    assert [p.id for p in sec.pasos][:2] == ["core", "monitorizacion"]
    assert all(estados[i] == "ok" for i in ("core", "monitorizacion", "gnb_started", "n2", "ip", "tunel", "telegraf", "nat"))
    assert equipo.nat == ["enp0s3"]


def test_levantar_todo_no_toca_lo_que_ya_estaba_en_marcha(con_ocudu):
    equipo = EquipoTodo()
    equipo.core, equipo.metricas, equipo.nat = True, True, ["enp0s3"]
    lab = laboratorio(con_ocudu, equipo)
    lab.controlar(AccionLab.levantar_todo)
    assert not any("docker compose" in o and "up -d" in o for o in equipo.ordenes)
    estados = {p.id: (p.estado, p.detalle) for p in lab.estado().secuencia.pasos}
    assert estados["core"] == ("omitido", "ya estaba en marcha")
    assert estados["monitorizacion"] == ("omitido", "ya estaba en marcha")
    assert estados["nat"] == ("ok", "ya estaba, por enp0s3")


def test_levantar_todo_sin_carpeta_de_ocudu_falla_en_el_core_con_un_mensaje_claro(ajustes, tmp_path):
    lab = laboratorio(AjustesSeguridad(**{**ajustes.__dict__, "ocudu_docker": tmp_path / "no-existe"}), EquipoTodo())
    assert "NEMOTEL_OCUDU_DOCKER" in lab.controlar(AccionLab.levantar_todo)
    sec = lab.estado().secuencia
    estados = {p.id: p.estado for p in sec.pasos}
    assert sec.estado == "error" and estados["core"] == "error" and estados["gnb"] == "pendiente"


def test_detener_todo_para_ue_gnb_y_simulador_y_guarda_la_sesion_sin_tocar_el_core(con_ocudu):
    equipo = EquipoTodo()
    lab = laboratorio(con_ocudu, equipo)
    lab.controlar(AccionLab.levantar_todo)
    (con_ocudu.logs / "ue_consola.log").write_text("UE attached\n", encoding="utf-8")
    Path(con_ocudu.ue_log).write_text("2026-12-02T10:00:00.000000 [NAS5G  ] [I] Sending Registration Request\n")
    equipo.iperf = True
    equipo.ordenes.clear()
    mensaje = lab.controlar(AccionLab.detener_todo)
    assert "simulador parado" in mensaje and "UE y gNB parados" in mensaje and "logs guardados" in mensaje
    assert equipo.indice("pkill -f '[i]perf3") < equipo.indice("pkill -INT -x srsue") < equipo.indice("pkill -INT -x gnb")
    assert equipo.core is True and not any("docker compose" in o for o in equipo.ordenes)
    assert equipo.nat == []  # el NAT que puso «Levantar todo» se quita
    [sesion] = list(con_ocudu.archivo.iterdir())
    assert {f.name for f in sesion.iterdir()} >= {"ue.log.gz", "ue_consola.log.gz", "gnb_consola.log.gz", "ue_zmq.conf"}
    assert (con_ocudu.logs / "ue_consola.log").read_text() == ""  # la consola se vacía, como en lab.sh
    # Parar otra vez no guarda la misma sesión dos veces
    assert "no había logs nuevos" in lab.controlar(AccionLab.detener_todo)


def test_detener_todo_y_core_lo_quita_todo_como_lab_sh_stop(con_ocudu):
    equipo = EquipoTodo()
    lab = laboratorio(con_ocudu, equipo)
    lab.controlar(AccionLab.levantar_todo)
    mensaje = lab.controlar(AccionLab.detener_todo_y_core)
    assert "core y Grafana parados" in mensaje
    assert equipo.indice("docker compose -f docker-compose.ui.yml down") < equipo.indice("docker compose down")
    assert "ip netns del ue1" in equipo.ordenes and "ip route del 10.45.0.0/16" in equipo.ordenes


def test_guardar_sesion_usa_el_formato_de_lab_sh_y_conserva_las_ultimas(tmp_path):
    import gzip
    import os

    from app.modules.seguridad_ue.archivo import Archivo, guardar_sesion

    logs = tmp_path / "Logs"
    logs.mkdir()
    ue = logs / "ue.log"
    for n in range(3):
        ue.write_text(f"sesion {n}\n", encoding="utf-8")
        os.utime(ue, (1_765_000_000 + 100 * n, 1_765_000_000 + 100 * n))
        guardar_sesion(logs / "old", logs, [(ue, "ue.log")], [], conservar=2)
    sesiones = Archivo(logs / "old").ids()
    assert len(sesiones) == 2  # solo las 2 más recientes
    assert gzip.decompress((logs / "old" / sesiones[0] / "ue.log.gz").read_bytes()) == b"sesion 2\n"
    assert (logs / ".last_saved").read_text().strip() == str(1_765_000_200)
