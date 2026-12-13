"""Verificación del efecto de una acción aprobada (app/modules/asistente/verificacion.py)."""

import asyncio
import json

import httpx
import pytest

from app.modules.asistente import verificacion as modulo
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


CONTROL = "/api/seguridad_ue/control"


def test_espera_a_que_termine_la_accion_y_comprueba_el_efecto():
    cliente, vistas = servidor({CONTROL: [
        {"ocupado": True, "mensaje": "iniciar_gnb: en curso…"},
        {"ocupado": True, "mensaje": "iniciar_gnb: en curso…"},
        {"ocupado": False, "mensaje": "iniciar_gnb: gNB iniciado y conectado al AMF", "gnb": True, "n2": True},
    ]})
    v = correr(cliente, "controlar_laboratorio", {"accion": "iniciar_gnb"})
    assert (v.estado, v.detalle) == ("verificada", "el gNB está en marcha y con enlace N2 con el AMF")
    assert len(vistas) >= 3  # ha esperado mientras estaba ocupado


def test_un_error_del_laboratorio_se_detecta():
    cliente, _ = servidor({CONTROL: [{"ocupado": False, "mensaje": "iniciar_gnb: error: el core no está en marcha"}]})
    v = correr(cliente, "controlar_laboratorio", {"accion": "iniciar_gnb"})
    assert v.estado == "error" and "el core no está en marcha" in v.detalle


def test_si_sigue_en_curso_demasiado_no_se_da_por_hecha():
    cliente, _ = servidor({CONTROL: [{"ocupado": True, "mensaje": "iniciar_core: en curso…"}]})
    v = correr(cliente, "controlar_laboratorio", {"accion": "iniciar_core"})
    assert v.estado == "no_verificada" and "sigue en curso tras 300 s" in v.detalle


def test_si_no_se_ve_el_efecto_no_se_da_por_hecha():
    cliente, _ = servidor({CONTROL: [{"ocupado": False, "mensaje": "parar_gnb: hecho", "gnb": True}]})
    v = correr(cliente, "controlar_laboratorio", {"accion": "parar_gnb"})
    assert (v.estado, v.detalle) == ("no_verificada", "el gNB sigue en marcha")


def test_el_efecto_puede_tardar_un_poco_en_verse():
    cliente, _ = servidor({CONTROL: [
        {"ocupado": False, "mensaje": "parar_ue: UE detenido", "ue": True},
        {"ocupado": False, "mensaje": "parar_ue: UE detenido", "ue": True},
        {"ocupado": False, "mensaje": "parar_ue: UE detenido", "ue": False},
    ]})
    reloj = Reloj()
    assert correr(cliente, "controlar_laboratorio", {"accion": "parar_ue"}, reloj).estado == "verificada"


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
    cliente, _ = servidor({CONTROL: [{"ocupado": False}]})
    assert correr(cliente, "controlar_laboratorio", {"accion": "preparar_red"}).estado == "sin_verificar"
    assert comprobacion_para("salud", {}) is None


# --- Con la ruta de aprobar ---------------------------------------------------------------------------


def test_al_aprobar_se_verifica_el_efecto_y_el_modelo_lo_explica(monkeypatch):
    pytest.importorskip("langgraph")
    from fastapi.testclient import TestClient
    from langchain_core.messages import AIMessage, ToolMessage

    from app.main import app
    from app.modules.asistente import router as router_asistente
    from app.modules.asistente.agente import Asistente
    from app.modules.asistente.ajustes import AjustesAsistente
    from app.modules.asistente.auditoria import Auditoria
    from app.modules.seguridad_ue import router as su
    from app.modules.seguridad_ue.schemas import EstadoControl

    class Lab:
        """Como el laboratorio de verdad: la acción queda «en curso» y termina después."""

        def __init__(self):
            self.consultas = 0
            self.ejecutadas = 0

        def motivo_desactivado(self):
            return None

        def controlar(self, accion):
            self.ejecutadas += 1
            return f"{accion.value}: en curso"

        def estado(self):
            self.consultas += 1
            ocupado = self.consultas < 3
            return EstadoControl(habilitado=True, ocupado=ocupado, mensaje="parar_gnb: hecho" if not ocupado else "parar_gnb: en curso…",
                                 gnb=ocupado)

    lab = Lab()

    class Contexto:
        def __init__(self):
            self.lab = lab

    monkeypatch.setattr(su, "contexto", lambda: Contexto())

    class Modelo:
        def __init__(self):
            self.llamadas = []

        def bind_tools(self, herramientas):
            return self

        async def ainvoke(self, mensajes, *a, **k):
            self.llamadas.append(list(mensajes))
            if len(self.llamadas) == 1:
                return AIMessage(content="", tool_calls=[{"name": "controlar_laboratorio", "args": {"accion": "parar_gnb"}, "id": "a1"}])
            return AIMessage(content="Hecho y comprobado.")

    modelo = Modelo()
    asistente = Asistente(app, modelo, AjustesAsistente(), Auditoria(None))
    app.dependency_overrides[router_asistente.obtener_asistente] = lambda: asistente
    try:
        c = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 5), headers={"X-Nemotel": "1"})
        ev = [json.loads(l[5:]) for l in c.post("/api/asistente/chat", json={"texto": "Detén el gNB"}).text.splitlines() if l.startswith("data:")]
        hilo = ev[-1]["hilo_id"]
        r = c.post(f"/api/asistente/hilos/{hilo}/aprobar", json={"propuesta_id": "a1"})
        ev = [json.loads(l[5:]) for l in r.text.splitlines() if l.startswith("data:")]
        tipos = [e["tipo"] for e in ev]
        assert tipos[:3] == ["resultado", "verificacion", "verificacion"]
        assert ev[1]["propuesta"]["verificacion"] == "verificando"
        assert (ev[2]["propuesta"]["verificacion"], ev[2]["propuesta"]["verificacion_detalle"]) == ("verificada", "el gNB está parado")
        decision = [m for m in modelo.llamadas[-1] if isinstance(m, ToolMessage)][-1].content
        assert "Comprobado: el gNB está parado" in decision
        guardada = asistente.auditoria.obtener("a1")
        assert (guardada.estado.value, guardada.verificacion) == ("aplicada", "verificada")
        assert lab.ejecutadas == 1
    finally:
        app.dependency_overrides.clear()


def test_una_accion_ya_ejecutada_no_se_repite_al_volver_a_aprobarla(monkeypatch):
    pytest.importorskip("langgraph")
    from fastapi.testclient import TestClient
    from langchain_core.messages import AIMessage

    from app.main import app
    from app.modules.asistente import router as router_asistente
    from app.modules.asistente.agente import Asistente
    from app.modules.asistente.ajustes import AjustesAsistente
    from app.modules.asistente.auditoria import Auditoria
    from app.modules.asistente.schemas import EstadoPropuesta

    ejecutadas = []

    async def ejecutar(cliente, herramienta, args):
        ejecutadas.append(herramienta.nombre)
        return True, "hecho"

    monkeypatch.setattr(router_asistente, "ejecutar", ejecutar)

    class Modelo:
        def __init__(self):
            self.n = 0

        def bind_tools(self, herramientas):
            return self

        async def ainvoke(self, mensajes, *a, **k):
            self.n += 1
            if self.n == 1:
                return AIMessage(content="", tool_calls=[{"name": "parar_simulacion", "args": {}, "id": "s1"}])
            return AIMessage(content="Listo.")

    asistente = Asistente(app, Modelo(), AjustesAsistente(), Auditoria(None))
    app.dependency_overrides[router_asistente.obtener_asistente] = lambda: asistente
    try:
        c = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 5), headers={"X-Nemotel": "1"})
        ev = [json.loads(l[5:]) for l in c.post("/api/asistente/chat", json={"texto": "Para la simulación"}).text.splitlines() if l.startswith("data:")]
        hilo = ev[-1]["hilo_id"]
        # Como si se hubiera ejecutado y verificado, y la conexión se hubiera cortado antes de reanudar
        asistente.auditoria.decidir("s1", EstadoPropuesta.aplicada, "hecho")
        asistente.auditoria.verificar("s1", "verificada", "la simulación está parada")
        r = c.post(f"/api/asistente/hilos/{hilo}/aprobar", json={"propuesta_id": "s1"})
        ev = [json.loads(l[5:]) for l in r.text.splitlines() if l.startswith("data:")]
        assert ejecutadas == []  # no se vuelve a ejecutar
        assert [e["propuesta"]["verificacion"] for e in ev if e["tipo"] == "verificacion"] == ["verificada"]
        assert "Listo." in "".join(e["texto"] for e in ev if e["tipo"] == "texto")
    finally:
        app.dependency_overrides.clear()



def test_si_el_laboratorio_termina_con_error_la_accion_queda_fallida(monkeypatch):
    pytest.importorskip("langgraph")
    from fastapi.testclient import TestClient
    from langchain_core.messages import AIMessage, ToolMessage

    from app.main import app
    from app.modules.asistente import router as router_asistente
    from app.modules.asistente.agente import Asistente
    from app.modules.asistente.ajustes import AjustesAsistente
    from app.modules.asistente.auditoria import Auditoria
    from app.modules.seguridad_ue import router as su
    from app.modules.seguridad_ue.schemas import EstadoControl

    class Lab:
        def motivo_desactivado(self):
            return None

        def controlar(self, accion):
            return f"{accion.value}: en curso"

        def estado(self):
            return EstadoControl(habilitado=True, ocupado=False, mensaje="iniciar_gnb: error: el core no está en marcha")

    class Contexto:
        lab = Lab()

    monkeypatch.setattr(su, "contexto", lambda: Contexto())

    class Modelo:
        def __init__(self):
            self.llamadas = []

        def bind_tools(self, herramientas):
            return self

        async def ainvoke(self, mensajes, *a, **k):
            self.llamadas.append(list(mensajes))
            if len(self.llamadas) == 1:
                return AIMessage(content="", tool_calls=[{"name": "controlar_laboratorio", "args": {"accion": "iniciar_gnb"}, "id": "g1"}])
            return AIMessage(content="No se pudo.")

    modelo = Modelo()
    asistente = Asistente(app, modelo, AjustesAsistente(), Auditoria(None))
    app.dependency_overrides[router_asistente.obtener_asistente] = lambda: asistente
    try:
        c = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 5), headers={"X-Nemotel": "1"})
        ev = [json.loads(l[5:]) for l in c.post("/api/asistente/chat", json={"texto": "Inicia el gNB"}).text.splitlines() if l.startswith("data:")]
        r = c.post(f"/api/asistente/hilos/{ev[-1]['hilo_id']}/aprobar", json={"propuesta_id": "g1"})
        ev = [json.loads(l[5:]) for l in r.text.splitlines() if l.startswith("data:")]
        final = [e for e in ev if e["tipo"] == "verificacion"][-1]["propuesta"]
        assert (final["estado"], final["verificacion"]) == ("fallida", "error")
        assert asistente.auditoria.obtener("g1").estado.value == "fallida"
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
