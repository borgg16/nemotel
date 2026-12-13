"""Los recolectores sueltos: cliente de Prometheus, WebSocket del gNB, métricas del core y datos de /proc."""

import json
import subprocess
import threading
import time
from types import SimpleNamespace

import httpx
import pytest

from app.modules.salud.collectors import core_metricas
from app.modules.salud.collectors.core_metricas import MetricasCore, parsear
from app.modules.salud.collectors.gnb_ws import ColectorGnb
from app.modules.salud.collectors.proceso import info_proceso, uptime_sin_reloj
from app.modules.salud.collectors.prometheus import ErrorPrometheus, Prometheus
from tests.fakes_salud import MUESTRA


# --- cliente de Prometheus ---

def cliente(respuesta, estado=200):
    def manejador(peticion: httpx.Request) -> httpx.Response:
        manejador.peticiones.append(peticion)
        if isinstance(respuesta, Exception):
            raise respuesta
        return httpx.Response(estado, json=respuesta)
    manejador.peticiones = []
    return Prometheus("http://prometheus:9090/", cliente=httpx.Client(transport=httpx.MockTransport(manejador)),
                      reloj=lambda: 10_000.0), manejador


def vector(*valores):
    return {"status": "success", "data": {"resultType": "vector",
                                          "result": [{"metric": {}, "value": [1, str(v)]} for v in valores]}}


def test_instant_devuelve_el_valor_de_la_primera_serie():
    prom, manejador = cliente(vector(17.5, 99))
    assert prom.instant("up") == 17.5
    assert manejador.peticiones[0].url.path == "/api/v1/query"
    assert manejador.peticiones[0].url.params["query"] == "up"


def test_instant_sin_resultado_es_none_y_no_un_error():
    prom, _ = cliente({"status": "success", "data": {"resultType": "vector", "result": []}})
    assert prom.instant("no_existe") is None


def test_instant_con_nan_es_none():
    prom, _ = cliente(vector("NaN"))
    assert prom.instant("x") is None


def test_un_error_http_es_error_de_prometheus():
    prom, _ = cliente({"error": "boom"}, estado=500)
    with pytest.raises(ErrorPrometheus):
        prom.instant("x")


def test_una_conexion_rechazada_es_error_de_prometheus():
    prom, _ = cliente(httpx.ConnectError("rechazada"))
    with pytest.raises(ErrorPrometheus):
        prom.instant("x")


def test_una_respuesta_que_no_es_json_es_error_de_prometheus():
    def manejador(_):
        return httpx.Response(200, text="<html>no soy json</html>")
    prom = Prometheus("http://p", cliente=httpx.Client(transport=httpx.MockTransport(manejador)))
    with pytest.raises(ErrorPrometheus):
        prom.instant("x")


def test_un_estado_de_error_en_el_json_es_error_de_prometheus():
    prom, _ = cliente({"status": "error", "error": "consulta inválida"})
    with pytest.raises(ErrorPrometheus) as error:
        prom.instant("x")
    assert "consulta inválida" in str(error.value)


def test_serie_pide_el_rango_correcto_y_descarta_los_nan():
    datos = {"status": "success", "data": {"resultType": "matrix", "result": [
        {"metric": {}, "values": [[9100, "1"], [9400, "NaN"], [9700, "3"]]}]}}
    prom, manejador = cliente(datos)
    puntos = prom.serie("m", minutos=15, pasos=30)
    assert [v for _, v in puntos] == [1.0, 3.0]
    p = manejador.peticiones[0].url.params
    assert float(p["end"]) == 10_000.0 and float(p["start"]) == 10_000.0 - 900
    assert p["step"] == "30"  # 15 min en 30 pasos


def test_serie_sin_resultado_es_una_lista_vacia():
    prom, _ = cliente({"status": "success", "data": {"resultType": "matrix", "result": []}})
    assert prom.serie("m", 15) == []


def test_el_paso_nunca_baja_de_un_segundo():
    prom, manejador = cliente({"status": "success", "data": {"resultType": "matrix", "result": []}})
    prom.serie("m", minutos=1, pasos=600)
    assert int(manejador.peticiones[0].url.params["step"]) >= 1


# --- WebSocket del gNB ---

def mensajes_de_muestra():
    return json.loads(MUESTRA.read_text(encoding="utf-8"))


def test_solo_los_mensajes_con_cells_se_guardan():
    c = ColectorGnb("ws://x", reloj=lambda: 100.0)
    c.procesar({"cmd": "metrics_subscribe", "result": {}})
    c.procesar({"du": {"mucho": "dato"}, "timestamp": "t"})
    assert c.ultima() is None and c.edad() is None
    for m in mensajes_de_muestra():
        c.procesar(m)
    medicion = c.ultima()
    assert medicion is not None and medicion.ues[0]["rnti"] == 17921
    assert "pci" in medicion.celda


def test_la_edad_crece_con_el_reloj():
    reloj = [100.0]
    c = ColectorGnb("ws://x", reloj=lambda: reloj[0])
    for m in mensajes_de_muestra():
        c.procesar(m)
    reloj[0] = 107.5
    assert c.edad() == 7.5


def test_el_historial_suma_el_caudal_de_bajada_de_todos_los_ues_en_mbps():
    c = ColectorGnb("ws://x", reloj=lambda: 100.0)
    c.procesar({"cells": [{"cell_metrics": {}, "ue_list": [{"dl_brate": 2_000_000}, {"dl_brate": 500_000}]}]})
    assert c.historial_dl(60) == [(100.0, 2.5)]


def test_el_historial_descarta_lo_mas_antiguo_que_la_ventana():
    reloj = [0.0]
    c = ColectorGnb("ws://x", reloj=lambda: reloj[0], historial_s=100.0)
    for t in (0.0, 50.0, 120.0, 200.0):
        reloj[0] = t
        c.procesar({"cells": [{"ue_list": [{"dl_brate": 1_000_000}]}]})
    assert [t for t, _ in c.historial_dl(1000)] == [120.0, 200.0]  # lo de 0 y 50 ya cayó fuera de los 100 s


def test_historial_dl_solo_devuelve_la_ventana_pedida():
    reloj = [0.0]
    c = ColectorGnb("ws://x", reloj=lambda: reloj[0])
    for t in (0.0, 100.0, 200.0):
        reloj[0] = t
        c.procesar({"cells": [{"ue_list": []}]})
    reloj[0] = 210.0
    assert [t for t, _ in c.historial_dl(60)] == [200.0]


def test_una_celda_sin_ues_no_rompe_nada():
    c = ColectorGnb("ws://x")
    c.procesar({"cells": [{"cell_metrics": {"pci": 1}}]})
    assert c.ultima().ues == []


class WebSocketFalso:
    def __init__(self, mensajes):
        self.mensajes = list(mensajes)
        self.enviado = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def send(self, texto):
        self.enviado.append(texto)

    def recv(self, timeout=None):
        if not self.mensajes:
            raise OSError("conexión cerrada")
        siguiente = self.mensajes.pop(0)
        if isinstance(siguiente, Exception):
            raise siguiente
        return siguiente


def esperar(condicion, segundos=3.0):
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        if condicion():
            return True
        time.sleep(0.01)
    return False


def test_el_hilo_se_suscribe_y_procesa_los_mensajes():
    ws = WebSocketFalso([json.dumps({"cmd": "metrics_subscribe"})] + [json.dumps(m) for m in mensajes_de_muestra()])
    c = ColectorGnb("ws://x", conectar=lambda url, **o: ws, espera_inicial=0.01)
    c.iniciar()
    try:
        assert esperar(lambda: c.ultima() is not None)
        assert json.loads(ws.enviado[0]) == {"cmd": "metrics_subscribe"}  # la orden de solo lectura, y nada más
        assert len(ws.enviado) == 1
    finally:
        c.detener()


def test_el_hilo_reintenta_cuando_el_gnb_no_esta():
    intentos = []

    def conectar(url, **opciones):
        intentos.append(url)
        if len(intentos) < 3:
            raise OSError("rechazada")
        return WebSocketFalso([json.dumps(m) for m in mensajes_de_muestra()])

    c = ColectorGnb("ws://x", conectar=conectar, espera_inicial=0.01, espera_maxima=0.02)
    c.iniciar()
    try:
        assert esperar(lambda: c.ultima() is not None)
        assert len(intentos) >= 3
    finally:
        c.detener()


def test_un_silencio_del_gnb_no_tumba_el_hilo():
    ws = WebSocketFalso([TimeoutError()] + [json.dumps(m) for m in mensajes_de_muestra()])
    c = ColectorGnb("ws://x", conectar=lambda url, **o: ws, espera_inicial=0.01)
    c.iniciar()
    try:
        assert esperar(lambda: c.ultima() is not None)
    finally:
        c.detener()


def test_un_mensaje_que_no_es_json_se_trata_como_caida_y_se_reconecta():
    conexiones = []

    def conectar(url, **opciones):
        conexiones.append(1)
        if len(conexiones) == 1:
            return WebSocketFalso(["esto no es json"])
        return WebSocketFalso([json.dumps(m) for m in mensajes_de_muestra()])

    c = ColectorGnb("ws://x", conectar=conectar, espera_inicial=0.01)
    c.iniciar()
    try:
        assert esperar(lambda: c.ultima() is not None)
        assert len(conexiones) >= 2
    finally:
        c.detener()


def test_iniciar_dos_veces_no_crea_dos_hilos():
    c = ColectorGnb("ws://x", conectar=lambda url, **o: WebSocketFalso([]), espera_inicial=0.5)
    c.iniciar()
    primero = c._hilo
    c.iniciar()
    try:
        assert c._hilo is primero
        assert sum(1 for h in threading.enumerate() if h.name == "colector-gnb") >= 1
    finally:
        c.detener()


# --- métricas del core ---

TEXTO_SMF = """\
# HELP ues_active Active UEs
# TYPE ues_active gauge
ues_active 1
bearers_active 1
fivegs_smffunction_sm_sessionnbr{plmnid="00101",snssai="1"} 1
fivegs_smffunction_sm_sessionnbr{plmnid="00101",snssai="2"} 2
fivegs_smffunction_sm_pdusessioncreationsucc{plmnid="00101",snssai="1"} 1
"""


def test_parsear_extrae_los_ues_activos_y_suma_las_sesiones():
    assert parsear(TEXTO_SMF) == {"ues_activos": 1.0, "sesiones_pdu": 3.0}


def test_parsear_ignora_comentarios_y_lineas_rotas():
    assert parsear("# solo comentarios\nlinea sin numero\n\n") is None


def test_sin_sesiones_publicadas_las_sesiones_son_cero_y_no_un_dato_que_falta():
    # Visto en el laboratorio real: con 0 UEs el SMF no publica la serie fivegs_smffunction_sm_sessionnbr
    assert parsear("ues_active 0\nbearers_active 0\n") == {"ues_activos": 0.0, "sesiones_pdu": 0.0}


def test_con_solo_sesiones_los_ues_activos_quedan_sin_dato():
    assert parsear('fivegs_smffunction_sm_sessionnbr{snssai="1"} 2\n') == {"ues_activos": None, "sesiones_pdu": 2.0}


def ejecutor(stdout="", codigo=0, error=None):
    def ejecutar(orden, **opciones):
        ejecutar.llamadas.append(orden)
        if error:
            raise error
        return SimpleNamespace(returncode=codigo, stdout=stdout)
    ejecutar.llamadas = []
    return ejecutar


def test_el_core_se_lee_con_docker_exec_en_su_contenedor():
    ejecutar = ejecutor(TEXTO_SMF)
    core = MetricasCore("open5gs_5gc", ejecutar=ejecutar)
    assert core.leer() == {"ues_activos": 1.0, "sesiones_pdu": 3.0}
    orden = ejecutar.llamadas[0]
    assert orden[:3] == ["docker", "exec", "open5gs_5gc"]
    assert "python3" in orden


def test_el_core_guarda_la_lectura_unos_segundos():
    ejecutar, reloj = ejecutor(TEXTO_SMF), [0.0]
    core = MetricasCore("c", ejecutar=ejecutar, ttl=5.0, reloj=lambda: reloj[0])
    core.leer(); reloj[0] = 4.9; core.leer()
    assert len(ejecutar.llamadas) == 1
    reloj[0] = 5.1; core.leer()
    assert len(ejecutar.llamadas) == 2


def test_forzar_ignora_lo_guardado():
    ejecutar = ejecutor(TEXTO_SMF)
    core = MetricasCore("c", ejecutar=ejecutar, reloj=lambda: 0.0)
    core.leer(); core.leer(forzar=True)
    assert len(ejecutar.llamadas) == 2


@pytest.mark.parametrize(
    "ejecutar",
    [
        ejecutor(codigo=1),                                           # el contenedor no existe
        ejecutor(stdout="sin métricas"),                              # responde pero sin lo esperado
        ejecutor(error=FileNotFoundError("docker")),                  # docker no está instalado
        ejecutor(error=subprocess.TimeoutExpired("docker", 8)),       # se cuelga
    ],
)
def test_si_el_core_no_responde_el_resultado_es_none(ejecutar):
    assert MetricasCore("c", ejecutar=ejecutar).leer() is None


def test_un_fallo_tambien_se_guarda_para_no_insistir_cada_segundo():
    ejecutar, reloj = ejecutor(codigo=1), [0.0]
    core = MetricasCore("c", ejecutar=ejecutar, ttl=5.0, reloj=lambda: reloj[0])
    core.leer(); reloj[0] = 1.0; core.leer()
    assert len(ejecutar.llamadas) == 1


def test_el_script_que_va_dentro_del_contenedor_apunta_al_smf_y_al_pcf():
    assert "127.0.0.4" in core_metricas.SCRIPT and "127.0.0.13" in core_metricas.SCRIPT
    compile(core_metricas.SCRIPT, "script", "exec")  # es Python válido


# --- datos de /proc ---

def proceso_falso(nombre, pid, hilos=7):
    return SimpleNamespace(info={"name": nombre, "pid": pid}, num_threads=lambda: hilos)


def sin_proc(ruta):
    raise OSError("sin /proc en la prueba")


def proc_falso(inicio_ticks: int, uptime_s: float):
    """Contenido de /proc/<pid>/stat (con espacios y paréntesis en el nombre) y de /proc/uptime."""
    campos = ["S"] + ["0"] * 18 + [str(inicio_ticks)] + ["0"] * 10  # el campo 22 queda tras 19 campos
    stat = f"4686 (gnb (v2) x) {' '.join(campos)}"
    return lambda ruta: stat if ruta.endswith("/stat") else f"{uptime_s} 123.4"


def test_el_uptime_no_depende_del_reloj_de_pared():
    # Arrancó a los 1000 s del arranque del equipo (100 ticks/s = 100000 ticks); el equipo lleva 1500 s encendido
    assert uptime_sin_reloj(4686, proc_falso(100_000, 1500.0), ticks_por_segundo=100) == 500.0


def test_el_uptime_sin_reloj_es_none_si_no_se_puede_leer():
    assert uptime_sin_reloj(4686, sin_proc) is None
    assert uptime_sin_reloj(4686, lambda ruta: "contenido raro") is None


def test_el_uptime_sin_reloj_nunca_es_negativo():
    assert uptime_sin_reloj(4686, proc_falso(200_000, 1500.0), ticks_por_segundo=100) == 0.0


def test_info_proceso_da_pid_hilos_y_politica():
    info = info_proceso(
        "gnb",
        listar=lambda atributos: [proceso_falso("bash", 1), proceso_falso("gnb", 1849, 24)],
        planificador=lambda pid: 1,                                  # SCHED_FIFO
        parametros=lambda pid: SimpleNamespace(sched_priority=98),
        leer=sin_proc,
    )
    assert info == {"pid": 1849, "threads": 24, "policy": "SCHED_FIFO (prioridad 98)", "uptime_s": None}


def test_una_politica_normal_no_lleva_prioridad():
    info = info_proceso("gnb", listar=lambda a: [proceso_falso("gnb", 5)], planificador=lambda pid: 0,
                        parametros=lambda pid: SimpleNamespace(sched_priority=0))
    assert info["policy"] == "SCHED_OTHER"


def test_si_el_proceso_no_esta_devuelve_none():
    assert info_proceso("gnb", listar=lambda a: [proceso_falso("bash", 1)]) is None


def test_si_no_se_puede_leer_la_politica_el_resto_sigue_disponible():
    def falla(pid):
        raise PermissionError("sin permiso")
    info = info_proceso("gnb", listar=lambda a: [proceso_falso("gnb", 5)], planificador=falla,
                        parametros=lambda pid: SimpleNamespace(sched_priority=0), leer=sin_proc)
    assert info == {"pid": 5, "threads": 7, "policy": None, "uptime_s": None}
