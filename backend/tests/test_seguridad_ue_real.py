"""Pruebas de la parte real del módulo Seguridad UE, sin laboratorio: el log de srsue, el
WebSocket del gNB, la fuente real, el historial en SQLite, las acciones sobre el UE y sus evidencias.

El equipo se simula (procesos, docker, ss, ip netns, tc, iperf3 y scripts/lab.sh), así que se pueden
comprobar las acciones sin sudo y sin lanzar nada. Arrancar y parar el laboratorio es del módulo
Laboratorio (test_lab_sh.py y test_laboratorio.py).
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
from app.modules.seguridad_ue.acciones import Acciones, NoPermitido, NoPosible, Ocupado
from app.modules.laboratorio.terminal import Lanzamiento
from app.modules.seguridad_ue.lab_terminal import LabTerminal
from app.modules.seguridad_ue.schemas import Direccion, Protocolo
from app.modules.seguridad_ue.simulador_terminal import SimuladorTerminal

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


# --- Acciones sobre el UE con un equipo simulado ---------------------------------------------------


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

LAB_SH = Path("/repo/scripts/lab.sh")


class Equipo:
    """Simula lo que las acciones preguntan y cambian en el equipo, y apunta cada orden."""

    def __init__(self, ue_en_marcha: bool = True):
        self.vivos: set[str] = {"gnb", "srsue"} if ue_en_marcha else {"gnb"}
        self.ip_ue: str | None = "10.45.1.2" if ue_en_marcha else None
        self.tbf = False
        self.ordenes: list[str] = []

    def sh(self, orden: str, timeout: float = 120):
        self.ordenes.append(orden)
        if orden.startswith(f"{LAB_SH} parar_ue"):
            self.vivos.discard("srsue")
            self.ip_ue, self.tbf = None, False
            return 0, "✔ UE ue1 detenido"
        if orden.startswith(f"{LAB_SH} iniciar_ue"):
            self.vivos.add("srsue")
            self.ip_ue = "10.45.1.2"
            return 0, "✔ UE ue1 registrado con IP 10.45.1.2 y ruta por defecto creada"
        if orden.startswith("pgrep -x "):
            return (0, "123") if orden.split()[-1] in self.vivos else (1, "")
        if orden.startswith("docker inspect"):
            return 0, "true"
        if orden == "ss -Sn":
            return 0, "ESTAB 0 0 10.53.1.1:38412 10.53.1.2:38412"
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
        return Proceso()


def acciones(ajustes, equipo, historial=None, reales=True, root=True):
    return Acciones(
        ajustes,
        historial or Historial(None),
        datos_reales=reales,
        sh=equipo.sh,
        lanzar_proceso=equipo.lanzar,
        dormir=lambda _s: None,
        es_root=lambda: root,
        en_segundo_plano=False,
        lab_sh=LAB_SH,
    )


@pytest.mark.parametrize(
    "reales, control, root, texto",
    [
        (False, True, True, "scripts/arrancar.sh (sin --mock)"),
        (True, False, True, "sin el control activado"),
        (True, True, False, "sesión gráfica"),
    ],
)
def test_sin_permiso_no_se_ejecuta_nada(ajustes, reales, control, root, texto):
    equipo = Equipo()
    lab = Acciones(
        AjustesSeguridad(**{**ajustes.__dict__, "control": control}),
        Historial(None),
        datos_reales=reales,
        sh=equipo.sh,
        lanzar_proceso=equipo.lanzar,
        es_root=lambda: root,
        en_segundo_plano=False,
    )
    assert texto in lab.motivo_desactivado()
    with pytest.raises(NoPermitido):  # sin sudo se usa la terminal, y en las pruebas no hay pantalla
        lab.simular(Direccion.subida, Protocolo.udp, 20, 30)
    with pytest.raises(NoPermitido):
        lab.bloquear("imsi", IMSI, None, "prueba")
    assert equipo.ordenes == []


def test_solo_una_accion_a_la_vez(ajustes):
    lab = acciones(ajustes, Equipo())
    lab._ocupado.acquire()
    with pytest.raises(Ocupado):
        lab.limitar(f"imsi-{IMSI}", IMSI)


def test_bloquear_para_el_ue_con_lab_sh_y_liberar_lo_vuelve_a_iniciar(ajustes):
    equipo, historial = Equipo(), Historial(None)
    lab = acciones(ajustes, equipo, historial)
    assert "bloqueado" in lab.bloquear(f"imsi-{IMSI}", IMSI, "0x4601", "Exceso de subida")
    assert f"{LAB_SH} parar_ue ue1 < /dev/null" in equipo.ordenes
    assert "srsue" not in equipo.vivos and historial.esta_bloqueado(IMSI)
    assert "vuelto a iniciar" in lab.liberar(f"imsi-{IMSI}", IMSI)
    assert f"{LAB_SH} iniciar_ue ue1 < /dev/null" in equipo.ordenes
    assert "srsue" in equipo.vivos and not historial.esta_bloqueado(IMSI)
    eventos = historial.eventos()
    assert eventos[0]["tipo"] == "accion" and eventos[0]["ue"] == f"imsi-{IMSI}"


def test_cada_accion_guarda_sus_ordenes_y_lo_que_la_motivo_como_evidencias(ajustes):
    from app.core.evidencia import Evidencia

    equipo, historial = Equipo(), Historial(None)
    motivo = Evidencia.de_log("/lab/Logs/ue.log", 812, "… Registration Reject", nota="fallo de registro")
    acciones(ajustes, equipo, historial).bloquear(f"imsi-{IMSI}", IMSI, "0x4601", "Fallos de registro", [motivo])
    [evento] = historial.eventos()
    tipos = [e["tipo"] for e in evento["evidencias"]]
    assert tipos[0] == "log" and evento["evidencias"][0]["linea"] == 812  # lo que la motivó, primero
    orden = next(e for e in evento["evidencias"] if e["tipo"] == "orden")
    assert orden["orden"].startswith(f"{LAB_SH} parar_ue") and "UE ue1 detenido" in orden["texto"]
    assert "código 0" in orden["nota"]


def test_una_orden_que_falla_deja_el_error_y_su_salida_en_el_historial(ajustes):
    class Falla(Equipo):
        def sh(self, orden, timeout=120):
            if " tc qdisc replace " in f" {orden} ":
                self.ordenes.append(orden)
                return 2, "RTNETLINK answers: Operation not permitted"
            return super().sh(orden, timeout)

    historial = Historial(None)
    assert "error" in acciones(ajustes, Falla(), historial).limitar(f"imsi-{IMSI}", IMSI)
    [evento] = historial.eventos()
    assert evento["resultado"] == "error"
    assert "Operation not permitted" in evento["evidencias"][0]["texto"] and "código 2" in evento["evidencias"][0]["nota"]


def test_limitar_pone_una_cola_en_la_subida_del_ue_y_liberar_la_quita(ajustes):
    equipo = Equipo()
    lab = acciones(ajustes, equipo)
    assert lab.limitado() is False
    assert "limitada a 1 Mb/s" in lab.limitar(f"imsi-{IMSI}", IMSI)
    assert "ip netns exec ue1 tc qdisc replace dev tun_srsue root tbf rate 1mbit burst 32kbit latency 400ms" in equipo.ordenes
    assert lab.limitado() is True and lab.estado().limitado is True
    assert "límite de subida" in lab.liberar(f"imsi-{IMSI}", IMSI)
    assert lab.limitado() is False
    with pytest.raises(NoPosible):
        lab.liberar(f"imsi-{IMSI}", IMSI)  # ni bloqueado ni limitado


def test_solo_se_actua_sobre_el_ue_del_laboratorio(ajustes):
    lab = acciones(ajustes, Equipo())
    with pytest.raises(NoPosible):
        lab.bloquear("rnti-0x4602", None, "0x4602", "prueba")
    with pytest.raises(NoPosible):
        lab.limitar("imsi-001010000000009", "001010000000009")


def test_el_estado_es_solo_lectura(ajustes):
    equipo = Equipo()
    e = acciones(ajustes, equipo).estado()
    assert (e.habilitado, e.core, e.gnb, e.n2, e.ue, e.ue_ip) == (True, True, True, True, True, "10.45.1.2")
    assert not any(o.startswith(str(LAB_SH)) or "replace" in o for o in equipo.ordenes)


def test_el_simulador_lanza_iperf3_desde_el_ue_y_resume_el_resultado(ajustes):
    historial = Historial(None)
    with pytest.raises(NoPosible):
        acciones(ajustes, Equipo(ue_en_marcha=False)).simular(Direccion.subida, Protocolo.udp, 20, 30)
    equipo = Equipo()
    lab = acciones(ajustes, equipo, historial)
    assert lab.simular(Direccion.subida, Protocolo.udp, 20, 30) == "Simulando UDP de subida a 20 Mb/s durante 30 s"
    cliente = next(o for o in equipo.ordenes if " iperf3 -c " in o)
    assert cliente == "ip netns exec ue1 iperf3 -c 10.53.1.1 -p 5202 -t 30 -u -b 20M"
    assert any(o == "lanzar iperf3 -s -1 -p 5202" for o in equipo.ordenes)
    estado = lab.estado()
    assert estado.simulador_activo is False
    assert estado.simulador_mensaje == "Simulación terminada: 19.8 Mbits/sec, pérdida 0.5%"
    eventos = historial.eventos()
    assert [e["tipo"] for e in eventos][:2] == ["simulador", "simulador"]
    assert "receiver" in eventos[0]["evidencias"][0]["texto"]  # la salida de iperf3, como evidencia


def test_el_simulador_en_tcp_de_bajada_usa_el_modo_inverso(ajustes):
    equipo = Equipo()
    acciones(ajustes, equipo).simular(Direccion.bajada, Protocolo.tcp, 20, 10)
    cliente = next(o for o in equipo.ordenes if " iperf3 -c " in o)
    assert cliente.endswith("-t 10 -R") and " -u " not in cliente


def test_el_simulador_rechaza_valores_fuera_de_rango(ajustes):
    lab = acciones(ajustes, Equipo())
    for mbps, segundos in [(0, 30), (101, 30), (20, 4), (20, 301)]:
        with pytest.raises(NoPosible):
            lab.simular(Direccion.subida, Protocolo.udp, mbps, segundos)


def test_parar_el_simulador_no_se_mata_a_si_mismo(ajustes):
    equipo = Equipo()
    acciones(ajustes, equipo).parar_simulacion()
    assert "pkill -f '[i]perf3 .*-p 5202'" in equipo.ordenes


# --- Simulador sin sudo en el portal: la contraseña se pide en una terminal (scripts/simular.sh) ---


class Terminal:
    """Hace de terminal: apunta con qué se abre y escribe los estados que escribiría el script."""

    def __init__(self, carpeta: Path, estados: list[dict], ok: bool = True):
        self.carpeta, self.estados, self.ok = carpeta, estados, ok
        self.abiertas: list[list[str]] = []
        self.ahora = 0.0

    def abrir(self, script: Path, argumentos: list[str]):
        assert script.name == "simular.sh" and script.is_file()
        self.abiertas.append(argumentos)
        return Lanzamiento(self.ok, "introduce tu contraseña" if self.ok else "No se pudo abrir ninguna terminal")

    def avanzar(self, _segundos: float) -> None:
        self.ahora += 1
        if self.estados:
            datos = {"pid": 1, "inicio": "2999-01-01T00:00:00Z", "descripcion": "UDP", "orden": "iperf3 -c x", **self.estados.pop(0)}
            (self.carpeta / "simulador.json").write_text(json.dumps(datos), encoding="utf-8")

    def simulador(self, vivo: bool = True) -> SimuladorTerminal:
        return SimuladorTerminal(self.carpeta, abrir=self.abrir, no_disponible=lambda _s: None,
                                 vivo=lambda _pid: vivo, reloj=lambda: self.ahora)


def con_terminal(ajustes, term, equipo=None, historial=None, vivo=True):
    equipo = equipo or Equipo()
    return Acciones(AjustesSeguridad(**{**ajustes.__dict__, "control": False}), historial or Historial(None),
                    datos_reales=True, sh=equipo.sh, lanzar_proceso=equipo.lanzar, dormir=term.avanzar,
                    es_root=lambda: False, en_segundo_plano=False, lab_sh=LAB_SH, terminal=term.simulador(vivo))


def test_sin_sudo_el_simulador_abre_la_terminal_con_lo_elegido_en_la_pagina(ajustes, tmp_path):
    (tmp_path / "simulador.salida").write_text(IPERF_UDP, encoding="utf-8")
    term = Terminal(tmp_path, [{"estado": "esperando_clave"}, {"estado": "en_curso"},
                               {"estado": "ok", "mensaje": "Simulación terminada: 19.8 Mbits/sec"}])
    equipo, historial = Equipo(), Historial(None)
    lab = con_terminal(ajustes, term, equipo, historial)
    antes = lab.estado()
    assert (antes.simulador_habilitado, antes.simulador_terminal) == (True, True)

    assert "contraseña" in lab.simular(Direccion.bajada, Protocolo.tcp, 35, 45)
    assert term.abiertas == [["bajada", "tcp", "35", "45", "ue1"]]
    assert not any("iperf3" in o or "netns exec" in o for o in equipo.ordenes)  # el portal no ejecuta nada
    despues = lab.estado()
    assert (despues.simulador_activo, despues.simulador_fase) == (False, "ok")
    eventos = historial.eventos()
    assert [e["detalle"] for e in eventos] == ["Simulación terminada: 19.8 Mbits/sec", "Inicio: UDP"]
    assert "receiver" in eventos[0]["evidencias"][0]["texto"]


def test_contrasena_cancelada_queda_como_error_y_no_como_iniciada(ajustes, tmp_path):
    term = Terminal(tmp_path, [{"estado": "error", "mensaje": "Contraseña incorrecta o cancelada: no se ha hecho nada"}])
    historial = Historial(None)
    lab = con_terminal(ajustes, term, historial=historial)
    lab.simular(Direccion.subida, Protocolo.udp, 20, 30)
    assert [e["resultado"] for e in historial.eventos()] == ["error"]
    assert lab.estado().simulador_activo is False


def test_una_simulacion_cada_vez_y_parar_avisa_a_la_terminal(ajustes, tmp_path):
    term = Terminal(tmp_path, [{"estado": "en_curso"}])
    lab = con_terminal(ajustes, term)
    assert lab.parar_simulacion() == "No hay ninguna simulación en curso"
    assert not (tmp_path / "simulador.parar").exists()
    term.avanzar(1)
    with pytest.raises(Ocupado):
        lab.simular(Direccion.subida, Protocolo.udp, 20, 30)
    assert lab.parar_simulacion() == "Parando la simulación…"
    assert (tmp_path / "simulador.parar").exists()


def test_si_se_cierra_la_terminal_no_queda_en_curso(ajustes, tmp_path):
    term = Terminal(tmp_path, [{"estado": "esperando_clave"}])
    term.avanzar(1)
    estado = con_terminal(ajustes, term, vivo=False).estado()
    assert estado.simulador_activo is False and "Se cerró la terminal" in estado.simulador_mensaje


def test_si_la_terminal_no_llega_a_lanzar_nada_se_dice(ajustes, tmp_path):
    term = Terminal(tmp_path, [])
    lab = con_terminal(ajustes, term)
    lab.simular(Direccion.subida, Protocolo.udp, 20, 30)
    assert "no llegó a lanzar" in lab.estado().simulador_mensaje


def test_sin_terminal_o_sin_ue_no_se_simula(ajustes, tmp_path):
    with pytest.raises(NoPosible, match="terminal"):
        con_terminal(ajustes, Terminal(tmp_path, [], ok=False)).simular(Direccion.subida, Protocolo.udp, 20, 30)
    term = Terminal(tmp_path, [])
    with pytest.raises(NoPosible, match="UE"):
        con_terminal(ajustes, term, Equipo(ue_en_marcha=False)).simular(Direccion.subida, Protocolo.udp, 20, 30)
    assert term.abiertas == []


# --- Limitar, bloquear y liberar sin sudo en el portal: scripts/lab.sh en una terminal -------------


class TerminalLab:
    """Hace de terminal con lab.sh: escribe esperando_clave y, después, el final que se le diga."""

    def __init__(self, carpeta: Path, final: str = "ok", abre: bool = True, vivo: bool = True):
        self.carpeta, self.final, self.abre, self.vivo = carpeta, final, abre, vivo
        self.abiertas: list[list[str]] = []
        self.mensajes: list[str] = []
        self.lab = None
        self.ahora = 0.0

    def escribir(self, estado: str, mensaje: str) -> None:
        accion, ue = self.abiertas[-1] if self.abiertas else ("iniciar_todo", "")
        (self.carpeta / "estado.json").write_text(json.dumps({
            "accion": accion, "ue": ue, "estado": estado, "mensaje": mensaje, "pid": 1,
            "inicio": "2999-01-01T00:00:00Z", "fin": ""}), encoding="utf-8")

    def abrir(self, script: Path, argumentos: list[str]):
        assert script.name == "lab.sh"
        self.abiertas.append(argumentos)
        if self.final:
            self.escribir("esperando_clave", "Esperando la contraseña")
        return Lanzamiento(self.abre, "ok" if self.abre else "No se pudo abrir ninguna terminal")

    def dormir(self, _s: float) -> None:
        self.ahora += 1
        self.mensajes.append(self.lab.estado().mensaje)
        if not self.final:
            return
        if self.final == "ok" and self.abiertas[-1][0] == "limitar_ue":
            (self.carpeta / "limite_ue1").write_text("123\n", encoding="utf-8")
        if self.final == "ok" and self.abiertas[-1][0] == "quitar_limite_ue":
            (self.carpeta / "limite_ue1").unlink()
        (self.carpeta / "pasos.jsonl").write_text(
            '{"n":1,"evento":"inicio","ts":"2999-01-01T00:00:00Z","texto":"paso"}\n'
            '{"n":1,"evento":"evidencia","tipo":"orden","ts":"2999-01-01T00:00:01Z","orden":"sudo tc","texto":"hecho"}\n',
            encoding="utf-8")
        self.escribir(self.final, "hecho" if self.final == "ok" else "Contraseña incorrecta o cancelada: no se ha hecho nada")


def sin_sudo(ajustes, term, historial, equipo=None):
    equipo = equipo or Equipo()
    lab = Acciones(AjustesSeguridad(**{**ajustes.__dict__, "control": False}), historial, datos_reales=True,
                   sh=equipo.sh, lanzar_proceso=equipo.lanzar, dormir=term.dormir, es_root=lambda: False,
                   en_segundo_plano=False, lab_sh=LAB_SH,
                   lab_terminal=LabTerminal(term.carpeta, abrir=term.abrir, no_disponible=lambda _s: None,
                                            vivo=lambda _pid: term.vivo, reloj=lambda: term.ahora))
    term.lab = lab
    return lab


def test_sin_sudo_bloquear_y_liberar_piden_la_contrasena_en_la_terminal(ajustes, tmp_path):
    term, historial, equipo = TerminalLab(tmp_path), Historial(None), Equipo()
    lab = sin_sudo(ajustes, term, historial, equipo)
    estado = lab.estado()
    assert (estado.habilitado, estado.terminal) == (True, True)
    assert "bloqueado" in lab.bloquear(f"imsi-{IMSI}", IMSI, None, "prueba")
    assert historial.esta_bloqueado(IMSI)
    assert "Esperando la contraseña" in term.mensajes[0]  # la página lo dice mientras tanto
    assert "vuelto a iniciar" in lab.liberar(f"imsi-{IMSI}", IMSI)
    assert not historial.esta_bloqueado(IMSI)
    assert term.abiertas == [["parar_ue", "ue1"], ["iniciar_ue", "ue1"]]
    assert not any("lab.sh" in o or "netns" in o for o in equipo.ordenes)  # el portal no ejecuta nada
    assert historial.eventos()[0]["evidencias"][0]["orden"] == "sudo tc"


def test_sin_sudo_limitar_y_quitar_el_limite(ajustes, tmp_path):
    term = TerminalLab(tmp_path)
    lab = sin_sudo(ajustes, term, Historial(None))
    assert lab.limitado() is False
    assert "limitada a 1 Mb/s" in lab.limitar(f"imsi-{IMSI}", IMSI)
    assert lab.limitado() is True and lab.estado().limitado is True
    (tmp_path / "limite_ue1").write_text("999\n", encoding="utf-8")  # otro srsue: el límite ya no existe
    assert lab.limitado() is False
    (tmp_path / "limite_ue1").write_text("123\n", encoding="utf-8")
    assert "límite de subida" in lab.liberar(f"imsi-{IMSI}", IMSI)
    assert lab.limitado() is False
    assert term.abiertas == [["limitar_ue", "ue1"], ["quitar_limite_ue", "ue1"]]


def test_si_se_cancela_la_contrasena_el_ue_no_cambia_de_estado(ajustes, tmp_path):
    term, historial = TerminalLab(tmp_path, final="error"), Historial(None)
    lab = sin_sudo(ajustes, term, historial)
    assert ": error: Contraseña incorrecta" in lab.bloquear(f"imsi-{IMSI}", IMSI, None, "prueba")
    assert not historial.esta_bloqueado(IMSI)
    historial.bloquear(IMSI, None, "antes")
    assert "error" in lab.liberar(f"imsi-{IMSI}", IMSI)
    assert historial.esta_bloqueado(IMSI)
    assert historial.eventos()[0]["resultado"] == "error" and lab.estado().ocupado is False


def test_si_la_terminal_no_se_abre_o_no_empieza_se_dice(ajustes, tmp_path):
    lab = sin_sudo(ajustes, TerminalLab(tmp_path, final="", abre=False), Historial(None))
    assert "No se pudo abrir" in lab.limitar(f"imsi-{IMSI}", IMSI)
    lab = sin_sudo(ajustes, TerminalLab(tmp_path, final=""), Historial(None))
    assert "no llegó a empezar" in lab.limitar(f"imsi-{IMSI}", IMSI)


def test_no_se_mezcla_con_una_accion_del_laboratorio_en_curso(ajustes, tmp_path):
    term = TerminalLab(tmp_path)
    term.escribir("en_curso", "Iniciando el gNB…")
    lab = sin_sudo(ajustes, term, Historial(None))
    with pytest.raises(Ocupado):
        lab.limitar(f"imsi-{IMSI}", IMSI)
    assert term.abiertas == [] and lab.estado().ocupado is False


def test_con_sudo_la_virgulilla_es_la_carpeta_del_usuario(monkeypatch, tmp_path):
    from app.modules.seguridad_ue import ajustes as modulo

    monkeypatch.setattr(modulo, "carpeta_personal", lambda: tmp_path / "jacob")
    monkeypatch.setenv("NEMOTEL_LAB_DIR", "~/ARM")
    monkeypatch.delenv("NEMOTEL_GNB_CONFIG", raising=False)
    assert modulo.get_ajustes().gnb_config == tmp_path / "jacob" / "ARM" / "Config" / "gnb_zmq.yaml"


# --- Sesiones guardadas por scripts/lab.sh: sus registros pasan al historial ---------------------


def guardar_sesion(carpeta: Path, nombre: str, lineas: list[str], fichero: str = "ue_ue1.log.gz") -> Path:
    import gzip

    sesion = carpeta / nombre
    sesion.mkdir(parents=True)
    with gzip.open(sesion / fichero, "wt", encoding="utf-8") as f:
        f.write("\n".join(lineas) + "\n")
    (sesion / "gnb_consola.log.gz").write_bytes(gzip.compress(b"gNB started\nConnected to AMF\n"))
    (sesion / "ue_zmq.conf").write_text(f"[usim]\nimsi = {IMSI}\n", encoding="utf-8")
    return sesion


RECHAZO = [linea(20, "Sending Registration Request"), linea(19, "[E] Received Registration Reject")]


def test_las_sesiones_guardadas_dan_sus_intentos_con_las_lineas_como_evidencia(tmp_path):
    from app.modules.seguridad_ue.archivo import Archivo

    guardar_sesion(tmp_path, "2026-12-02_180000", REGISTRO_OK, fichero="ue.log.gz")  # formato antiguo
    guardar_sesion(tmp_path, "2026-12-03_203612", REGISTRO_OK + RECHAZO)
    (tmp_path / "no-es-una-sesion").mkdir()
    archivo = Archivo(tmp_path)
    assert archivo.ids() == ["2026-12-03_203612", "2026-12-02_180000"]
    resumen = archivo.resumen("2026-12-03_203612")
    assert [i.ok for i in resumen.intentos] == [True, False]
    fallo = resumen.intentos[1].evidencias
    assert fallo[-1].linea == 6 and fallo[-1].ruta.endswith("ue_ue1.log.gz") and "Reject" in fallo[-1].texto
    assert [i.ok for i in archivo.resumen("2026-12-02_180000").intentos] == [True]
    assert archivo.imsi("2026-12-03_203612") == IMSI
    assert Archivo(tmp_path / "no-existe").ids() == []


def test_los_registros_de_las_sesiones_guardadas_pasan_al_historial_sin_duplicarse(tmp_path):
    from app.modules.seguridad_ue.archivo import Archivo

    guardar_sesion(tmp_path, "2026-12-03_203612", REGISTRO_OK + RECHAZO)
    archivo, historial = Archivo(tmp_path), Historial(None)
    for _ in range(2):  # en directo y desde la sesión guardada: el mismo intento solo una vez
        historial.guardar_intentos(registros_ue.intentos(REGISTRO_OK, AHORA), IMSI)
        historial.guardar_intentos(archivo.resumen("2026-12-03_203612").intentos, archivo.imsi("2026-12-03_203612"))
    assert [r["ok"] for r in historial.registros()] == [False, True]


# --- Trazabilidad: líneas de ue.log y muestras del gNB ----------------------------------------------


def test_leer_numera_las_lineas_aunque_solo_lea_el_final(tmp_path):
    ruta = tmp_path / "ue.log"
    ruta.write_text("".join(f"{l}\n" for l in ["x" * 50] * 100 + REGISTRO_OK), encoding="utf-8")
    lineas = registros_ue.leer(ruta, max_bytes=500)
    assert lineas[-1] == REGISTRO_OK[-1] and lineas.numero(len(lineas) - 1) == 104
    assert registros_ue.leer(ruta).primera == 1
    with open(ruta, "a", encoding="utf-8") as f:  # el log crece: se cuenta solo lo nuevo
        f.write(REGISTRO_OK[0] + "\n")
    lineas = registros_ue.leer(ruta, max_bytes=500)
    assert lineas.numero(len(lineas) - 1) == 105


def test_cada_intento_lleva_la_linea_de_cada_hito(tmp_path):
    ruta = tmp_path / "ue.log"
    ruta.write_text("\n".join(["cabecera"] + REGISTRO_OK) + "\n", encoding="utf-8")
    [intento] = registros_ue.intentos(registros_ue.leer(ruta), AHORA)
    assert [e.linea for e in intento.evidencias] == [2, 3, 4, 5]
    assert intento.evidencias[0].ruta == str(ruta) and "Registration Request" in intento.evidencias[0].texto
    assert intento.evidencias[-1].nota == "sesión PDU establecida"


def test_el_recuento_lleva_las_lineas_contadas(tmp_path):
    ruta = tmp_path / "ue.log"
    ruta.write_text("\n".join(REGISTRO_OK + RECHAZO) + "\n", encoding="utf-8")
    r = registros_ue.contar(registros_ue.leer(ruta), AHORA)
    assert (r.intentos, r.fallos) == (2, 1)
    assert [e.linea for e in r.evidencias_intentos] == [1, 5] and [e.linea for e in r.evidencias_fallos] == [6]


def test_el_colector_guarda_la_ultima_muestra_de_cada_ue():
    reloj = Reloj()
    c = ColectorUEs("ws://x", reloj=reloj)
    c.procesar({"cells": [{"ue_list": [{"rnti": 17921, "ul_brate": 2_000_000, "dl_brate": 0}]}]})
    [t] = c.ues()
    assert '"ul_brate": 2000000' in t.muestra and t.muestra_ts == reloj()


def test_la_fuente_real_pone_la_muestra_del_gnb_como_evidencia_del_trafico(ajustes):
    t = TraficoUE(rnti="0x4601", ul_mbps=1.0, dl_mbps=0.0, serie_ul=[], muestra='{"rnti": 17921}', muestra_ts=AHORA.timestamp())
    real, _historial = fuente(ajustes, [t], [])
    [obs] = real.observaciones(AHORA)
    [ev] = obs.evidencias_ul
    assert ev.tipo == "metrica" and ev.texto == '{"rnti": 17921}' and ev.ts == AHORA
