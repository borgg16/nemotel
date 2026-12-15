"""Módulo Laboratorio: estado sin privilegios, apertura de la terminal con contraseña y progreso."""

import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.conftest import PANTALLA
from app.modules.laboratorio import lectura, progreso, router as ruta, terminal, ues as descubrimiento
from app.modules.laboratorio.schemas import Accion, Progreso


@pytest.fixture()
def local():
    """Cliente como lo hace la pantalla: desde este equipo, con la cabecera X-Nemotel y el token de acciones."""
    return TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000), headers=PANTALLA)


@pytest.fixture()
def script(tmp_path):
    s = tmp_path / "lab.sh"
    s.write_text("#!/bin/sh\n", encoding="utf-8")
    s.chmod(0o755)
    return s


# --- lectura sin privilegios ---------------------------------------------------------------------------

def sh_de(**respuestas):
    def sh(orden):
        return respuestas[orden[0]]
    return sh


def test_el_core_se_lee_con_docker_inspect():
    assert lectura.core_en_marcha("c", sh_de(docker=(0, "true"))) is True
    assert lectura.core_en_marcha("c", sh_de(docker=(0, "false"))) is False
    assert lectura.core_en_marcha("c", sh_de(docker=(1, "Error: No such object: c"))) is False


def test_si_docker_no_responde_el_core_es_desconocido_no_parado():
    assert lectura.core_en_marcha("c", sh_de(docker=(1, "permission denied"))) is None
    assert lectura.core_en_marcha("c", sh_de(docker=(127, ""))) is None


def test_los_procesos_se_buscan_por_nombre_exacto_cortado_a_15_caracteres():
    visto = []
    lectura.proceso_vivo("un_nombre_muy_largo_de_proceso", lambda orden: visto.append(orden) or (0, "1"))
    assert visto == [["pgrep", "-x", "un_nombre_muy_l"]]
    assert lectura.proceso_vivo("gnb", sh_de(pgrep=(1, ""))) is False
    assert lectura.proceso_vivo("gnb", sh_de(pgrep=(127, ""))) is None


def test_la_asociacion_n2_se_ve_en_el_puerto_38412():
    assert lectura.n2_conectado(sh_de(ss=(0, "ESTAB 10.53.1.1:38412 10.53.1.2:38412"))) is True
    assert lectura.n2_conectado(sh_de(ss=(0, "State Recv-Q"))) is False


def test_las_ordenes_se_ejecutan_sin_shell():
    codigo, salida = lectura.sh_real(["echo", "$HOME; rm -rf /"])
    assert codigo == 0 and salida == "$HOME; rm -rf /"  # el texto no se interpreta
    assert lectura.sh_real(["orden-que-no-existe-xyz"])[0] == 127


# --- abrir la terminal ---------------------------------------------------------------------------------

class Proceso:
    def __init__(self, codigo=None):
        self.codigo = codigo

    def poll(self):
        return self.codigo


def buscar_solo(*nombres):
    return lambda n: f"/usr/bin/{n}" if n in nombres else None


def test_la_terminal_se_lanza_con_una_lista_de_argumentos_sin_shell(script):
    llamadas = []
    r = terminal.abrir_terminal(
        Accion.parar_gnb, script, buscar=buscar_solo("gnome-terminal"),
        lanzar=lambda cmd, **kw: llamadas.append((cmd, kw)) or Proceso(),
        env={"DISPLAY": ":0"}, espera_fallo_s=0,
    )
    assert r.ok and "contraseña de sudo" in r.mensaje
    cmd, kw = llamadas[0]
    assert cmd[0] == "/usr/bin/gnome-terminal" and cmd[-2:] == [str(script), "parar_gnb"]
    assert isinstance(cmd, list) and "shell" not in kw  # nada que interprete una cadena
    assert kw["start_new_session"] is True


@pytest.mark.parametrize(
    "nombre, esperado", [("konsole", ["-e"]), ("xterm", ["-e"]), ("xfce4-terminal", ["-x"]), ("ptyxis", ["--"])]
)
def test_cada_emulador_recibe_el_comando_a_su_manera(script, nombre, esperado):
    llamadas = []
    terminal.abrir_terminal(Accion.iniciar_core, script, buscar=buscar_solo(nombre),
                            lanzar=lambda cmd, **kw: llamadas.append(cmd) or Proceso(),
                            env={"DISPLAY": ":0"}, espera_fallo_s=0)
    assert esperado[0] in llamadas[0] and llamadas[0][-2:] == [str(script), "iniciar_core"]


def test_si_un_emulador_falla_nada_mas_arrancar_se_prueba_el_siguiente(script):
    llamadas = []

    def lanzar(cmd, **kw):
        llamadas.append(cmd[0])
        return Proceso(codigo=1 if "gnome" in cmd[0] else None)

    r = terminal.abrir_terminal(Accion.iniciar_core, script, buscar=buscar_solo("gnome-terminal", "xterm"),
                                lanzar=lanzar, env={"DISPLAY": ":0"}, espera_fallo_s=0.2,
                                reloj=iter([0, 0.01, 0.01, 0.3, 0, 0.01, 0.3, 0.3]).__next__, dormir=lambda s: None)
    assert r.ok and llamadas == ["/usr/bin/gnome-terminal", "/usr/bin/xterm"]


def test_sin_sesion_grafica_se_explica_y_se_da_el_comando_a_mano(script):
    r = terminal.abrir_terminal(Accion.parar_core, script, buscar=buscar_solo("gnome-terminal"), env={})
    assert not r.ok and "sesión gráfica" in r.mensaje and f"{script} parar_core" in r.mensaje


def test_sin_ninguna_terminal_instalada_se_explica(script):
    motivo = terminal.motivo_no_disponible(script, buscar=lambda n: None, env={"DISPLAY": ":0"})
    assert "ninguna terminal gráfica" in motivo


def test_si_falta_el_script_no_se_puede(tmp_path):
    assert "Falta scripts/no_existe.sh" in terminal.motivo_no_disponible(tmp_path / "no_existe.sh", env={"DISPLAY": ":0"})


def test_el_script_real_existe_y_es_ejecutable():
    assert terminal.script_lab().is_file() and os.access(terminal.script_lab(), os.X_OK)


# --- progreso -------------------------------------------------------------------------------------------

def escribir_estado(carpeta: Path, **campos):
    datos = {"accion": "parar_gnb", "estado": "ok", "mensaje": "gNB detenido", "pid": 4242, "usuario": "ana",
             "inicio": "2026-12-09T10:00:00Z", "fin": "2026-12-09T10:00:09Z", **campos}
    (carpeta / "estado.json").write_text(json.dumps(datos), encoding="utf-8")


def test_el_progreso_se_lee_del_fichero_que_escribe_el_script(tmp_path):
    escribir_estado(tmp_path)
    datos = progreso.leer(tmp_path)
    assert datos["accion"] == "parar_gnb" and datos["estado"] == "ok" and datos["usuario"] == "ana"


def test_sin_fichero_o_con_basura_no_hay_progreso(tmp_path):
    assert progreso.leer(tmp_path) is None
    (tmp_path / "estado.json").write_text("{no es json", encoding="utf-8")
    assert progreso.leer(tmp_path) is None
    (tmp_path / "estado.json").write_text('{"estado": "rarísimo"}', encoding="utf-8")
    assert progreso.leer(tmp_path) is None


def test_una_accion_a_medias_sin_proceso_se_marca_como_interrumpida(tmp_path):
    escribir_estado(tmp_path, estado="en_curso", fin="")
    datos = progreso.leer(tmp_path, vivo=lambda pid: False)
    assert datos["estado"] == "error" and "Se cerró la terminal antes de terminar" in datos["mensaje"]


def test_si_se_cierra_la_terminal_sin_contrasena_se_dice_que_no_se_hizo_nada(tmp_path):
    escribir_estado(tmp_path, estado="esperando_clave", fin="")
    datos = progreso.leer(tmp_path, vivo=lambda pid: False)
    assert datos["estado"] == "error" and "sin introducir la contraseña" in datos["mensaje"]


def test_una_accion_en_curso_con_su_proceso_vivo_sigue_en_curso(tmp_path):
    escribir_estado(tmp_path, estado="en_curso", fin="")
    assert progreso.leer(tmp_path, vivo=lambda pid: True)["estado"] == "en_curso"


def test_el_proceso_del_script_se_reconoce_por_su_linea_de_ordenes(tmp_path):
    (tmp_path / "77").mkdir()
    (tmp_path / "77" / "cmdline").write_bytes(b"/bin/bash\0/repo/scripts/lab.sh\0parar_gnb\0")
    (tmp_path / "78").mkdir()
    (tmp_path / "78" / "cmdline").write_bytes(b"/usr/bin/otra-cosa\0")  # PID reutilizado por otro proceso
    assert progreso.script_vivo(77, tmp_path) and not progreso.script_vivo(78, tmp_path)
    assert not progreso.script_vivo(79, tmp_path)


def test_la_carpeta_de_control_coincide_con_la_del_script():
    assert progreso.carpeta_control({"NEMOTEL_CONTROL_DIR": "/x/y"}) == Path("/x/y")
    assert progreso.carpeta_control({"XDG_RUNTIME_DIR": "/run/user/1000"}) == Path(f"/run/user/1000/nemotel-control-{os.getuid()}")


# --- rutas -----------------------------------------------------------------------------------------------

@pytest.fixture()
def real(monkeypatch, tmp_path, script):
    """Datos reales, laboratorio simulado y terminal simulada."""
    monkeypatch.setenv("NEMOTEL_SOURCE", "real")
    monkeypatch.setenv("NEMOTEL_CONTROL_DIR", str(tmp_path))
    ruta._peticion.update(accion=None, t=0.0, iso="")
    # Dos UEs de prueba (ue1 y ue2) con sus configuraciones: no se depende de lo que haya en el equipo
    config = tmp_path / "Config"
    config.mkdir()
    for ue_id, imsi in (("ue1", "001010000000001"), ("ue2", "001010000000002")):
        (config / f"ue_zmq_{ue_id}.conf").write_text(f"[usim]\nimsi = {imsi}\n[gw]\nnetns = {ue_id}\n", encoding="utf-8")
    monkeypatch.setenv("NEMOTEL_UE_CONFIGS", str(config / "ue_zmq*.conf"))
    estado = SimpleNamespace(core=True, gnb=True, ues=set(), abiertas=[], config=config)

    def sh(o):
        if o[0] == "pgrep":
            if o[-1] == "gnb":
                return (0 if estado.gnb else 1), ""
            vivo = any(o[-1].endswith(f"ue_zmq_{u}.conf") for u in estado.ues)  # «srsue /ruta/ue_zmq_ue1.conf»
            return (0 if vivo else 1), ""
        return {"docker": (0, "true" if estado.core else "false"), "ss": (0, "ESTAB 38412")}[o[0]]

    monkeypatch.setattr(ruta, "SH", sh)
    monkeypatch.setattr(terminal, "script_lab", lambda: script)
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setattr(terminal.shutil, "which", lambda n: f"/usr/bin/{n}" if n == "gnome-terminal" else None)
    monkeypatch.setattr(terminal, "abrir_terminal", lambda accion, *a, **k: (estado.abiertas.append(accion) or terminal.Lanzamiento(True, "Se ha abierto una terminal en el equipo: introduce tu contraseña de sudo para continuar.")))
    estado.carpeta = tmp_path
    return estado


def test_con_datos_de_ejemplo_el_control_esta_desactivado_con_su_motivo(local, monkeypatch):
    monkeypatch.setenv("NEMOTEL_SOURCE", "mock")
    d = local.get("/api/laboratorio/estado").json()
    assert d["habilitado"] is False and "scripts/arrancar.sh (sin --mock)" in d["motivo"]
    r = local.post("/api/laboratorio/acciones/parar_gnb")
    assert r.status_code == 403 and "scripts/arrancar.sh (sin --mock)" in r.json()["detail"]


def test_el_estado_muestra_cada_pieza_sin_privilegios(local, real):
    d = local.get("/api/laboratorio/estado").json()
    assert d["habilitado"] is True and d["motivo"] is None
    assert (d["core"], d["gnb"], d["n2"], d["ue"]) == (True, True, True, False)
    assert [(u["id"], u["en_marcha"]) for u in d["ues"]] == [("ue1", False), ("ue2", False)]
    assert d["ocupado"] is False and d["progreso"] is None


def test_pedir_una_accion_solo_abre_la_terminal(local, real):
    r = local.post("/api/laboratorio/acciones/reiniciar_todo")
    assert r.status_code == 200 and "contraseña de sudo" in r.json()["mensaje"]
    assert [a.value for a in real.abiertas] == ["reiniciar_todo"]


def test_justo_despues_de_pedirla_el_estado_ya_dice_que_se_espera_la_contrasena(local, real):
    local.post("/api/laboratorio/acciones/parar_gnb")
    d = local.get("/api/laboratorio/estado").json()
    assert d["ocupado"] is True and d["progreso"] == "esperando_clave" and d["accion"] == "parar_gnb"


def test_mientras_hay_una_accion_pendiente_no_se_acepta_otra(local, real):
    local.post("/api/laboratorio/acciones/parar_gnb")
    r = local.post("/api/laboratorio/acciones/parar_core")
    assert r.status_code == 409 and "otra acción en curso" in r.json()["detail"]
    assert len(real.abiertas) == 1


def test_el_progreso_del_script_sustituye_a_la_espera(local, real):
    local.post("/api/laboratorio/acciones/parar_gnb")
    escribir_estado(real.carpeta, estado="en_curso", fin="", inicio="2999-01-01T00:00:00Z", pid=os.getpid(), mensaje="Parando el gNB…")
    # el proceso «vivo» es este, pero su línea de órdenes no es lab.sh: se considera interrumpida
    d = local.get("/api/laboratorio/estado").json()
    assert d["progreso"] in ("en_curso", "error") and d["usuario"] == "ana"


def test_terminada_la_accion_se_puede_pedir_otra(local, real):
    escribir_estado(real.carpeta, estado="ok", accion="parar_gnb", inicio="2026-12-09T10:00:00Z")
    d = local.get("/api/laboratorio/estado").json()
    assert d["ocupado"] is False and d["progreso"] == "ok" and d["mensaje"] == "gNB detenido"
    assert local.post("/api/laboratorio/acciones/iniciar_gnb").status_code == 200


def test_si_no_se_puede_abrir_la_terminal_se_responde_503_con_el_comando_a_mano(local, real, monkeypatch):
    monkeypatch.setattr(terminal, "abrir_terminal", lambda accion, *a, **k: terminal.Lanzamiento(False, "No se pudo abrir ninguna terminal. Para hacerlo a mano: scripts/lab.sh parar_gnb"))
    r = local.post("/api/laboratorio/acciones/parar_gnb")
    assert r.status_code == 503 and "scripts/lab.sh parar_gnb" in r.json()["detail"]


def test_solo_se_aceptan_acciones_de_la_lista(local, real):
    assert local.post("/api/laboratorio/acciones/borrar_todo").status_code == 422
    assert local.post("/api/laboratorio/acciones/parar_gnb; rm -rf /").status_code in (404, 422)
    assert real.abiertas == []


def test_las_acciones_exigen_origen_local_y_cabecera(real):
    remoto = TestClient(app, base_url="http://127.0.0.1:8000", client=("203.0.113.9", 50000), headers={"X-Nemotel": "1"})
    assert remoto.post("/api/laboratorio/acciones/parar_gnb").status_code == 403
    sin_cabecera = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000))
    r = sin_cabecera.post("/api/laboratorio/acciones/parar_gnb")
    assert r.status_code == 403 and "X-Nemotel" in r.json()["detail"]
    rebinding = TestClient(app, base_url="http://malo.example:8000", client=("127.0.0.1", 50000), headers={"X-Nemotel": "1"})
    assert rebinding.post("/api/laboratorio/acciones/parar_gnb").status_code == 403
    assert real.abiertas == []


def test_el_modulo_aparece_en_la_documentacion_de_la_api(local):
    rutas = local.get("/openapi.json").json()["paths"]
    assert "/api/laboratorio/estado" in rutas and "/api/laboratorio/acciones/{accion}" in rutas


# --- varios UEs --------------------------------------------------------------------------------------------

def test_los_ues_se_descubren_por_sus_configuraciones(tmp_path):
    (tmp_path / "ue_zmq.conf").write_text("[usim]\nimsi = 111\n[gw]\nnetns = ue1\n", encoding="utf-8")
    (tmp_path / "ue_zmq_2.conf").write_text("[usim]\nimsi = 222\n[gw]\nnetns = ue2\n", encoding="utf-8")
    (tmp_path / "ue_zmq_sin.conf").write_text("[usim]\nimsi = 333\n", encoding="utf-8")  # sin netns: se ignora
    (tmp_path / "ue_zmq_repe.conf").write_text("[gw]\nnetns = ue1\n", encoding="utf-8")  # netns repetido: se ignora
    (tmp_path / "ue_zmq_raro.conf").write_text("[gw]\nnetns = ue;3\n", encoding="utf-8")  # id no válido: se ignora
    lista = descubrimiento.descubrir({"NEMOTEL_UE_CONFIGS": str(tmp_path / "ue_zmq*.conf")})
    assert [(u.id, u.imsi) for u in lista] == [("ue1", "111"), ("ue2", "222")]


def test_por_defecto_se_buscan_en_la_carpeta_config_del_laboratorio(tmp_path):
    (tmp_path / "Config").mkdir()
    (tmp_path / "Config" / "ue_zmq.conf").write_text("[gw]\nnetns = ue1\n", encoding="utf-8")
    assert [u.id for u in descubrimiento.descubrir({"NEMOTEL_LAB_DIR": str(tmp_path)})] == ["ue1"]
    assert descubrimiento.patron_de_configuraciones({"NEMOTEL_LAB_DIR": "/x"}) == "/x/Config/ue_zmq*.conf"
    assert descubrimiento.descubrir({"NEMOTEL_LAB_DIR": str(tmp_path / "no_hay")}) == []


def test_cada_ue_se_busca_por_su_linea_de_ordenes_completa():
    visto = []
    lectura.linea_viva("srsue /lab/ue_zmq.conf", lambda o: visto.append(o) or (0, "7"))
    assert visto == [["pgrep", "-f", "-x", "srsue /lab/ue_zmq.conf"]]
    assert lectura.linea_viva("x", lambda o: (127, "")) is None


def test_el_estado_dice_que_ue_esta_en_marcha_cada_uno(local, real):
    real.ues.add("ue2")
    d = local.get("/api/laboratorio/estado").json()
    assert [(u["id"], u["en_marcha"]) for u in d["ues"]] == [("ue1", False), ("ue2", True)]
    assert d["ue"] is True  # alguno en marcha
    assert d["ues"][0]["imsi"] == "001010000000001"


def test_con_varios_ues_hay_que_decir_cual(local, real):
    r = local.post("/api/laboratorio/acciones/parar_ue")
    assert r.status_code == 422 and "Hay varios UEs (ue1, ue2)" in r.json()["detail"]
    assert real.abiertas == []


def test_se_pide_una_accion_de_un_ue_concreto_y_llega_a_la_terminal(local, real, monkeypatch):
    llamadas = []
    monkeypatch.setattr(terminal, "abrir_terminal", lambda accion, *a, **k: llamadas.append((accion.value, k.get("ue"))) or terminal.Lanzamiento(True, "ok"))
    assert local.post("/api/laboratorio/acciones/reiniciar_ue?ue=ue2").status_code == 200
    assert llamadas == [("reiniciar_ue", "ue2")]


def test_un_ue_que_no_existe_se_rechaza(local, real):
    r = local.post("/api/laboratorio/acciones/parar_ue?ue=ue9")
    assert r.status_code == 422 and "No existe el UE «ue9»" in r.json()["detail"]


def test_un_identificador_de_ue_con_caracteres_raros_se_rechaza(local, real):
    assert local.post("/api/laboratorio/acciones/parar_ue", params={"ue": "ue1; rm -rf /"}).status_code == 422
    assert real.abiertas == []


def test_las_acciones_que_no_son_de_un_ue_no_admiten_el_parametro(local, real):
    r = local.post("/api/laboratorio/acciones/parar_gnb?ue=ue1")
    assert r.status_code == 422 and "no admite el parámetro ue" in r.json()["detail"]


def test_si_solo_hay_un_ue_no_hace_falta_decir_cual(local, real, monkeypatch):
    (real.config / "ue_zmq_ue2.conf").unlink()
    llamadas = []
    monkeypatch.setattr(terminal, "abrir_terminal", lambda accion, *a, **k: llamadas.append(k.get("ue")) or terminal.Lanzamiento(True, "ok"))
    assert local.post("/api/laboratorio/acciones/iniciar_ue").status_code == 200
    assert llamadas == ["ue1"]


def test_las_acciones_de_todos_los_ues_no_necesitan_indicar_uno(local, real):
    assert local.post("/api/laboratorio/acciones/iniciar_ues").status_code == 200
    assert [a.value for a in real.abiertas] == ["iniciar_ues"]


def test_la_terminal_recibe_el_ue_como_un_argumento_mas(script):
    llamadas = []
    terminal.abrir_terminal(Accion.parar_ue, script, buscar=buscar_solo("gnome-terminal"),
                            lanzar=lambda cmd, **kw: llamadas.append(cmd) or Proceso(),
                            env={"DISPLAY": ":0"}, espera_fallo_s=0, ue="ue2")
    assert llamadas[0][-3:] == [str(script), "parar_ue", "ue2"]
    r = terminal.abrir_terminal(Accion.parar_ue, script, buscar=buscar_solo("gnome-terminal"), env={}, ue="ue2")
    assert f"{script} parar_ue ue2" in r.mensaje  # el comando a mano también lo lleva


def test_el_estado_dice_a_que_ue_se_aplico_la_ultima_accion(local, real):
    escribir_estado(real.carpeta, accion="parar_ue", ue="ue2", estado="ok", mensaje="UE ue2 detenido")
    d = local.get("/api/laboratorio/estado").json()
    assert d["accion"] == "parar_ue" and d["accion_ue"] == "ue2"


# --- Secuencia paso a paso (T24) ----------------------------------------------------------------------------

PASOS = [
    {"n": 1, "evento": "inicio", "ts": "2026-12-10T10:00:00.000Z", "texto": "Lanzando el gNB…"},
    {"n": 1, "evento": "fin", "ts": "2026-12-10T10:00:01.500Z", "estado": "ok"},
    {"n": 2, "evento": "inicio", "ts": "2026-12-10T10:00:01.500Z", "texto": "Esperando «gNB started»…"},
    {"n": 2, "evento": "evidencia", "tipo": "log", "ts": "2026-12-10T10:00:04Z", "ruta": "/lab/Logs/gnb_consola.log",
     "linea": 41, "texto": "==== gNB started ===", "nota": "el gNB ha arrancado"},
    {"n": 2, "evento": "fin", "ts": "2026-12-10T10:00:04.000Z", "estado": "ok"},
    {"n": 3, "evento": "inicio", "ts": "2026-12-10T10:00:04.000Z", "texto": "Esperando la asociación N2 (SCTP) con el AMF…"},
    {"n": 3, "evento": "evidencia", "tipo": "orden", "ts": "2026-12-10T10:00:05Z", "orden": "bash -c ss -Sn | grep 38412",
     "texto": "ESTAB 0 0 10.53.1.1:38412 10.53.1.2:38412", "nota": "N2 (código 0)"},
]


def _estado_json(carpeta, **extra):
    datos = {"accion": "iniciar_gnb", "ue": "", "estado": "en_curso", "mensaje": "Esperando N2", "pid": os.getpid(),
             "usuario": "lab", "inicio": "2026-12-10T10:00:00Z", "fin": "", **extra}
    (carpeta / "estado.json").write_text(json.dumps(datos), encoding="utf-8")
    (carpeta / "pasos.jsonl").write_text("\n".join(json.dumps(p) for p in PASOS) + "\n", encoding="utf-8")


def test_la_secuencia_junta_cada_paso_con_su_duracion_y_sus_evidencias(tmp_path):
    from datetime import datetime, timezone

    _estado_json(tmp_path)
    s = progreso.secuencia_actual(json.loads((tmp_path / "estado.json").read_text()), tmp_path,
                                  ahora=datetime(2026, 12, 10, 10, 0, 9, tzinfo=timezone.utc))
    assert [p.estado for p in s.pasos] == ["ok", "ok", "en_curso"]
    assert [p.duracion_s for p in s.pasos] == [1.5, 2.5, 5.0]  # el último lleva 5 s en curso
    assert s.pasos[1].desde_inicio_s == 4.0 and s.total_s == 9.0
    log = s.pasos[1].evidencias[0]
    assert log.tipo == "log" and log.linea == 41 and log.fuente == "gnb.consola"
    assert s.pasos[2].evidencias[0].tipo == "orden" and "38412" in s.pasos[2].evidencias[0].texto


def test_un_paso_sin_cerrar_en_una_accion_terminada_es_un_error(tmp_path):
    _estado_json(tmp_path, estado="error", fin="2026-12-10T10:00:30Z", mensaje="El gNB no conectó con el AMF")
    s = progreso.secuencia_actual(json.loads((tmp_path / "estado.json").read_text()), tmp_path)
    assert s.estado == "error" and s.pasos[-1].estado == "error" and s.total_s == 30.0


def test_una_linea_estropeada_no_tumba_la_secuencia(tmp_path):
    _estado_json(tmp_path)
    with open(tmp_path / "pasos.jsonl", "a", encoding="utf-8") as f:
        f.write('{"n": 4, "evento": "inic')  # el script la estaba escribiendo
    s = progreso.secuencia_actual(json.loads((tmp_path / "estado.json").read_text()), tmp_path)
    assert len(s.pasos) == 3


def test_el_historial_de_secuencias_va_de_la_mas_reciente_a_la_mas_antigua(tmp_path):
    lineas = [
        {"accion": a, "ue": "", "usuario": "lab", "inicio": f"2026-12-10T1{i}:00:00Z", "fin": f"2026-12-10T1{i}:00:20Z",
         "estado": "ok", "mensaje": "hecho", "eventos": PASOS}
        for i, a in enumerate(("iniciar_gnb", "parar_gnb"))
    ]
    (tmp_path / "nemotel_secuencias.jsonl").write_text("\n".join(json.dumps(l) for l in lineas) + "\nbasura\n", encoding="utf-8")
    h = progreso.historial(tmp_path)
    assert [s.accion for s in h] == ["parar_gnb", "iniciar_gnb"]
    assert h[0].total_s == 20.0 and h[0].pasos[-1].estado == "error"  # el paso 3 nunca se cerró


def test_la_api_devuelve_la_secuencia_en_curso_y_el_historial(local, real, monkeypatch):
    monkeypatch.setenv("NEMOTEL_LAB_LOGS", str(real.carpeta))
    _estado_json(real.carpeta)
    d = local.get("/api/laboratorio/estado").json()
    assert d["secuencia"]["accion"] == "iniciar_gnb"
    assert [p["n"] for p in d["secuencia"]["pasos"]] == [1, 2, 3]
    assert d["secuencia"]["pasos"][1]["evidencias"][0]["linea"] == 41
    (real.carpeta / "nemotel_secuencias.jsonl").write_text(json.dumps(
        {"accion": "parar_todo", "inicio": "2026-12-10T09:00:00Z", "fin": "2026-12-10T09:00:12Z", "estado": "ok", "eventos": PASOS[:2]}) + "\n")
    r = local.get("/api/laboratorio/secuencias")
    assert r.status_code == 200 and [s["accion"] for s in r.json()["secuencias"]] == ["parar_todo"]


def test_sin_estado_se_ensena_la_ultima_secuencia_guardada(local, real, monkeypatch):
    monkeypatch.setenv("NEMOTEL_LAB_LOGS", str(real.carpeta))
    (real.carpeta / "nemotel_secuencias.jsonl").write_text(json.dumps(
        {"accion": "iniciar_todo", "inicio": "2026-12-10T09:00:00Z", "fin": "2026-12-10T09:00:42Z", "estado": "ok", "eventos": PASOS}) + "\n")
    d = local.get("/api/laboratorio/estado").json()
    assert d["secuencia"]["accion"] == "iniciar_todo" and d["secuencia"]["total_s"] == 42.0
