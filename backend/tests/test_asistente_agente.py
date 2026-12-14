"""Pruebas del agente del Asistente (LangGraph) con un modelo falso: no hace falta Ollama.

El modelo falso devuelve, en orden, los mensajes que se le dan; así se fija qué herramientas
«pide» y se comprueba lo que hace el grafo: leer, proponer, esperar la aprobación y explicar.
Si LangGraph no está instalado (pip install -r requirements.txt), estas pruebas se omiten.
"""

import json

import pytest

pytest.importorskip("langgraph")
pytest.importorskip("langchain_core")

from fastapi.testclient import TestClient  # noqa: E402
from langchain_core.messages import AIMessage, ToolMessage  # noqa: E402

from app.main import app  # noqa: E402
from app.modules.asistente import router as modulo  # noqa: E402
from app.modules.asistente.agente import Asistente, explicar_error  # noqa: E402
from app.modules.asistente.ajustes import AjustesAsistente  # noqa: E402
from app.modules.asistente.auditoria import Auditoria  # noqa: E402

from tests.conftest import PANTALLA


class ModeloFalso:
    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.llamadas: list[list] = []
        self.herramientas = None

    def bind_tools(self, herramientas):
        self.herramientas = herramientas
        return self

    async def ainvoke(self, mensajes, *args, **kwargs):
        self.llamadas.append(list(mensajes))
        if not self.respuestas:
            return AIMessage(content="(sin más respuestas)")
        respuesta = self.respuestas.pop(0)
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta


def llamada(nombre, args=None, id_="c1"):
    return AIMessage(content="", tool_calls=[{"name": nombre, "args": args or {}, "id": id_}])


def eventos(respuesta) -> list[dict]:
    assert respuesta.status_code == 200, respuesta.text
    return [json.loads(linea[5:]) for linea in respuesta.text.split("\n") if linea.startswith("data:")]


def de_tipo(lista, tipo):
    return [e for e in lista if e["tipo"] == tipo]


@pytest.fixture()
def montar():
    """montar(*respuestas) → (cliente local con X-Nemotel, modelo falso)."""
    modulo.reiniciar()
    creados = []

    def _montar(*respuestas, max_pasos=8, clasificador=None):
        modelo = ModeloFalso(*respuestas)
        asistente = Asistente(
            app, modelo, AjustesAsistente(max_pasos=max_pasos), Auditoria(None), clasificador=clasificador
        )
        app.dependency_overrides[modulo.obtener_asistente] = lambda: asistente
        modulo._auditoria = asistente.auditoria  # /propuestas lee la misma auditoría
        cliente = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000), headers=PANTALLA)
        creados.append(cliente)
        return cliente, modelo

    yield _montar
    app.dependency_overrides.clear()
    modulo.reiniciar()


@pytest.fixture()
def ejecuciones(monkeypatch):
    """Sustituye la ejecución real de acciones y apunta cada llamada."""
    hechas = []

    async def ejecutar(cliente, herramienta, args):
        hechas.append((herramienta.nombre, args.model_dump()))
        return True, "hecho"

    monkeypatch.setattr(modulo, "ejecutar", ejecutar)
    return hechas


# --- Lectura -------------------------------------------------------------------------------------


def test_una_pregunta_consulta_una_herramienta_y_responde(montar):
    cliente, modelo = montar(llamada("salud"), AIMessage(content="La RAM del gNB está al 87 %."))
    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "¿Cómo está el sistema?"}))

    assert ev[0]["tipo"] == "hilo" and ev[-1]["tipo"] == "fin"
    assert de_tipo(ev, "herramienta") == [{"tipo": "herramienta", "nombre": "salud", "args": {}}]
    assert "".join(e["texto"] for e in de_tipo(ev, "texto")) == "La RAM del gNB está al 87 %."
    assert not de_tipo(ev, "propuesta") and not de_tipo(ev, "error")

    # El modelo recibió el resultado de la API, compactado, y el prompt de sistema
    segunda = modelo.llamadas[1]
    assert "NEMOTEL" in segunda[0].content
    resultado = [m for m in segunda if isinstance(m, ToolMessage)][0]
    assert "global_status" in resultado.content and '"inicial"' in resultado.content  # tendencias resumidas
    assert {h["function"]["name"] for h in modelo.herramientas} >= {"salud", "controlar_laboratorio"}


def test_la_conversacion_recuerda_el_hilo(montar):
    cliente, modelo = montar(AIMessage(content="Hola."), AIMessage(content="Sigo aquí."))
    primero = eventos(cliente.post("/api/asistente/chat", json={"texto": "hola"}))
    hilo = primero[-1]["hilo_id"]
    eventos(cliente.post("/api/asistente/chat", json={"texto": "¿sigues?", "hilo_id": hilo}))

    textos = [m.content for m in modelo.llamadas[1] if m.type == "human"]
    assert textos == ["hola", "¿sigues?"]
    mensajes = cliente.get(f"/api/asistente/hilos/{hilo}").json()["mensajes"]
    assert [m["rol"] for m in mensajes] == ["usuario", "asistente", "usuario", "asistente"]


def test_argumentos_no_validos_vuelven_al_modelo_sin_proponer_nada(montar, ejecuciones):
    cliente, modelo = montar(
        llamada("simular_trafico", {"mbps": 500}), AIMessage(content="El máximo son 100 Mb/s.")
    )
    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "simula 500 Mb/s"}))
    assert not de_tipo(ev, "propuesta") and ejecuciones == []
    error = [m for m in modelo.llamadas[1] if isinstance(m, ToolMessage)][0]
    assert "Argumentos no válidos" in error.content and "mbps" in error.content


def test_un_modelo_en_bucle_se_corta(montar):
    cliente, _modelo = montar(*[llamada("salud", id_=f"c{i}") for i in range(10)], max_pasos=3)
    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "bucle"}))
    assert len(de_tipo(ev, "herramienta")) == 3
    assert "demasiadas consultas" in de_tipo(ev, "texto")[-1]["texto"]


def test_un_fallo_del_modelo_se_explica_en_el_chat(montar):
    cliente, _modelo = montar(ConnectionError("Connection refused"))
    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "hola"}))
    assert "ollama serve" in de_tipo(ev, "error")[0]["detalle"]
    assert ev[-1]["tipo"] == "fin"


def test_explicar_error_reconoce_los_fallos_habituales_de_ollama():
    a = AjustesAsistente(modelo="qwen3:8b")
    assert "ollama pull qwen3:8b" in explicar_error(Exception('model "qwen3:8b" not found, try pulling it'), a)
    assert "no admite herramientas" in explicar_error(Exception("qwen3:8b does not support tools"), a)


# --- Acciones: proponer, aprobar, rechazar ------------------------------------------------------


def _proponer_parar_gnb(montar, *despues):
    cliente, modelo = montar(
        AIMessage(
            content="",
            tool_calls=[
                {"name": "controlar_laboratorio", "args": {"accion": "parar_gnb"}, "id": "accion-1"},
                {"name": "estado_laboratorio", "args": {}, "id": "lectura-1"},
            ],
        ),
        *despues,
    )
    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "para el gNB"}))
    return cliente, modelo, ev


def test_una_accion_se_propone_y_el_grafo_espera_sin_ejecutar_nada(montar, ejecuciones):
    cliente, modelo, ev = _proponer_parar_gnb(montar)
    propuestas = de_tipo(ev, "propuesta")
    assert len(propuestas) == 1
    p = propuestas[0]["propuesta"]
    assert p["id"] == "accion-1" and p["riesgo"] == "alto" and p["estado"] == "propuesta"
    assert p["parametros"] == {"accion": "parar_gnb"}
    assert ejecuciones == []
    assert len(modelo.llamadas) == 1  # el modelo no sigue hasta que el operador decide

    hilo = ev[-1]["hilo_id"]
    assert cliente.get(f"/api/asistente/hilos/{hilo}").json()["pendiente"]["id"] == "accion-1"
    auditoria = cliente.get("/api/asistente/propuestas").json()["propuestas"]
    assert [(x["id"], x["estado"]) for x in auditoria] == [("accion-1", "propuesta")]

    # Mientras hay una propuesta pendiente no se aceptan más mensajes en ese hilo
    r = cliente.post("/api/asistente/chat", json={"texto": "otra cosa", "hilo_id": hilo})
    assert r.status_code == 409


def test_aprobar_ejecuta_la_accion_una_vez_y_el_modelo_lo_explica(montar, ejecuciones):
    cliente, modelo, ev = _proponer_parar_gnb(montar, AIMessage(content="Hecho: el gNB está parado."))
    hilo = ev[-1]["hilo_id"]

    r = cliente.post(f"/api/asistente/hilos/{hilo}/aprobar", json={"propuesta_id": "accion-1"})
    ev2 = eventos(r)
    assert ev2[0]["tipo"] == "resultado" and ev2[0]["propuesta"]["estado"] == "aplicada"
    assert ejecuciones == [("controlar_laboratorio", {"accion": "parar_gnb"})]
    assert "".join(e["texto"] for e in de_tipo(ev2, "texto")) == "Hecho: el gNB está parado."

    # El modelo recibió la decisión y también la lectura que pidió a la vez
    resultados = {m.tool_call_id: m.content for m in modelo.llamadas[1] if isinstance(m, ToolMessage)}
    assert "aprobado" in resultados["accion-1"] and "hecho" in resultados["accion-1"]
    assert "habilitado" in resultados["lectura-1"]

    # Ya no está pendiente: aprobar otra vez no vuelve a ejecutar
    otra = cliente.post(f"/api/asistente/hilos/{hilo}/aprobar", json={"propuesta_id": "accion-1"})
    assert otra.status_code == 409 and len(ejecuciones) == 1
    auditoria = cliente.get("/api/asistente/propuestas").json()["propuestas"]
    assert (auditoria[0]["estado"], auditoria[0]["resultado"]) == ("aplicada", "hecho")


def test_aprobar_dos_veces_antes_de_reanudar_no_ejecuta_dos_veces(montar, ejecuciones, monkeypatch):
    # Si el SSE de la primera aprobación no se consume (doble clic, pestaña cerrada), el grafo sigue con la
    # propuesta pendiente: la segunda aprobación no debe volver a ejecutar la acción.
    cliente, modelo, ev = _proponer_parar_gnb(montar, AIMessage(content="Hecho."))
    hilo = ev[-1]["hilo_id"]
    asistente = app.dependency_overrides[modulo.obtener_asistente]()

    async def sin_reanudar(*_args, **_kwargs):
        return
        yield

    monkeypatch.setattr(asistente, "reanudar", sin_reanudar)
    assert cliente.post(f"/api/asistente/hilos/{hilo}/aprobar", json={"propuesta_id": "accion-1"}).status_code == 200
    otra = cliente.post(f"/api/asistente/hilos/{hilo}/aprobar", json={"propuesta_id": "accion-1"})
    assert otra.status_code == 409 and len(ejecuciones) == 1


def test_rechazar_no_ejecuta_nada_y_queda_en_la_auditoria(montar, ejecuciones):
    cliente, modelo, ev = _proponer_parar_gnb(montar, AIMessage(content="De acuerdo, no lo paro."))
    hilo = ev[-1]["hilo_id"]
    ev2 = eventos(cliente.post(f"/api/asistente/hilos/{hilo}/rechazar", json={"propuesta_id": "accion-1"}))
    assert ev2[0]["propuesta"]["estado"] == "rechazada"
    assert ejecuciones == []
    decision = [m for m in modelo.llamadas[1] if isinstance(m, ToolMessage) and m.tool_call_id == "accion-1"][0]
    assert "RECHAZADO" in decision.content
    assert cliente.get("/api/asistente/propuestas").json()["propuestas"][0]["estado"] == "rechazada"


def test_aprobar_exige_este_equipo_la_cabecera_y_el_id_correcto(montar, ejecuciones):
    cliente, _modelo, ev = _proponer_parar_gnb(montar)
    hilo = ev[-1]["hilo_id"]
    ruta = f"/api/asistente/hilos/{hilo}/aprobar"

    sin_cabecera = cliente.post(ruta, json={"propuesta_id": "accion-1"}, headers={"X-Nemotel": ""})
    assert sin_cabecera.status_code == 403
    remoto = TestClient(app, base_url="http://192.168.1.50:8000", client=("192.168.1.50", 1), headers={"X-Nemotel": "1"})
    assert remoto.post(ruta, json={"propuesta_id": "accion-1"}).status_code == 403
    assert cliente.post(ruta, json={"propuesta_id": "otra"}).status_code == 409
    assert cliente.post("/api/asistente/hilos/no-existe/aprobar", json={"propuesta_id": "accion-1"}).status_code == 409
    assert ejecuciones == []


def test_aprobar_con_datos_de_ejemplo_llega_a_seguridad_ue_y_falla_con_su_motivo(montar):
    # Sin sustituir ejecutar(): la llamada real a /api/laboratorio/acciones responde 403 en mock
    cliente, _modelo, ev = _proponer_parar_gnb(montar, AIMessage(content="No se pudo."))
    hilo = ev[-1]["hilo_id"]
    ev2 = eventos(cliente.post(f"/api/asistente/hilos/{hilo}/aprobar", json={"propuesta_id": "accion-1"}))
    resultado = ev2[0]["propuesta"]
    assert resultado["estado"] == "fallida" and "403" in resultado["resultado"]


def test_solo_se_propone_una_accion_por_turno(montar, ejecuciones):
    cliente, modelo = montar(
        AIMessage(
            content="",
            tool_calls=[
                {"name": "controlar_laboratorio", "args": {"accion": "parar_ue"}, "id": "a1"},
                {"name": "parar_simulacion", "args": {}, "id": "a2"},
            ],
        ),
        AIMessage(content="Rechazada."),
    )
    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "para todo"}))
    assert [p["propuesta"]["id"] for p in de_tipo(ev, "propuesta")] == ["a1"]
    hilo = ev[-1]["hilo_id"]
    eventos(cliente.post(f"/api/asistente/hilos/{hilo}/rechazar", json={"propuesta_id": "a1"}))
    sobrante = [m for m in modelo.llamadas[1] if isinstance(m, ToolMessage) and m.tool_call_id == "a2"][0]
    assert "una acción cada vez" in sobrante.content


# --- Modelos pequeños: razonamiento en el texto y propuestas fantasma ----------------------------


def test_el_razonamiento_escrito_en_el_texto_no_llega_al_operador(montar):
    cliente, _modelo = montar(AIMessage(content="<think>\nThe user wants...\n</think>\nTodo correcto."))
    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "hola"}))
    assert "".join(e["texto"] for e in de_tipo(ev, "texto")) == "Todo correcto."
    hilo = ev[-1]["hilo_id"]
    assert cliente.get(f"/api/asistente/hilos/{hilo}").json()["mensajes"][-1]["texto"] == "Todo correcto."


def test_una_propuesta_fantasma_se_corrige_una_vez(montar, ejecuciones, monkeypatch):
    from app.modules.asistente import herramientas

    async def procede(cliente, args, anteriores):
        return herramientas.Revision(True)

    monkeypatch.setattr(herramientas, "revisar_accion_ue", procede)
    cliente, modelo = montar(
        AIMessage(content="He propuesto bloquear el UE ue-4603; está pendiente de su aprobación."),
        llamada("actuar_sobre_ue", {"acción": "bloquear", "ue": "ue-4603"}, id_="b1"),
    )
    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "Bloquea el UE más sospechoso"}))
    assert len(de_tipo(ev, "aviso")) == 1
    propuesta = de_tipo(ev, "propuesta")[0]["propuesta"]
    assert propuesta["parametros"] == {"accion": "bloquear", "ue": "ue-4603", "forzar": False}
    assert ejecuciones == []
    # El modelo recibió el aviso, y el operador no lo ve en su historial
    assert any("Aviso del sistema" in m.content for m in modelo.llamadas[1] if m.type == "human")
    mensajes = cliente.get(f"/api/asistente/hilos/{ev[-1]['hilo_id']}").json()["mensajes"]
    assert not any("Aviso del sistema" in m["texto"] for m in mensajes)


def test_la_correccion_no_se_repite_si_el_modelo_insiste(montar):
    cliente, modelo = montar(
        AIMessage(content="Propongo parar el gNB."), AIMessage(content="Propongo parar el gNB, de verdad.")
    )
    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "para el gNB"}))
    assert len(de_tipo(ev, "aviso")) == 1 and len(modelo.llamadas) == 2
    assert not de_tipo(ev, "propuesta")


def test_hablar_de_una_propuesta_ya_hecha_no_dispara_la_correccion(montar, ejecuciones):
    cliente, modelo = montar(
        llamada("parar_simulacion", id_="s1"), AIMessage(content="La propuesta se ha rechazado.")
    )
    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "para la simulación"}))
    eventos(cliente.post(f"/api/asistente/hilos/{ev[-1]['hilo_id']}/rechazar", json={"propuesta_id": "s1"}))
    assert len(modelo.llamadas) == 2  # sin vuelta extra de corrección


# --- Acciones sobre UEs: recomendación, aviso y acción forzada ----------------------------------


@pytest.fixture()
def seguridad(monkeypatch):
    """Seguridad UE con el control activado sobre los UEs de ejemplo (sin sudo ni procesos):
    ue-4603 tiene recomendado bloquear y ue-4601, limitar."""
    from app.modules.seguridad_ue import router as su
    from app.modules.seguridad_ue.collectors import mock
    from app.modules.seguridad_ue.historial import Historial
    from app.modules.seguridad_ue.schemas import EstadoControl, Modo

    class Lab:
        hechas = []

        def motivo_desactivado(self):
            return None

        def estado(self):
            return EstadoControl(habilitado=True)

        def bloquear(self, ue, imsi, rnti, motivo, motivos=None):
            self.hechas.append(("bloquear", ue, motivo))
            return f"UE {ue} bloqueado"

        def limitar(self, ue, imsi, motivos=None):
            self.hechas.append(("limitar", ue, ""))
            return f"UE {ue} limitado"

        def liberar(self, ue, imsi, motivos=None):
            self.hechas.append(("liberar", ue, ""))
            return f"UE {ue} liberado"

    class Contexto:
        source = "real"
        lab = Lab()
        historial = Historial(None)

        def observaciones(self, ahora):
            return [o.model_copy(update={"controlable": True}) for o in mock.observaciones(ahora)], []

        def disponibles(self):
            return su.ACCIONES_LAB, ""

        def anotar_cambios(self, ues):
            pass

    ctx = Contexto()
    ctx.lab.hechas = []
    monkeypatch.setattr(su, "contexto", lambda: ctx)
    monkeypatch.setattr(su, "modo_actual", lambda: Modo.semiautomatico)
    return ctx


def bloquear(ue, forzar=False, id_="b1"):
    args = {"accion": "bloquear", "ue": ue}
    if forzar:
        args["forzar"] = True
    return llamada("actuar_sobre_ue", args, id_=id_)


def test_la_accion_recomendada_crea_una_tarjeta_normal_y_se_ejecuta(montar, seguridad):
    cliente, _modelo = montar(bloquear("ue-4603"), AIMessage(content="Bloqueado."))
    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "bloquea el ue-4603"}))
    p = de_tipo(ev, "propuesta")[0]["propuesta"]
    assert p["aviso"] is None and "(forzado)" not in p["titulo"]
    ev2 = eventos(cliente.post(f"/api/asistente/hilos/{ev[-1]['hilo_id']}/aprobar", json={"propuesta_id": "b1"}))
    assert ev2[0]["propuesta"]["estado"] == "aplicada"
    accion, ue, motivo = seguridad.lab.hechas[0]
    assert (accion, ue) == ("bloquear", "ue-4603") and "forzado" not in motivo


def test_una_accion_no_recomendada_avisa_pregunta_y_solo_tras_confirmar_crea_la_tarjeta(montar, seguridad):
    cliente, modelo = montar(
        bloquear("ue-4601", id_="b1"),
        AIMessage(content="Las reglas recomiendan limitarlo, no bloquearlo. ¿Seguro que quieres bloquearlo?"),
        bloquear("ue-4601", forzar=True, id_="b2"),
        AIMessage(content="Bloqueado."),
    )
    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "bloquea el ue-4601"}))
    hilo = ev[-1]["hilo_id"]
    assert not de_tipo(ev, "propuesta") and not de_tipo(ev, "aviso")
    aviso = [m for m in modelo.llamadas[1] if isinstance(m, ToolMessage)][0].content
    assert "NO recomiendan «bloquear»" in aviso and "limitar" in aviso and "forzar=true" in aviso

    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "sí", "hilo_id": hilo}))
    p = de_tipo(ev, "propuesta")[0]["propuesta"]
    assert p["titulo"] == "Bloquear el UE ue-4601 (forzado)" and p["riesgo"] == "alto"
    assert "no recomiendan" in p["aviso"] and p["parametros"]["forzar"] is True
    assert seguridad.lab.hechas == []  # el «sí» del chat no ejecuta nada

    ev2 = eventos(cliente.post(f"/api/asistente/hilos/{hilo}/aprobar", json={"propuesta_id": "b2"}))
    assert ev2[0]["propuesta"]["estado"] == "aplicada"
    accion, ue, motivo = seguridad.lab.hechas[0]
    assert (accion, ue) == ("bloquear", "ue-4601") and motivo.startswith("forzado por el operador")
    auditoria = cliente.get("/api/asistente/propuestas").json()["propuestas"][0]
    assert auditoria["aviso"] and auditoria["estado"] == "aplicada"


def test_forzar_sin_haber_avisado_antes_no_crea_tarjeta(montar, seguridad):
    cliente, modelo = montar(bloquear("ue-4601", forzar=True), AIMessage(content="Primero compruebo."))
    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "bloquea ya el ue-4601"}))
    assert not de_tipo(ev, "propuesta")
    respuesta = [m for m in modelo.llamadas[1] if isinstance(m, ToolMessage)][0].content
    assert "Antes de forzar" in respuesta


def test_forzar_una_accion_que_si_esta_recomendada_da_una_tarjeta_normal(montar, seguridad):
    cliente, _modelo = montar(bloquear("ue-4603", forzar=True))
    p = de_tipo(eventos(cliente.post("/api/asistente/chat", json={"texto": "bloquea ue-4603"})), "propuesta")[0]
    assert p["propuesta"]["parametros"]["forzar"] is False and p["propuesta"]["aviso"] is None


def test_sin_control_no_hay_tarjeta_y_el_modelo_recibe_el_motivo(montar):
    # Datos de ejemplo: el control del laboratorio está desactivado
    cliente, modelo = montar(bloquear("ue-4603"), AIMessage(content="No se puede."))
    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "bloquea el ue-4603"}))
    assert not de_tipo(ev, "propuesta")
    motivo = [m for m in modelo.llamadas[1] if isinstance(m, ToolMessage)][0].content
    assert "control del laboratorio está desactivado" in motivo and "scripts/arrancar.sh (sin --mock)" in motivo


def test_un_ue_inexistente_no_crea_tarjeta(montar, seguridad):
    cliente, modelo = montar(bloquear("ue-0000"), AIMessage(content="No existe."))
    assert not de_tipo(eventos(cliente.post("/api/asistente/chat", json={"texto": "bloquea ue-0000"})), "propuesta")
    assert "no existe" in [m for m in modelo.llamadas[1] if isinstance(m, ToolMessage)][0].content


def test_al_aprobar_no_se_repite_la_comprobacion_previa(montar, seguridad, monkeypatch):
    # Tras bloquear, la recomendación pasa a «liberar»: si se repitiera la comprobación al reanudar,
    # el agente contaría que la acción no estaba recomendada.
    from app.modules.asistente import herramientas

    original = herramientas.revisar_accion_ue
    llamadas = []

    async def contada(cliente, args, anteriores):
        llamadas.append(args.ue)
        return await original(cliente, args, anteriores)

    monkeypatch.setattr(herramientas, "revisar_accion_ue", contada)
    cliente, modelo = montar(bloquear("ue-4603"), AIMessage(content="Hecho."))
    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "bloquea el ue-4603"}))
    eventos(cliente.post(f"/api/asistente/hilos/{ev[-1]['hilo_id']}/aprobar", json={"propuesta_id": "b1"}))
    assert llamadas == ["ue-4603"]
    decision = [m for m in modelo.llamadas[1] if isinstance(m, ToolMessage) and m.tool_call_id == "b1"][0]
    assert "aprobado" in decision.content



def test_el_modelo_de_ollama_usa_url_token_y_tiempo_de_espera(monkeypatch):
    pytest.importorskip("langchain_ollama")
    from app.modules.asistente.agente import modelo_ollama

    monkeypatch.setenv("NEMOTEL_OLLAMA_URL", "https://ia.ejemplo.org")
    monkeypatch.setenv("NEMOTEL_OLLAMA_MODELO", "qwen3.5:9b")
    monkeypatch.setenv("NEMOTEL_OLLAMA_TOKEN", "secreto-123")
    monkeypatch.setenv("NEMOTEL_OLLAMA_TIMEOUT", "30")
    llm = modelo_ollama(AjustesAsistente())
    assert (llm.model, llm.base_url) == ("qwen3.5:9b", "https://ia.ejemplo.org")
    assert llm.client_kwargs["headers"] == {"Authorization": "Bearer secreto-123"}
    assert llm.client_kwargs["timeout"] == 30.0


def test_los_errores_de_autenticacion_y_tiempo_se_explican_sin_el_token():
    a = AjustesAsistente(ollama_url="https://u:clave@ia.ejemplo.org", ollama_token="secreto-123")

    class Error401(Exception):
        status_code = 401

    texto = explicar_error(Error401("unauthorized"), a)
    assert "NEMOTEL_OLLAMA_TOKEN" in texto and "clave" not in texto
    assert "NEMOTEL_OLLAMA_TIMEOUT" in explicar_error(TimeoutError("timed out"), a)
    assert "secreto-123" not in explicar_error(Exception("fallo con Bearer secreto-123"), a)


def test_los_resultados_de_preguntas_anteriores_no_llegan_enteros_al_modelo(montar):
    cliente, modelo = montar(
        llamada("salud", id_="s1"), AIMessage(content="RAM al 87 %."),
        llamada("salud", id_="s2"), AIMessage(content="Sigue al 87 %."),
    )
    hilo = eventos(cliente.post("/api/asistente/chat", json={"texto": "¿RAM?"}))[-1]["hilo_id"]
    eventos(cliente.post("/api/asistente/chat", json={"texto": "¿Y ahora?", "hilo_id": hilo}))

    ultima = {m.tool_call_id: m.content for m in modelo.llamadas[-1] if isinstance(m, ToolMessage)}
    assert "omitido" in ultima["s1"] and "global_status" in ultima["s2"]
    assert any(m.content == "RAM al 87 %." for m in modelo.llamadas[-1])  # sus respuestas se conservan
    # El historial guardado conserva el resultado completo
    mensajes = cliente.get(f"/api/asistente/hilos/{hilo}").json()["mensajes"]
    assert "global_status" in [m for m in mensajes if m["rol"] == "herramienta"][0]["texto"]


# --- Datos sin consultar ---------------------------------------------------------------------------


def test_una_respuesta_con_cifras_sin_consultar_no_llega_y_se_corrige(montar):
    cliente, modelo = montar(
        AIMessage(content="| ue-4601 | -9.5 dB | 2.1 % |"),  # inventado: no ha consultado nada
        llamada("salud", id_="s1"),
        AIMessage(content="El UE 0x4601 tiene un SNR de 26,4 dB."),
    )
    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "¿Cómo están los UEs?"}))
    texto = "".join(e["texto"] for e in de_tipo(ev, "texto"))
    assert "-9.5" not in texto and texto == "El UE 0x4601 tiene un SNR de 26,4 dB."
    assert "sin consultar los datos" in de_tipo(ev, "aviso")[0]["detalle"]
    assert [e["nombre"] for e in de_tipo(ev, "herramienta")] == ["salud"]
    assert any("Aviso del sistema" in m.content for m in modelo.llamadas[1] if m.type == "human")


def test_una_respuesta_sin_cifras_ni_consulta_no_se_corrige(montar):
    cliente, modelo = montar(AIMessage(content="Hola, ¿en qué puedo ayudarte?"))
    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "hola"}))
    assert not de_tipo(ev, "aviso") and len(modelo.llamadas) == 1
    assert "".join(e["texto"] for e in de_tipo(ev, "texto")) == "Hola, ¿en qué puedo ayudarte?"


def test_si_insiste_en_no_consultar_se_le_corrige_solo_una_vez(montar):
    cliente, modelo = montar(AIMessage(content="Hay 3 UEs."), AIMessage(content="Hay 3 UEs, seguro."))
    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "¿Cuántos UEs hay?"}))
    assert len(de_tipo(ev, "aviso")) == 1 and len(modelo.llamadas) == 2
    assert "".join(e["texto"] for e in de_tipo(ev, "texto")) == "Hay 3 UEs, seguro."


def test_con_datos_ya_consultados_las_cifras_no_se_corrigen(montar):
    cliente, modelo = montar(llamada("salud"), AIMessage(content="RAM al 87 %."))
    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "¿RAM?"}))
    assert not de_tipo(ev, "aviso") and len(modelo.llamadas) == 2



# --- Filtro de alcance ----------------------------------------------------------------------------


class Clasificador:
    """Filtro falso: atiende salvo los mensajes de `rechazar`, y apunta lo que recibe."""

    def __init__(self, *rechazar):
        self.rechazar = set(rechazar)
        self.vistos = []

    async def __call__(self, texto, anterior):
        self.vistos.append((texto, anterior))
        return texto not in self.rechazar


def test_lo_que_no_trata_de_la_red_recibe_el_rechazo_sin_pasar_por_el_agente(montar):
    from app.modules.asistente.prompt import FUERA_DE_ALCANCE

    filtro = Clasificador("¿Cuál es la capital de España?")
    cliente, modelo = montar(AIMessage(content="Hola."), clasificador=filtro)
    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "¿Cuál es la capital de España?"}))
    assert "".join(e["texto"] for e in de_tipo(ev, "texto")) == FUERA_DE_ALCANCE
    assert modelo.llamadas == [] and not de_tipo(ev, "herramienta")

    # La conversación sigue con normalidad, y el filtro ve la última respuesta del asistente
    hilo = ev[-1]["hilo_id"]
    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "hola", "hilo_id": hilo}))
    assert "".join(e["texto"] for e in de_tipo(ev, "texto")) == "Hola."
    assert filtro.vistos[-1] == ("hola", FUERA_DE_ALCANCE)
    mensajes = cliente.get(f"/api/asistente/hilos/{hilo}").json()["mensajes"]
    assert [m["rol"] for m in mensajes] == ["usuario", "asistente", "usuario", "asistente"]


def test_al_aprobar_no_se_vuelve_a_pasar_por_el_filtro(montar, ejecuciones):
    filtro = Clasificador()
    cliente, _modelo = montar(
        llamada("controlar_laboratorio", {"accion": "parar_gnb"}, id_="a1"),
        AIMessage(content="Parado."),
        clasificador=filtro,
    )
    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "para el gNB"}))
    eventos(cliente.post(f"/api/asistente/hilos/{ev[-1]['hilo_id']}/aprobar", json={"propuesta_id": "a1"}))
    assert len(filtro.vistos) == 1
    assert ejecuciones == [("controlar_laboratorio", {"accion": "parar_gnb"})]


def test_el_filtro_usa_el_mismo_continuo_que_el_agente_con_respuestas_cortas():
    import asyncio

    from app.modules.asistente.agente import clasificador_ollama
    from app.modules.asistente.continuum import Disponibilidad, ModeloContinuo, Nivel

    creados = []

    class Respuesta:
        content = "NO"
        response_metadata = {}

    class Modelo:
        async def ainvoke(self, mensajes):
            return Respuesta()

    def fabrica(nivel, **opciones):
        creados.append((nivel.nombre, opciones))
        return Modelo()

    class Siempre(Disponibilidad):
        async def sondear(self, nivel):
            return True, None, True

    llm = ModeloContinuo([Nivel("edge", "http://x", "qwen3.5:9b")], fabrica, Siempre())
    clasificar = clasificador_ollama(AjustesAsistente(razonar=False), llm)
    assert asyncio.run(clasificar("¿capital de España?", None)) is False
    assert creados == [("edge", {"num_predict": 8, "razonar": False})]  # mismo nivel, corta y sin razonar


def test_al_consultar_salud_llega_la_tarjeta_de_estado_antes_de_la_respuesta(montar):
    cliente, modelo = montar(llamada("salud"), AIMessage(content="La red está en aviso."))
    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "¿Cómo está el sistema?"}))
    tipos = [e["tipo"] for e in ev]
    assert tipos.index("estado") < tipos.index("texto")
    estado = de_tipo(ev, "estado")[0]["estado"]
    assert estado["estado"] == "warning" and len(estado["elementos"]) == 4
    # El modelo recibe los datos, no el resumen de la tarjeta (va aparte, como artefacto)
    resultado = [m for m in modelo.llamadas[1] if isinstance(m, ToolMessage)][0]
    assert "global_status" in resultado.content and "titular" not in resultado.content


def test_las_demas_herramientas_no_envian_tarjeta_de_estado(montar):
    cliente, _modelo = montar(llamada("reglas_seguridad"), AIMessage(content="Hay tres reglas."))
    assert not de_tipo(eventos(cliente.post("/api/asistente/chat", json={"texto": "¿Qué reglas hay?"})), "estado")



def test_el_historial_conserva_las_tarjetas_de_estado_y_de_acciones(montar, ejecuciones):
    cliente, _modelo = montar(
        llamada("salud", id_="s1"),
        AIMessage(content="Todo en aviso."),
        llamada("controlar_laboratorio", {"accion": "parar_gnb"}, id_="a1"),
        AIMessage(content="Parado."),
    )
    hilo = eventos(cliente.post("/api/asistente/chat", json={"texto": "¿Estado?"}))[-1]["hilo_id"]
    eventos(cliente.post("/api/asistente/chat", json={"texto": "para el gNB", "hilo_id": hilo}))
    pendiente = cliente.get(f"/api/asistente/hilos/{hilo}").json()
    assert pendiente["pendiente"]["id"] == "a1"
    assert not any(m.get("propuesta") for m in pendiente["mensajes"])  # aún sin decidir: va en «pendiente»

    eventos(cliente.post(f"/api/asistente/hilos/{hilo}/aprobar", json={"propuesta_id": "a1"}))
    datos = cliente.get(f"/api/asistente/hilos/{hilo}").json()
    herramientas = [m for m in datos["mensajes"] if m["rol"] == "herramienta"]
    assert herramientas[0]["estado"]["estado"] == "warning" and herramientas[0]["propuesta"] is None
    assert herramientas[1]["propuesta"]["id"] == "a1" and herramientas[1]["propuesta"]["estado"] == "aplicada"
    assert datos["pendiente"] is None


def test_recordar_cifras_de_la_conversacion_no_provoca_correccion(montar):
    cliente, modelo = montar(
        llamada("salud", id_="s1"),
        AIMessage(content="La RAM del gNB está al 87 %."),
        AIMessage(content="Me preguntaste por la RAM del gNB, que estaba al 87 %."),
    )
    hilo = eventos(cliente.post("/api/asistente/chat", json={"texto": "¿Cómo está la RAM del gNB?"}))[-1]["hilo_id"]
    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "¿Qué te pregunté antes?", "hilo_id": hilo}))
    assert not de_tipo(ev, "aviso") and len(modelo.llamadas) == 3
    assert "87 %" in "".join(e["texto"] for e in de_tipo(ev, "texto"))


def test_la_respuesta_descartada_por_cifras_sin_consultar_no_aparece_en_el_historial(montar):
    cliente, _modelo = montar(
        AIMessage(content="Hay 5 UEs."), llamada("salud", id_="s1"), AIMessage(content="Hay 3 UEs en celda.")
    )
    hilo = eventos(cliente.post("/api/asistente/chat", json={"texto": "¿Cuántos UEs hay?"}))[-1]["hilo_id"]
    textos = [m["texto"] for m in cliente.get(f"/api/asistente/hilos/{hilo}").json()["mensajes"] if m["rol"] == "asistente"]
    assert textos == ["Hay 3 UEs en celda."]


def test_explicar_lo_que_puede_hacer_con_cifras_de_sus_herramientas_no_provoca_correccion(montar):
    cliente, modelo = montar(AIMessage(content="Puedo ver la salud en ventanas de 15m, 1h o 24h y simular hasta 100 Mb/s durante 300 s."))
    ev = eventos(cliente.post("/api/asistente/chat", json={"texto": "¿Qué puedes hacer?"}))
    assert not de_tipo(ev, "aviso") and len(modelo.llamadas) == 1
