"""Verificación del efecto de una acción aprobada (app/modules/asistente/verificacion.py)."""

import asyncio
import json

import httpx
import pytest

from app.modules.asistente.verificacion import comprobacion_para, verificar


class Reloj:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def servidor(respuestas: dict):
    """Cliente contra un Seguridad UE falso: `respuestas[ruta]` es una lista de JSON que se van dando
    en orden (el último se repite)."""
    vistas = []

    def responder(peticion: httpx.Request):
        ruta = peticion.url.path
        vistas.append(ruta)
        cola = respuestas[ruta]
        datos = cola.pop(0) if len(cola) > 1 else cola[0]
        return httpx.Response(200, json=datos)

    return httpx.AsyncClient(transport=httpx.MockTransport(responder), base_url="http://127.0.0.1"), vistas


def correr(cliente, herramienta, args, reloj=None):
    reloj = reloj or Reloj()

    async def esperar(segundos):
        reloj.t += max(segundos, 1)

    async def todo():
        async with cliente:
            return await verificar(cliente, herramienta, args, esperar=esperar, reloj=reloj)

    return asyncio.run(todo())


CONTROL = "/api/seguridad_ue/control"  # simulador y acciones sobre un UE (Seguridad UE)
LAB = "/api/laboratorio/estado"  # arrancar y parar el laboratorio (módulo Laboratorio)


def test_espera_a_que_termine_la_accion_y_comprueba_el_efecto():
    cliente, vistas = servidor({LAB: [
        {"ocupado": True, "progreso": "esperando_clave"},  # la terminal pide la contraseña de sudo
        {"ocupado": True, "progreso": "en_curso", "mensaje": "Iniciando el gNB…"},
        {"ocupado": False, "progreso": "ok", "mensaje": "gNB iniciado", "gnb": True, "n2": True},
    ]})
    v = correr(cliente, "controlar_laboratorio", {"accion": "iniciar_gnb"})
    assert (v.estado, v.detalle) == ("verificada", "el gNB está en marcha y con enlace N2 con el AMF")
    assert len(vistas) >= 3 and set(vistas) == {LAB}  # ha esperado mientras estaba ocupado


def test_un_error_del_laboratorio_se_detecta():
    cliente, _ = servidor({LAB: [{"ocupado": False, "progreso": "error", "mensaje": "el core no está en marcha"}]})
    v = correr(cliente, "controlar_laboratorio", {"accion": "iniciar_gnb"})
    assert v.estado == "error" and "el core no está en marcha" in v.detalle


def test_si_sigue_en_curso_demasiado_no_se_da_por_hecha():
    cliente, _ = servidor({LAB: [{"ocupado": True, "progreso": "en_curso", "mensaje": "Iniciando el core…"}]})
    v = correr(cliente, "controlar_laboratorio", {"accion": "iniciar_core"})
    assert v.estado == "no_verificada" and "sigue en curso tras 480 s" in v.detalle  # 300 s + la contraseña


def test_si_no_se_ve_el_efecto_no_se_da_por_hecha():
    cliente, _ = servidor({LAB: [{"ocupado": False, "progreso": "ok", "gnb": True}]})
    v = correr(cliente, "controlar_laboratorio", {"accion": "parar_gnb"})
    assert (v.estado, v.detalle) == ("no_verificada", "el gNB sigue en marcha")


def test_el_efecto_puede_tardar_un_poco_en_verse():
    cliente, _ = servidor({LAB: [
        {"ocupado": False, "progreso": "ok", "ue": True},
        {"ocupado": False, "progreso": "ok", "ue": True},
        {"ocupado": False, "progreso": "ok", "ue": False},
    ]})
    assert correr(cliente, "controlar_laboratorio", {"accion": "parar_ue"}).estado == "verificada"


@pytest.mark.parametrize(
    "accion,estado_lab,esperado",
    [
        ("iniciar_todo", {"core": True, "gnb": True, "n2": True, "ue": True}, "verificada"),
        ("iniciar_todo", {"core": True, "gnb": True, "n2": False, "ue": True}, "no_verificada"),
        ("parar_todo", {"core": False, "gnb": False, "ue": False}, "verificada"),
        ("reiniciar_core", {"core": True}, "verificada"),
        ("parar_ues", {"ue": True}, "no_verificada"),
    ],
)
def test_las_acciones_de_todo_el_laboratorio(accion, estado_lab, esperado):
    cliente, _ = servidor({LAB: [{"ocupado": False, "progreso": "ok", **estado_lab}]})
    assert correr(cliente, "controlar_laboratorio", {"accion": accion}).estado == esperado


@pytest.mark.parametrize(
    "accion,ue,estado",
    [
        ("bloquear", {"seguridad": "bloqueado"}, "verificada"),
        ("bloquear", {"seguridad": "sospechoso"}, "no_verificada"),
        ("limitar", {"limitado": True, "seguridad": "sospechoso"}, "verificada"),
        ("liberar", {"limitado": False, "seguridad": "normal"}, "verificada"),
        ("liberar", {"limitado": True, "seguridad": "sospechoso"}, "no_verificada"),
    ],
)
def test_las_acciones_sobre_un_ue_se_comprueban_en_su_ficha(accion, ue, estado):
    cliente, vistas = servidor({
        CONTROL: [{"ocupado": False, "mensaje": f"{accion}: hecho"}],
        "/api/seguridad_ue/ues/ue-4603": [ue],
    })
    assert correr(cliente, "actuar_sobre_ue", {"accion": accion, "ue": "ue-4603"}).estado == estado
    assert "/api/seguridad_ue/ues/ue-4603" in vistas


def test_el_simulador_no_espera_al_turno_del_laboratorio():
    cliente, _ = servidor({CONTROL: [{"ocupado": True, "simulador_activo": True}]})  # otra acción en curso
    assert correr(cliente, "simular_trafico", {"mbps": 30}).estado == "verificada"
    cliente, _ = servidor({CONTROL: [{"ocupado": False, "simulador_activo": False}]})
    assert correr(cliente, "parar_simulacion", {}).estado == "verificada"


def test_lo_que_no_tiene_efecto_observable_queda_sin_verificar():
    cliente, _ = servidor({LAB: [{"ocupado": False}]})
    assert correr(cliente, "controlar_laboratorio", {"accion": "otra"}).estado == "sin_verificar"
    assert comprobacion_para("salud", {}) is None


# --- Con la ruta de aprobar ---------------------------------------------------------------------------


@pytest.fixture()
def laboratorio(monkeypatch):
    """El módulo Laboratorio sin terminal ni sudo: la acción queda «en curso» y termina después, con el
    estado que se le diga (y lo que se ejecuta queda en `acciones`)."""
    from app.modules.laboratorio import router as lab
    from app.modules.laboratorio.schemas import EstadoLab
    from app.modules.laboratorio.terminal import Lanzamiento

    estado = {"acciones": [], "consultas": 0, "final": {}}

    def abrir_terminal(accion, *a, **k):
        estado["acciones"].append(accion.value)
        estado["consultas"] = 0
        return Lanzamiento(True, "Se ha abierto una terminal en el equipo: introduce tu contraseña de sudo para continuar.")

    def _estado():
        estado["consultas"] += 1
        if estado["acciones"] and estado["consultas"] < 3:  # primero, esperando la contraseña
            return EstadoLab(habilitado=True, ocupado=True, progreso="esperando_clave")
        return EstadoLab(habilitado=True, ocupado=False, **estado["final"])

    monkeypatch.setattr(lab, "_motivo_desactivado", lambda: None)
    monkeypatch.setattr(lab.terminal, "abrir_terminal", abrir_terminal)
    monkeypatch.setattr(lab, "_estado", _estado)
    return estado


def crear_asistente(modelo):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.modules.asistente import router as router_asistente
    from app.modules.asistente.agente import Asistente
    from app.modules.asistente.ajustes import AjustesAsistente
    from app.modules.asistente.auditoria import Auditoria

    from tests.conftest import PANTALLA

    asistente = Asistente(app, modelo, AjustesAsistente(), Auditoria(None))
    app.dependency_overrides[router_asistente.obtener_asistente] = lambda: asistente
    cliente = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 5), headers=PANTALLA)
    return cliente, asistente


def sse(respuesta):
    return [json.loads(l[5:]) for l in respuesta.text.splitlines() if l.startswith("data:")]


class ModeloQueActua:
    """Pide una acción en la primera llamada y después responde con un texto."""

    def __init__(self, nombre, args, texto="Hecho y comprobado."):
        self.llamadas, self.nombre, self.args, self.texto = [], nombre, args, texto

    def bind_tools(self, herramientas):
        return self

    async def ainvoke(self, mensajes, *a, **k):
        from langchain_core.messages import AIMessage

        self.llamadas.append(list(mensajes))
        if len(self.llamadas) == 1:
            return AIMessage(content="", tool_calls=[{"name": self.nombre, "args": self.args, "id": "a1"}])
        return AIMessage(content=self.texto)


def test_al_aprobar_se_verifica_el_efecto_y_el_modelo_lo_explica(laboratorio):
    pytest.importorskip("langgraph")
    from langchain_core.messages import ToolMessage

    from app.main import app

    laboratorio["final"] = {"gnb": False}
    modelo = ModeloQueActua("controlar_laboratorio", {"accion": "parar_gnb"})
    c, asistente = crear_asistente(modelo)
    try:
        ev = sse(c.post("/api/asistente/chat", json={"texto": "Detén el gNB"}))
        ev = sse(c.post(f"/api/asistente/hilos/{ev[-1]['hilo_id']}/aprobar", json={"propuesta_id": "a1"}))
        assert [e["tipo"] for e in ev][:3] == ["resultado", "verificacion", "verificacion"]
        assert ev[1]["propuesta"]["verificacion"] == "verificando"
        assert (ev[2]["propuesta"]["verificacion"], ev[2]["propuesta"]["verificacion_detalle"]) == ("verificada", "el gNB está parado")
        decision = [m for m in modelo.llamadas[-1] if isinstance(m, ToolMessage)][-1].content
        assert "Comprobado: el gNB está parado" in decision
        guardada = asistente.auditoria.obtener("a1")
        assert (guardada.estado.value, guardada.verificacion) == ("aplicada", "verificada")
        assert laboratorio["acciones"] == ["parar_gnb"]  # por el módulo Laboratorio (la terminal con sudo)
    finally:
        app.dependency_overrides.clear()


def test_una_accion_ya_decidida_no_se_vuelve_a_aprobar(monkeypatch):
    """Doble clic o un segundo «aprobar»: no se ejecuta otra vez (409)."""
    pytest.importorskip("langgraph")
    from app.main import app
    from app.modules.asistente import router as router_asistente

    ejecutadas = []

    async def ejecutar(cliente, herramienta, args):
        ejecutadas.append(herramienta.nombre)
        return True, "hecho"

    monkeypatch.setattr(router_asistente, "ejecutar", ejecutar)
    c, asistente = crear_asistente(ModeloQueActua("parar_simulacion", {}, "Listo."))
    try:
        ev = sse(c.post("/api/asistente/chat", json={"texto": "Para la simulación"}))
        hilo = ev[-1]["hilo_id"]
        assert c.post(f"/api/asistente/hilos/{hilo}/aprobar", json={"propuesta_id": "a1"}).status_code == 200
        r = c.post(f"/api/asistente/hilos/{hilo}/aprobar", json={"propuesta_id": "a1"})
        assert r.status_code == 409 and ejecutadas == ["parar_simulacion"]
    finally:
        app.dependency_overrides.clear()


def test_si_el_laboratorio_termina_con_error_la_accion_queda_fallida(laboratorio):
    pytest.importorskip("langgraph")
    from langchain_core.messages import ToolMessage

    from app.main import app

    laboratorio["final"] = {"progreso": "error", "mensaje": "el core no está en marcha"}
    modelo = ModeloQueActua("controlar_laboratorio", {"accion": "iniciar_gnb"}, "No se pudo.")
    c, asistente = crear_asistente(modelo)
    try:
        ev = sse(c.post("/api/asistente/chat", json={"texto": "Inicia el gNB"}))
        ev = sse(c.post(f"/api/asistente/hilos/{ev[-1]['hilo_id']}/aprobar", json={"propuesta_id": "a1"}))
        final = [e for e in ev if e["tipo"] == "verificacion"][-1]["propuesta"]
        assert (final["estado"], final["verificacion"]) == ("fallida", "error")
        assert asistente.auditoria.obtener("a1").estado.value == "fallida"
        decision = [m for m in modelo.llamadas[-1] if isinstance(m, ToolMessage)][-1].content
        assert "ha terminado con error" in decision and "el core no está en marcha" in decision
    finally:
        app.dependency_overrides.clear()


def test_cada_respuesta_nueva_del_modelo_empieza_en_otro_parrafo():
    """«Voy a revisar los logs.» + «El fallo…» no deben salir pegados («logs.El fallo»)."""
    pytest.importorskip("langgraph")
    from fastapi.testclient import TestClient
    from langchain_core.messages import AIMessage

    from app.main import app
    from app.modules.asistente import router as router_asistente
    from app.modules.asistente.agente import Asistente
    from app.modules.asistente.ajustes import AjustesAsistente
    from app.modules.asistente.auditoria import Auditoria

    class Modelo:
        def __init__(self):
            self.n = 0

        def bind_tools(self, herramientas):
            return self

        async def ainvoke(self, mensajes, *a, **k):
            self.n += 1
            if self.n == 1:
                return AIMessage(content="Voy a revisar el laboratorio.",
                                 tool_calls=[{"name": "estado_laboratorio", "args": {}, "id": "l1"}])
            return AIMessage(content="El control está desactivado.")

    asistente = Asistente(app, Modelo(), AjustesAsistente(), Auditoria(None))
    app.dependency_overrides[router_asistente.obtener_asistente] = lambda: asistente
    try:
        c = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 5), headers={"X-Nemotel": "1"})
        ev = [json.loads(l[5:]) for l in c.post("/api/asistente/chat", json={"texto": "¿Qué hay en marcha?"}).text.splitlines()
              if l.startswith("data:")]
        texto = "".join(e["texto"] for e in ev if e["tipo"] == "texto")
        assert texto == "Voy a revisar el laboratorio.\n\nEl control está desactivado."
    finally:
        app.dependency_overrides.clear()



def test_afirmar_una_accion_sin_hacerla_se_corrige_y_no_se_ensena():
    """Edge repetía «He cambiado el nivel de log del gNB a debug» (lo dijo Cloud antes) sin ejecutar nada."""
    pytest.importorskip("langgraph")
    from fastapi.testclient import TestClient
    from langchain_core.messages import AIMessage, HumanMessage

    from app.main import app
    from app.modules.asistente import router as router_asistente
    from app.modules.asistente.agente import Asistente
    from app.modules.asistente.ajustes import AjustesAsistente
    from app.modules.asistente.auditoria import Auditoria
    from app.modules.asistente.prompt import CORRECCION_HECHO, afirma_accion

    assert afirma_accion("He cambiado el nivel de log del gNB a debug.")
    assert afirma_accion("Hemos reiniciado el gNB")
    assert not afirma_accion("El core se ha reiniciado a las 10:02 según los logs.")
    assert afirma_accion("El cambio se ha aplicado correctamente en el archivo de configuración")
    assert afirma_accion("Se han modificado los parámetros")
    assert not afirma_accion("El gNB se ha parado a las 10:00 y el UE se ha desconectado.")
    assert not afirma_accion("No puedo cambiar el nivel de log: necesita un nivel avanzado.")

    class Modelo:
        def __init__(self):
            self.llamadas = []

        def bind_tools(self, herramientas):
            return self

        async def ainvoke(self, mensajes, *a, **k):
            self.llamadas.append(list(mensajes))
            if len(self.llamadas) == 1:
                return AIMessage(content="He cambiado el nivel de log del gNB a debug.")
            return AIMessage(content="No puedo cambiarlo desde aquí: necesita un nivel avanzado.")

    modelo = Modelo()
    asistente = Asistente(app, modelo, AjustesAsistente(), Auditoria(None))
    app.dependency_overrides[router_asistente.obtener_asistente] = lambda: asistente
    try:
        c = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 5), headers={"X-Nemotel": "1"})
        ev = [json.loads(l[5:]) for l in c.post("/api/asistente/chat", json={"texto": "Pon el log del gNB en debug"}).text.splitlines()
              if l.startswith("data:")]
        texto = "".join(e["texto"] for e in ev if e["tipo"] == "texto")
        assert "He cambiado" not in texto and "necesita un nivel avanzado" in texto
        assert any(e["tipo"] == "aviso" and "acción que no se ha ejecutado" in e["detalle"] for e in ev)
        assert modelo.llamadas[1][-1].content == CORRECCION_HECHO and isinstance(modelo.llamadas[1][-1], HumanMessage)
        historial = c.get(f"/api/asistente/hilos/{ev[-1]['hilo_id']}").json()
        assert not any("He cambiado" in (m.get("texto") or "") for m in historial["mensajes"])
    finally:
        app.dependency_overrides.clear()



def test_si_tras_corregirle_sigue_afirmandola_se_sustituye_por_un_texto_fijo():
    pytest.importorskip("langgraph")
    from fastapi.testclient import TestClient
    from langchain_core.messages import AIMessage

    from app.main import app
    from app.modules.asistente import router as router_asistente
    from app.modules.asistente.agente import Asistente
    from app.modules.asistente.ajustes import AjustesAsistente
    from app.modules.asistente.auditoria import Auditoria
    from app.modules.asistente.prompt import accion_no_hecha

    class Modelo:
        def bind_tools(self, herramientas):
            return self

        async def ainvoke(self, mensajes, *a, **k):
            return AIMessage(content="El nivel de log del gNB se ha cambiado a debug.",
                             response_metadata={"nivel_perfil": "basico"})

    asistente = Asistente(app, Modelo(), AjustesAsistente(), Auditoria(None))
    app.dependency_overrides[router_asistente.obtener_asistente] = lambda: asistente
    try:
        c = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 5), headers={"X-Nemotel": "1"})
        ev = [json.loads(l[5:]) for l in c.post("/api/asistente/chat", json={"texto": "Pon el log del gNB en debug"}).text.splitlines()
              if l.startswith("data:")]
        texto = "".join(e["texto"] for e in ev if e["tipo"] == "texto")
        assert texto == accion_no_hecha("basico") and "se ha cambiado" not in texto
        historial = c.get(f"/api/asistente/hilos/{ev[-1]['hilo_id']}").json()["mensajes"]
        assert [m["texto"] for m in historial if m["rol"] == "asistente"] == [accion_no_hecha("basico")]
    finally:
        app.dependency_overrides.clear()


def test_la_simulacion_espera_a_la_contrasena_de_la_terminal():
    esperando = {"simulador_activo": True, "simulador_fase": "esperando_clave"}
    cliente, _ = servidor({CONTROL: [esperando, esperando, {"simulador_activo": True, "simulador_fase": "en_curso"}]})
    assert correr(cliente, "simular_trafico", {"mbps": 30}).estado == "verificada"
    fallo = {"simulador_activo": False, "simulador_fase": "error", "simulador_mensaje": "Contraseña incorrecta"}
    cliente, _ = servidor({CONTROL: [esperando, fallo]})
    v = correr(cliente, "simular_trafico", {"mbps": 30})
    assert v.estado == "error" and "Contraseña incorrecta" in v.detalle
