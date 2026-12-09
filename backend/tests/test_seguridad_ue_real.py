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
