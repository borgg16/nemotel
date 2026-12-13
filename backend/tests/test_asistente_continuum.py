"""Continuo Edge-Cloud del asistente (continuum.py): niveles Cloud → Fog → Edge, disponibilidad con
memoria y modelo que pasa al siguiente nivel si uno falla. Sin Ollama: modelos y sondas falsos."""

import asyncio
import json

import httpx
import pytest

from app.modules.asistente.ajustes import AjustesAsistente
from app.modules.asistente.continuum import (
    Disponibilidad,
    ModeloContinuo,
    Nivel,
    SinNiveles,
    es_fallo_del_nivel,
    leer_niveles,
)

VARIABLES = [
    f"NEMOTEL_{n}_OLLAMA_{c}" for n in ("CLOUD", "FOG", "EDGE") for c in ("URL", "MODELO", "TOKEN", "TIMEOUT")
] + ["NEMOTEL_OLLAMA_URL", "NEMOTEL_OLLAMA_MODELO", "NEMOTEL_OLLAMA_TOKEN", "NEMOTEL_OLLAMA_TIMEOUT"]


@pytest.fixture(autouse=True)
def entorno_limpio(monkeypatch):
    for variable in VARIABLES:
        monkeypatch.delenv(variable, raising=False)


CLOUD = Nivel("cloud", "https://cloud", "qwen3.5:27b")
FOG = Nivel("fog", "http://fog:11434", "qwen3.5:9b")
EDGE = Nivel("edge", "http://127.0.0.1:11434", "qwen3.5:9b")


# --- Configuración ------------------------------------------------------------------------------


def test_sin_configurar_no_hay_ningun_nivel():
    from app.modules.asistente.continuum import superior_e_inferior

    assert leer_niveles(AjustesAsistente()) == []
    assert superior_e_inferior([]) == (None, None)


def test_edge_con_el_ollama_local_es_a_la_vez_superior_e_inferior(monkeypatch):
    from app.modules.asistente.continuum import superior_e_inferior

    monkeypatch.setenv("NEMOTEL_EDGE_OLLAMA_URL", "http://127.0.0.1:11434")
    niveles = leer_niveles(AjustesAsistente())
    assert [(n.nombre, n.url, n.modelo) for n in niveles] == [("edge", "http://127.0.0.1:11434", "qwen3.5:9b")]
    superior, inferior = superior_e_inferior(niveles)
    assert superior is inferior and superior.nombre == "edge"


@pytest.mark.parametrize(
    "configurados,esperado",
    [
        (("cloud", "fog", "edge"), ["cloud", "fog", "edge"]),
        (("cloud", "edge"), ["cloud", "edge"]),
        (("cloud", "fog"), ["cloud", "fog"]),
        (("fog", "edge"), ["fog", "edge"]),
        (("fog",), ["fog"]),
    ],
)
def test_cualquier_nivel_puede_faltar_y_el_orden_es_siempre_cloud_fog_edge(monkeypatch, configurados, esperado):
    from app.modules.asistente.continuum import superior_e_inferior

    for nombre in reversed(configurados):  # el orden en que se definen no importa
        monkeypatch.setenv(f"NEMOTEL_{nombre.upper()}_OLLAMA_URL", f"http://{nombre}:11434")
    niveles = leer_niveles(AjustesAsistente())
    assert [n.nombre for n in niveles] == esperado
    superior, inferior = superior_e_inferior(niveles)
    assert (superior.nombre, inferior.nombre) == (esperado[0], esperado[-1])


def test_cloud_y_fog_se_anaden_con_su_url_y_quedan_por_encima_de_edge(monkeypatch):
    monkeypatch.setenv("NEMOTEL_CLOUD_OLLAMA_URL", "https://ia.ejemplo.org/")
    monkeypatch.setenv("NEMOTEL_CLOUD_OLLAMA_MODELO", "qwen3.5:27b")
    monkeypatch.setenv("NEMOTEL_CLOUD_OLLAMA_TOKEN", "secreto-cloud")
    monkeypatch.setenv("NEMOTEL_CLOUD_OLLAMA_TIMEOUT", "60")
    monkeypatch.setenv("NEMOTEL_FOG_OLLAMA_URL", "http://fog.lab:11434")
    monkeypatch.setenv("NEMOTEL_EDGE_OLLAMA_URL", "http://127.0.0.1:11434")
    niveles = leer_niveles(AjustesAsistente())
    assert [n.nombre for n in niveles] == ["cloud", "fog", "edge"]
    cloud, fog, _edge = niveles
    assert (cloud.url, cloud.modelo, cloud.timeout) == ("https://ia.ejemplo.org", "qwen3.5:27b", 60.0)
    assert cloud.cabeceras == {"Authorization": "Bearer secreto-cloud"} and "secreto" not in repr(cloud)
    assert (fog.modelo, fog.token) == ("qwen3.5:9b", None)  # sin modelo propio: el de siempre


def test_edge_acepta_sus_variables_y_si_no_las_de_siempre(monkeypatch):
    monkeypatch.setenv("NEMOTEL_OLLAMA_URL", "http://otra:11434")
    monkeypatch.setenv("NEMOTEL_OLLAMA_MODELO", "lfm2.5:8b")
    assert (leer_niveles(AjustesAsistente())[-1].url, leer_niveles(AjustesAsistente())[-1].modelo) == (
        "http://otra:11434",
        "lfm2.5:8b",
    )
    monkeypatch.setenv("NEMOTEL_EDGE_OLLAMA_URL", "http://edge:11434")
    monkeypatch.setenv("NEMOTEL_EDGE_OLLAMA_MODELO", "qwen3.5:4b")
    edge = leer_niveles(AjustesAsistente())[-1]
    assert (edge.url, edge.modelo) == ("http://edge:11434", "qwen3.5:4b")


def test_la_url_con_credenciales_no_se_muestra():
    assert Nivel("cloud", "https://u:clave@ia.ejemplo.org", "m").url_visible == "https://ia.ejemplo.org"


# --- Disponibilidad -----------------------------------------------------------------------------


class Reloj:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class SondaFalsa(Disponibilidad):
    """Disponibilidad con sondas inventadas: `arriba` dice qué niveles responden."""

    def __init__(self, *arriba, reloj=None):
        super().__init__(ttl=30, reloj=reloj or Reloj())
        self.arriba = set(arriba)
        self.sondeos = []

    async def sondear(self, nivel):
        self.sondeos.append(nivel.nombre)
        if nivel.nombre in self.arriba:
            return True, None, True
        return False, f"no se puede conectar con {nivel.url_visible}", False


def test_la_disponibilidad_se_recuerda_y_se_vuelve_a_comprobar_pasado_el_ttl():
    reloj = Reloj()
    disp = SondaFalsa(reloj=reloj)
    assert asyncio.run(disp.estado(CLOUD))[0] is False
    disp.arriba.add("cloud")
    reloj.t = 10
    assert asyncio.run(disp.estado(CLOUD))[0] is False and disp.sondeos == ["cloud"]  # recordado
    reloj.t = 31
    assert asyncio.run(disp.estado(CLOUD))[0] is True and disp.sondeos == ["cloud", "cloud"]  # Cloud vuelve
    disp.marcar_caido(CLOUD, "se cayó")
    assert asyncio.run(disp.estado(CLOUD)) == (False, "se cayó")
    assert asyncio.run(disp.estado(CLOUD, forzar=True))[0] is True


def test_la_sonda_distingue_caido_token_rechazado_y_modelo_ausente(monkeypatch):
    respuestas = {}

    class Respuesta:
        def __init__(self, codigo, modelos=()):
            self.status_code = codigo
            self._modelos = modelos

        def json(self):
            return {"models": [{"name": m} for m in self._modelos]}

    async def get(self, url):
        r = respuestas[url]
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    disp = Disponibilidad()
    respuestas["https://cloud/api/tags"] = httpx.ConnectError("refused")
    respuestas["http://fog:11434/api/tags"] = Respuesta(401)
    respuestas["http://127.0.0.1:11434/api/tags"] = Respuesta(200, ["llama3.1:8b"])
    cloud = asyncio.run(disp.sondear(CLOUD))
    fog = asyncio.run(disp.sondear(FOG))
    edge = asyncio.run(disp.sondear(EDGE))
    assert cloud[0] is False and "ollama serve" in cloud[1] and cloud[2] is False
    assert fog[0] is False and "NEMOTEL_FOG_OLLAMA_TOKEN" in fog[1] and fog[2] is True
    assert edge[0] is False and "ollama pull qwen3.5:9b" in edge[1] and edge[2] is True
    respuestas["http://127.0.0.1:11434/api/tags"] = Respuesta(200, ["qwen3.5:9b"])
    assert asyncio.run(disp.sondear(EDGE)) == (True, None, True)


# --- Modelo continuo -----------------------------------------------------------------------------


class Respuesta:
    def __init__(self, texto):
        self.content = texto
        self.response_metadata = {}


class ModeloNivel:
    """Modelo falso de un nivel: responde con su nombre o lanza el error que se le dé."""

    def __init__(self, nombre, error=None):
        self.nombre = nombre
        self.error = error
        self.recibidos = []
        self.herramientas = None

    def bind_tools(self, herramientas):
        self.herramientas = herramientas
        return self

    async def ainvoke(self, mensajes, *args, **kwargs):
        self.recibidos.append(list(mensajes))
        if self.error:
            raise self.error
        return Respuesta(f"respuesta de {self.nombre}")


def continuo(disp, errores=None, niveles=(CLOUD, FOG, EDGE)):
    modelos = {}
    opciones_vistas = []

    def fabrica(nivel, **opciones):
        opciones_vistas.append((nivel.nombre, opciones))
        modelos[nivel.nombre] = ModeloNivel(nivel.nombre, (errores or {}).get(nivel.nombre))
        return modelos[nivel.nombre]

    return ModeloContinuo(list(niveles), fabrica, disp), modelos, opciones_vistas


def test_usa_el_nivel_mas_potente_disponible():
    llm, modelos, _ = continuo(SondaFalsa("cloud", "fog", "edge"))
    r = asyncio.run(llm.ainvoke(["hola"]))
    assert r.content == "respuesta de cloud" and r.response_metadata["nivel"] == "cloud"
    assert list(modelos) == ["cloud"]  # los demás ni se crean


def test_si_cloud_no_esta_pasa_a_fog_y_si_no_a_edge():
    llm, _, _ = continuo(SondaFalsa("fog", "edge"))
    assert asyncio.run(llm.ainvoke(["hola"])).response_metadata["nivel"] == "fog"
    llm, _, _ = continuo(SondaFalsa("edge"))
    r = asyncio.run(llm.ainvoke(["hola"]))
    assert (r.response_metadata["nivel"], r.response_metadata["nivel_modelo"]) == ("edge", "qwen3.5:9b")


def test_si_el_nivel_falla_al_llamarlo_se_marca_caido_y_se_repite_en_el_siguiente_con_el_mismo_contexto():
    disp = SondaFalsa("cloud", "fog", "edge")
    llm, modelos, _ = continuo(disp, errores={"cloud": httpx.ConnectError("refused")})
    conversacion = ["sistema", "pregunta 1", "respuesta 1", "pregunta 2"]
    r = asyncio.run(llm.ainvoke(conversacion))
    assert r.response_metadata["nivel"] == "fog"
    assert modelos["cloud"].recibidos == [conversacion] and modelos["fog"].recibidos == [conversacion]
    assert asyncio.run(disp.estado(CLOUD))[0] is False  # recordado como caído
    asyncio.run(llm.ainvoke(["otra"]))
    assert len(modelos["cloud"].recibidos) == 1  # no se vuelve a intentar hasta pasado el TTL


def test_un_error_que_no_es_del_nivel_no_se_repite_en_otro():
    llm, modelos, _ = continuo(SondaFalsa("cloud", "fog", "edge"), errores={"cloud": ValueError("mensaje mal formado")})
    with pytest.raises(ValueError):
        asyncio.run(llm.ainvoke(["hola"]))
    assert "fog" not in modelos


def test_sin_ningun_nivel_disponible_explica_que_le_pasa_a_cada_uno():
    llm, _, _ = continuo(SondaFalsa())
    with pytest.raises(SinNiveles) as error:
        asyncio.run(llm.ainvoke(["hola"]))
    texto = str(error.value)
    assert "Cloud: no se puede conectar con https://cloud" in texto and "Edge:" in texto


def test_bind_tools_y_las_opciones_llegan_al_modelo_de_cada_nivel():
    llm, modelos, opciones = continuo(SondaFalsa("fog", "edge"))
    corto = llm.bind_tools(["h1"]).con_opciones(num_predict=8)
    asyncio.run(corto.ainvoke(["hola"]))
    assert opciones == [("fog", {"num_predict": 8})] and modelos["fog"].herramientas == ["h1"]


@pytest.mark.parametrize(
    "error,es_del_nivel",
    [
        (httpx.ConnectError("refused"), True),
        (httpx.ReadTimeout("timed out"), True),
        (ConnectionError("x"), True),
        (type("E", (Exception,), {"status_code": 401})("unauthorized"), True),
        (type("E", (Exception,), {"status_code": 404})('model "x" not found'), True),
        (type("E", (Exception,), {"status_code": 503})("busy"), True),
        (ValueError("datos"), False),
        (type("E", (Exception,), {"status_code": 400})("bad request"), False),
    ],
)
def test_que_errores_hacen_pasar_al_siguiente_nivel(error, es_del_nivel):
    assert es_fallo_del_nivel(error) is es_del_nivel


# --- Con el agente y la API --------------------------------------------------------------------


def test_al_cambiar_de_nivel_en_mitad_de_la_conversacion_el_nuevo_recibe_el_contexto_anterior():
    pytest.importorskip("langgraph")
    from fastapi.testclient import TestClient
    from langchain_core.messages import AIMessage

    from app.main import app
    from app.modules.asistente import router as modulo
    from app.modules.asistente.agente import Asistente
    from app.modules.asistente.auditoria import Auditoria

    class ModeloChat:
        def __init__(self, nombre):
            self.nombre = nombre
            self.recibidos = []

        def bind_tools(self, herramientas):
            return self

        async def ainvoke(self, mensajes, *args, **kwargs):
            self.recibidos.append(list(mensajes))
            return AIMessage(content=f"Responde {self.nombre}.")

    modelos = {"cloud": ModeloChat("cloud"), "edge": ModeloChat("edge")}
    disp = SondaFalsa("cloud", "edge")
    llm = ModeloContinuo([CLOUD, EDGE], lambda nivel, **o: modelos[nivel.nombre], disp)
    asistente = Asistente(app, llm, AjustesAsistente(), Auditoria(None))
    app.dependency_overrides[modulo.obtener_asistente] = lambda: asistente
    try:
        with TestClient(app, headers={"X-Nemotel": "1"}) as cliente:

            def chat(texto, hilo=None):
                r = cliente.post("/api/asistente/chat", json={"texto": texto, "hilo_id": hilo})
                return [json.loads(linea[5:]) for linea in r.text.splitlines() if linea.startswith("data:")]

            ev = chat("Primera pregunta")
            hilo = ev[-1]["hilo_id"]
            assert [e for e in ev if e["tipo"] == "nivel"][0]["etiqueta"] == "Cloud"

            disp.marcar_caido(CLOUD, "Cloud se ha caído")  # cambia el nivel en mitad de la conversación
            ev = chat("Segunda pregunta", hilo)
            assert [e for e in ev if e["tipo"] == "nivel"][0]["nivel"] == "edge"

            # Edge recibe toda la conversación anterior, incluida la respuesta que dio Cloud
            vistos = [(type(m).__name__, m.content) for m in modelos["edge"].recibidos[0][1:]]
            assert vistos == [
                ("HumanMessage", "Primera pregunta"),
                ("AIMessage", "Responde cloud."),
                ("HumanMessage", "Segunda pregunta"),
            ]
            mensajes = cliente.get(f"/api/asistente/hilos/{hilo}").json()["mensajes"]
            assert [m.get("nivel") for m in mensajes if m["rol"] == "asistente"] == ["cloud", "edge"]
    finally:
        app.dependency_overrides.clear()


def test_estado_informa_de_cada_nivel_y_del_activo(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.modules.asistente import continuum
    from app.modules.asistente import router as modulo

    async def sondear(self, nivel):
        if nivel.nombre == "cloud":
            return False, "no se puede conectar con https://ia.ejemplo.org", False
        return True, None, True

    monkeypatch.setattr(continuum.Disponibilidad, "sondear", sondear)
    monkeypatch.setattr(modulo, "faltan_dependencias", lambda: [])
    monkeypatch.setenv("NEMOTEL_CLOUD_OLLAMA_URL", "https://u:clave@ia.ejemplo.org")
    monkeypatch.setenv("NEMOTEL_CLOUD_OLLAMA_TOKEN", "secreto")
    monkeypatch.setenv("NEMOTEL_FOG_OLLAMA_URL", "http://fog:11434")
    monkeypatch.setenv("NEMOTEL_EDGE_OLLAMA_URL", "http://127.0.0.1:11434")
    modulo.reiniciar()
    try:
        r = TestClient(app).get("/api/asistente/estado")
        datos = r.json()
        assert datos["disponible"] is True and datos["nivel"] == "fog"
        assert (datos["superior"], datos["inferior"]) == ("cloud", "edge")
        assert [(n["nombre"], n["disponible"]) for n in datos["niveles"]] == [
            ("cloud", False), ("fog", True), ("edge", True)
        ]
        assert datos["niveles"][0]["token"] is True and datos["niveles"][0]["url"] == "https://ia.ejemplo.org"
        assert "secreto" not in r.text and "clave" not in r.text
        assert datos["ollama_url"] == "http://fog:11434"  # los campos de siempre, del nivel activo
    finally:
        modulo.reiniciar()


# --- Ajuste al contexto de cada nivel -------------------------------------------------------------

langchain_core = pytest.importorskip("langchain_core")
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage  # noqa: E402

from app.modules.asistente.continuum import ajustar_al_contexto  # noqa: E402


def conversacion_larga(turnos=8, largo=2000):
    """Sistema + turnos antiguos (pregunta, consulta a herramienta, respuesta larga) + pregunta actual
    con su consulta en curso."""
    m = [SystemMessage(content="Eres el asistente de NEMOTEL.")]
    for i in range(turnos):
        m += [
            HumanMessage(content=f"Pregunta {i}"),
            AIMessage(content="", tool_calls=[{"name": "salud", "args": {}, "id": f"c{i}"}]),
            ToolMessage(content="x" * largo, tool_call_id=f"c{i}", name="salud"),
            AIMessage(content=f"Respuesta {i} " + "y" * largo),
        ]
    m += [
        HumanMessage(content="Pregunta actual"),
        AIMessage(content="", tool_calls=[{"name": "salud", "args": {}, "id": "actual"}]),
        ToolMessage(content="datos actuales", tool_call_id="actual", name="salud"),
    ]
    return m


def test_si_cabe_no_se_toca_nada():
    mensajes = conversacion_larga(turnos=2, largo=100)
    enviados, recorte = ajustar_al_contexto(mensajes, contexto=16384)
    assert enviados is mensajes and recorte.total == 0


def test_si_no_cabe_se_conservan_todas_las_preguntas_del_operador_y_la_pregunta_actual_entera():
    mensajes = conversacion_larga()
    copia = list(mensajes)
    enviados, recorte = ajustar_al_contexto(mensajes, contexto=4096)
    preguntas = [m.content for m in enviados if isinstance(m, HumanMessage)]
    assert preguntas == [f"Pregunta {i}" for i in range(8)] + ["Pregunta actual"]
    assert enviados[-3:] == mensajes[-3:]  # la pregunta actual y su consulta, intactas
    assert recorte.asistente > 0 and recorte.operador_acortados == recorte.operador_omitidos == 0
    assert "todos los mensajes del operador" in enviados[0].content and "recortada" in enviados[0].content
    assert mensajes == copia  # el historial original no se modifica


def test_las_consultas_antiguas_se_quitan_enteras_sin_dejar_resultados_huerfanos():
    enviados, _ = ajustar_al_contexto(conversacion_larga(), contexto=6000)
    ids_llamadas = {c["id"] for m in enviados if isinstance(m, AIMessage) for c in m.tool_calls}
    ids_resultados = {m.tool_call_id for m in enviados if isinstance(m, ToolMessage)}
    assert ids_resultados == ids_llamadas == {"actual"}


def test_se_quitan_primero_las_respuestas_mas_antiguas_del_asistente():
    enviados, _ = ajustar_al_contexto(conversacion_larga(largo=500), contexto=3500)
    respuestas = [m.content.split()[1] for m in enviados if isinstance(m, AIMessage) and m.content]
    assert respuestas and respuestas == sorted(respuestas)[-len(respuestas):]
    assert respuestas[-1] == "7"  # la más reciente es la última en irse


def test_en_un_contexto_muy_pequeno_se_acortan_y_como_ultimo_recurso_se_quitan_mensajes_del_operador():
    mensajes = [SystemMessage(content="S")]
    mensajes += [HumanMessage(content=f"P{i} " + "z" * 3000) for i in range(6)]
    mensajes += [HumanMessage(content="Pregunta actual")]
    enviados, recorte = ajustar_al_contexto(mensajes, contexto=1500)
    assert enviados[-1].content == "Pregunta actual"
    assert recorte.operador_acortados > 0
    assert all(len(m.content) <= 301 for m in enviados[1:-1])
    enviados, recorte = ajustar_al_contexto(mensajes, contexto=1100)
    assert recorte.operador_omitidos > 0 and enviados[-1].content == "Pregunta actual"
    assert "sin " in recorte.describir() and "del operador" in recorte.describir()


def test_cada_nivel_recibe_la_conversacion_ajustada_a_su_propio_contexto(monkeypatch):
    monkeypatch.setenv("NEMOTEL_CLOUD_OLLAMA_URL", "https://cloud")
    monkeypatch.setenv("NEMOTEL_CLOUD_OLLAMA_CTX", "65536")
    monkeypatch.setenv("NEMOTEL_EDGE_OLLAMA_URL", "http://127.0.0.1:11434")
    monkeypatch.setenv("NEMOTEL_EDGE_OLLAMA_CTX", "4096")
    cloud, edge = leer_niveles(AjustesAsistente())
    assert (cloud.contexto, edge.contexto) == (65536, 4096)

    mensajes = conversacion_larga()
    llm, modelos, _ = continuo(SondaFalsa("cloud", "edge"), errores={"cloud": httpx.ConnectError("x")}, niveles=(cloud, edge))
    r = asyncio.run(llm.ainvoke(mensajes))
    assert modelos["cloud"].recibidos[0] == mensajes  # en Cloud cabía entera
    assert len(modelos["edge"].recibidos[0]) < len(mensajes)  # Edge (el que respondió) la recibe recortada
    assert r.response_metadata["recortados"] > 0 and "operador" in r.response_metadata["recorte"]


def test_el_agente_avisa_del_recorte_y_la_interfaz_conserva_la_conversacion_completa():
    pytest.importorskip("langgraph")
    from fastapi.testclient import TestClient

    from app.main import app
    from app.modules.asistente import router as modulo
    from app.modules.asistente.agente import Asistente
    from app.modules.asistente.auditoria import Auditoria

    class ModeloChat:
        def __init__(self):
            self.recibidos = []

        def bind_tools(self, herramientas):
            return self

        async def ainvoke(self, mensajes, *args, **kwargs):
            self.recibidos.append(list(mensajes))
            return AIMessage(content="Respuesta larga " + "r" * 3000)

    modelo = ModeloChat()
    edge = Nivel("edge", "http://127.0.0.1:11434", "m", contexto=6000)
    llm = ModeloContinuo([edge], lambda nivel, **o: modelo, SondaFalsa("edge"))
    asistente = Asistente(app, llm, AjustesAsistente(), Auditoria(None))
    app.dependency_overrides[modulo.obtener_asistente] = lambda: asistente
    try:
        with TestClient(app, headers={"X-Nemotel": "1"}) as cliente:
            hilo = None
            avisos = []
            for i in range(6):
                r = cliente.post("/api/asistente/chat", json={"texto": f"Pregunta {i}", "hilo_id": hilo})
                ev = [json.loads(linea[5:]) for linea in r.text.splitlines() if linea.startswith("data:")]
                hilo = ev[-1]["hilo_id"]
                avisos += [e["detalle"] for e in ev if e["tipo"] == "aviso"]
            assert any("no cabe entera en el contexto de Edge (6000 tokens)" in a for a in avisos)
            ultima = modelo.recibidos[-1]
            assert [m.content for m in ultima if isinstance(m, HumanMessage)] == [f"Pregunta {i}" for i in range(6)]
            assert sum(isinstance(m, AIMessage) for m in ultima) < 5  # respuestas antiguas fuera
            mensajes = cliente.get(f"/api/asistente/hilos/{hilo}").json()["mensajes"]
            assert [m["rol"] for m in mensajes] == ["usuario", "asistente"] * 6  # la interfaz, completa
    finally:
        app.dependency_overrides.clear()



def test_sin_ningun_nivel_el_asistente_no_esta_disponible_y_explica_como_configurarlo(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.modules.asistente import router as modulo

    monkeypatch.setattr(modulo, "faltan_dependencias", lambda: [])
    modulo.reiniciar()
    try:
        datos = TestClient(app).get("/api/asistente/estado").json()
        assert datos["disponible"] is False and datos["niveles"] == []
        assert (datos["superior"], datos["inferior"]) == (None, None)
        assert "nemotel.env.example" in datos["motivo"] and "NEMOTEL_EDGE_OLLAMA_URL" in datos["motivo"]
    finally:
        modulo.reiniciar()
    llm, _, _ = continuo(SondaFalsa(), niveles=())
    with pytest.raises(SinNiveles, match="No hay ningún nivel"):
        asyncio.run(llm.ainvoke(["hola"]))


# --- Niveles con API compatible con OpenAI (llama-swap, llama.cpp, vLLM…) ---------------------------


def test_el_tipo_de_api_se_elige_por_nivel_y_se_valida(monkeypatch):
    monkeypatch.setenv("NEMOTEL_CLOUD_OLLAMA_URL", "https://ia.ejemplo.org/v1/")
    monkeypatch.setenv("NEMOTEL_CLOUD_OLLAMA_API", "OpenAI")
    monkeypatch.setenv("NEMOTEL_EDGE_OLLAMA_URL", "http://127.0.0.1:11434")
    cloud, edge = leer_niveles(AjustesAsistente())
    assert (cloud.api, edge.api) == ("openai", "ollama")
    assert cloud.url_v1 == "https://ia.ejemplo.org/v1"  # con o sin /v1 en la URL
    assert Nivel("fog", "http://fog:8080", "m", api="openai").url_v1 == "http://fog:8080/v1"
    monkeypatch.setenv("NEMOTEL_CLOUD_OLLAMA_API", "grpc")
    with pytest.raises(ValueError, match="NEMOTEL_CLOUD_OLLAMA_API"):
        leer_niveles(AjustesAsistente())


def _servidor_falso(monkeypatch, respuestas):
    class Respuesta:
        def __init__(self, codigo, datos=None):
            self.status_code = codigo
            self._datos = datos

        def json(self):
            return self._datos

    async def get(self, url):
        codigo, datos = respuestas.get(url, (404, None))
        return Respuesta(codigo, datos)

    monkeypatch.setattr(httpx.AsyncClient, "get", get)


def test_la_sonda_de_un_nivel_openai_usa_v1_models(monkeypatch):
    nivel = Nivel("cloud", "https://cloud", "qwen4-35B-A3B-Q6", api="openai")
    _servidor_falso(monkeypatch, {"https://cloud/v1/models": (200, {"data": [{"id": "qwen4-35B-A3B-Q6"}, {"id": "otro"}]})})
    assert asyncio.run(Disponibilidad().sondear(nivel)) == (True, None, True)
    ausente = Nivel("cloud", "https://cloud", "no-esta", api="openai")
    disponible, motivo, responde = asyncio.run(Disponibilidad().sondear(ausente))
    assert not disponible and responde and "«no-esta»" in motivo and "qwen4-35B-A3B-Q6" in motivo  # lista los que hay


def test_un_nivel_ollama_que_en_realidad_es_openai_lo_explica(monkeypatch):
    nivel = Nivel("cloud", "https://cloud", "m")  # api por defecto: ollama
    _servidor_falso(monkeypatch, {"https://cloud/v1/models": (200, {"data": [{"id": "m"}]})})  # /api/tags da 404
    disponible, motivo, _ = asyncio.run(Disponibilidad().sondear(nivel))
    assert not disponible and "NEMOTEL_CLOUD_OLLAMA_API=openai" in motivo


def test_el_modelo_de_un_nivel_openai_es_chatopenai_sin_razonamiento_y_sin_reintentos():
    pytest.importorskip("langchain_openai")
    pytest.importorskip("langgraph")
    from app.modules.asistente.agente import modelo_ollama

    nivel = Nivel("cloud", "https://cloud", "qwen4-35B-A3B-Q6", token="secreto", timeout=60, api="openai")
    llm = modelo_ollama(AjustesAsistente(razonar=False), nivel, num_predict=8)
    assert type(llm).__name__ == "ChatOpenAI"
    assert (llm.model_name, llm.openai_api_base, llm.max_tokens, llm.max_retries) == (
        "qwen4-35B-A3B-Q6", "https://cloud/v1", 8, 0
    )
    assert llm.openai_api_key.get_secret_value() == "secreto"
    assert llm.extra_body == {"chat_template_kwargs": {"enable_thinking": False}}
    con_razonamiento = modelo_ollama(AjustesAsistente(), Nivel("cloud", "https://cloud", "m", api="openai", razonar=True))
    assert con_razonamiento.extra_body is None and con_razonamiento.max_tokens is None


# --- Precarga del modelo de Edge local ----------------------------------------------------------------

from app.modules.asistente import continuum as modulo_continuum  # noqa: E402
from app.modules.asistente.continuum import EstadoPrecarga, es_local, mantener_precargado, precargar  # noqa: E402


@pytest.mark.parametrize(
    "url,local",
    [("http://127.0.0.1:11434", True), ("http://localhost:11434", True), ("http://[::1]:11434", True),
     ("http://192.168.1.20:11434", False), ("https://ia.ejemplo.org", False)],
)
def test_que_nivel_es_local(url, local):
    assert es_local(Nivel("edge", url, "m")) is local


def test_edge_se_mantiene_en_memoria_y_los_demas_niveles_no(monkeypatch):
    monkeypatch.setenv("NEMOTEL_CLOUD_OLLAMA_URL", "https://cloud")
    monkeypatch.setenv("NEMOTEL_EDGE_OLLAMA_URL", "http://127.0.0.1:11434")
    cloud, edge = leer_niveles(AjustesAsistente())
    assert (cloud.keep_alive, edge.keep_alive) == (None, -1)  # -1: Ollama no lo descarga nunca
    monkeypatch.setenv("NEMOTEL_EDGE_OLLAMA_KEEP_ALIVE", "30m")
    assert leer_niveles(AjustesAsistente())[-1].keep_alive == "30m"


def _peticiones(monkeypatch, codigo=200):
    enviadas = []

    class Respuesta:
        status_code = codigo
        text = "error del servidor"

    async def post(self, url, json=None):
        enviadas.append((url, json))
        return Respuesta()

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    return enviadas


def test_la_precarga_de_ollama_usa_el_mismo_contexto_que_el_chat_y_keep_alive(monkeypatch):
    enviadas = _peticiones(monkeypatch)
    edge = Nivel("edge", "http://127.0.0.1:11434", "qwen3.5:9b", contexto=16384, keep_alive=-1)
    assert asyncio.run(precargar(edge)) == (True, None)
    assert enviadas == [(
        "http://127.0.0.1:11434/api/generate",
        {"model": "qwen3.5:9b", "prompt": "", "options": {"num_ctx": 16384}, "keep_alive": -1},
    )]


def test_la_precarga_de_un_servidor_openai_es_una_peticion_minima(monkeypatch):
    enviadas = _peticiones(monkeypatch)
    asyncio.run(precargar(Nivel("edge", "http://127.0.0.1:8080", "m", api="openai")))
    assert enviadas[0][0] == "http://127.0.0.1:8080/v1/chat/completions" and enviadas[0][1]["max_tokens"] == 1


def test_un_fallo_de_la_precarga_se_explica(monkeypatch):
    _peticiones(monkeypatch, codigo=404)
    ok, motivo = asyncio.run(precargar(Nivel("edge", "http://127.0.0.1:11434", "m")))
    assert not ok and "HTTP 404" in motivo


def test_mantener_precargado_reintenta_y_vuelve_a_cargar_si_se_descarga(monkeypatch):
    intentos = iter([(False, "Ollama no responde"), (True, None), (True, None)])
    en_memoria = iter([True, False])  # sigue cargado; después Ollama se reinicia y lo pierde
    cargas = []

    async def precargar_falso(nivel):
        resultado = next(intentos)
        cargas.append(resultado[0])
        return resultado

    async def en_memoria_falso(nivel):
        try:
            return next(en_memoria)
        except StopIteration:
            raise asyncio.CancelledError  # fin de la prueba

    monkeypatch.setattr(modulo_continuum, "precargar", precargar_falso)
    monkeypatch.setattr(modulo_continuum, "esta_en_memoria", en_memoria_falso)
    estado = EstadoPrecarga()
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(mantener_precargado(Nivel("edge", "http://127.0.0.1:11434", "m"), estado, reintento=0, vigilancia=0))
    assert cargas == [False, True, True]  # falla, se reintenta, y se recarga al perderse
    assert estado.estado == "lista"


def test_el_chat_de_edge_mantiene_el_keep_alive():
    pytest.importorskip("langchain_ollama")
    pytest.importorskip("langgraph")
    from app.modules.asistente.agente import modelo_ollama

    edge = Nivel("edge", "http://127.0.0.1:11434", "qwen3.5:9b", keep_alive=-1)
    assert modelo_ollama(AjustesAsistente(), edge).keep_alive == -1


def test_al_arrancar_la_app_se_precarga_edge_si_es_local(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.modules.asistente import router as modulo

    llamadas = []

    async def mantener_falso(nivel, estado):
        llamadas.append(nivel.nombre)
        estado.estado = "lista"

    monkeypatch.setattr(modulo_continuum, "mantener_precargado", mantener_falso)
    monkeypatch.setattr(modulo, "faltan_dependencias", lambda: [])
    monkeypatch.setenv("NEMOTEL_EDGE_OLLAMA_PRECARGA", "1")
    monkeypatch.setenv("NEMOTEL_EDGE_OLLAMA_URL", "http://127.0.0.1:11434")

    async def sondear(self, nivel):
        return True, None, True

    monkeypatch.setattr(modulo_continuum.Disponibilidad, "sondear", sondear)
    with TestClient(app) as cliente:
        for _ in range(50):
            if llamadas:
                break
            import time as _t

            _t.sleep(0.02)
        edge = cliente.get("/api/asistente/estado").json()["niveles"][0]
    assert llamadas == ["edge"] and edge["precarga"] == "lista"

    llamadas.clear()
    monkeypatch.setenv("NEMOTEL_EDGE_OLLAMA_URL", "http://192.168.1.20:11434")  # no es local: no se precarga
    with TestClient(app):
        pass
    assert llamadas == []


# --- Perfiles: funciones avanzadas solo en los niveles que pueden hacerlas -----------------------------


def test_perfil_y_razonamiento_por_nivel(monkeypatch):
    monkeypatch.setenv("NEMOTEL_CLOUD_OLLAMA_URL", "https://cloud")
    monkeypatch.setenv("NEMOTEL_CLOUD_OLLAMA_RAZONAR", "1")
    monkeypatch.setenv("NEMOTEL_FOG_OLLAMA_URL", "http://fog:11434")
    monkeypatch.setenv("NEMOTEL_EDGE_OLLAMA_URL", "http://127.0.0.1:11434")
    cloud, fog, edge = leer_niveles(AjustesAsistente(razonar=False))
    assert [(n.nombre, n.perfil, n.razonar) for n in (cloud, fog, edge)] == [
        ("cloud", "avanzado", True), ("fog", "avanzado", False), ("edge", "basico", False)
    ]
    monkeypatch.setenv("NEMOTEL_EDGE_OLLAMA_PERFIL", "Avanzado")  # un Edge potente
    assert leer_niveles(AjustesAsistente())[-1].perfil == "avanzado"
    monkeypatch.setenv("NEMOTEL_EDGE_OLLAMA_PERFIL", "experto")
    with pytest.raises(ValueError, match="NEMOTEL_EDGE_OLLAMA_PERFIL"):
        leer_niveles(AjustesAsistente())


def test_las_herramientas_avanzadas_solo_llegan_a_los_niveles_avanzados():
    from app.modules.asistente.herramientas import admite, avanzadas, esquemas

    basico = {e["function"]["name"] for e in esquemas("basico")}
    avanzado = {e["function"]["name"] for e in esquemas("avanzado")}
    assert "informe_turno" in avanzadas() and "informe_turno" not in basico and "informe_turno" in avanzado
    assert basico < avanzado and admite("avanzado", "basico") and not admite("basico", "avanzado")


def test_el_continuo_da_a_cada_nivel_sus_herramientas_y_al_basico_su_nota():
    cloud = Nivel("cloud", "https://cloud", "grande", perfil="avanzado")
    edge = Nivel("edge", "http://127.0.0.1:11434", "pequeño", perfil="basico")
    llm, modelos, _ = continuo(SondaFalsa("cloud", "edge"), niveles=(cloud, edge))
    llm = llm.bind_tools({"basico": ["h_basica"], "avanzado": ["h_basica", "h_avanzada"]}, notas={"basico": " [NOTA]"})
    mensajes = [SystemMessage(content="Sistema"), HumanMessage(content="hola")]

    r = asyncio.run(llm.ainvoke(mensajes))
    assert r.response_metadata["nivel_perfil"] == "avanzado"
    assert modelos["cloud"].herramientas == ["h_basica", "h_avanzada"]
    assert modelos["cloud"].recibidos[0][0].content == "Sistema"  # sin nota

    llm.disponibilidad.marcar_caido(cloud, "caído")
    r = asyncio.run(llm.ainvoke(mensajes))
    assert r.response_metadata["nivel_perfil"] == "basico"
    assert modelos["edge"].herramientas == ["h_basica"]
    assert modelos["edge"].recibidos[0][0].content == "Sistema [NOTA]"
    assert mensajes[0].content == "Sistema"  # la conversación original no cambia


def test_el_agente_avisa_al_cambiar_de_nivel_y_un_nivel_basico_no_usa_herramientas_avanzadas():
    pytest.importorskip("langgraph")
    from fastapi.testclient import TestClient

    from app.main import app
    from app.modules.asistente import router as modulo
    from app.modules.asistente.agente import Asistente
    from app.modules.asistente.auditoria import Auditoria

    class ModeloChat:
        """Pide el informe de turno y, con su resultado, responde."""

        def __init__(self, nombre):
            self.nombre = nombre
            self.recibidos = []
            self.herramientas = None

        def bind_tools(self, herramientas):
            self.herramientas = [h["function"]["name"] for h in herramientas]
            return self

        async def ainvoke(self, mensajes, *args, **kwargs):
            self.recibidos.append(list(mensajes))
            if isinstance(mensajes[-1], HumanMessage):
                return AIMessage(content="", tool_calls=[{"name": "informe_turno", "args": {}, "id": f"i-{len(self.recibidos)}"}])
            return AIMessage(content=f"Informe de {self.nombre}.")

    modelos = {"cloud": ModeloChat("cloud"), "edge": ModeloChat("edge")}
    cloud = Nivel("cloud", "https://cloud", "grande", perfil="avanzado")
    edge = Nivel("edge", "http://127.0.0.1:11434", "pequeño", perfil="basico")
    disp = SondaFalsa("cloud", "edge")
    llm = ModeloContinuo([cloud, edge], lambda nivel, **o: modelos[nivel.nombre], disp)
    asistente = Asistente(app, llm, AjustesAsistente(), Auditoria(None))
    app.dependency_overrides[modulo.obtener_asistente] = lambda: asistente
    try:
        with TestClient(app, headers={"X-Nemotel": "1"}) as cliente:

            def chat(texto, hilo=None):
                r = cliente.post("/api/asistente/chat", json={"texto": texto, "hilo_id": hilo})
                return [json.loads(linea[5:]) for linea in r.text.splitlines() if linea.startswith("data:")]

            ev = chat("Genera el informe del turno")
            hilo = ev[-1]["hilo_id"]
            assert [e["perfil"] for e in ev if e["tipo"] == "nivel"] == ["avanzado"]
            assert [e for e in ev if e["tipo"] == "estado"]  # el informe trae la tarjeta de estado
            informe = [m for m in modelos["cloud"].recibidos[-1] if isinstance(m, ToolMessage)][0].content
            assert '"periodo"' in informe and '"registros_ue"' in informe and '"acciones_asistente"' in informe
            assert "informe_turno" in modelos["cloud"].herramientas

            disp.marcar_caido(cloud, "caído")  # cae Cloud: responde Edge (básico)
            ev = chat("Genera el informe del turno", hilo)
            avisos = [e["detalle"] for e in ev if e["tipo"] == "aviso"]
            assert any("Cambio de nivel: Cloud → Edge (perfil básico)" in a and "informe de turno" in a for a in avisos)
            assert "informe_turno" not in modelos["edge"].herramientas
            rechazo = [m for m in modelos["edge"].recibidos[-1] if isinstance(m, ToolMessage)][-1].content
            assert "necesita un nivel avanzado" in rechazo  # aunque el modelo la pida, el código la rechaza
            assert "nivel básico" in modelos["edge"].recibidos[0][0].content  # la nota del perfil básico

            disp.estado  # noqa: B018
            disp._sondas.pop("cloud")  # vuelve Cloud
            ev = chat("¿Y ahora?", hilo)
            assert any("vuelven a estar disponibles" in e["detalle"] for e in ev if e["tipo"] == "aviso")
    finally:
        app.dependency_overrides.clear()


def test_estado_y_herramientas_informan_del_perfil(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.modules.asistente import router as modulo

    async def sondear(self, nivel):
        return True, None, True

    monkeypatch.setattr(modulo_continuum.Disponibilidad, "sondear", sondear)
    monkeypatch.setattr(modulo, "faltan_dependencias", lambda: [])
    monkeypatch.setenv("NEMOTEL_CLOUD_OLLAMA_URL", "https://cloud")
    monkeypatch.setenv("NEMOTEL_EDGE_OLLAMA_URL", "http://127.0.0.1:11434")
    modulo.reiniciar()
    try:
        c = TestClient(app)
        datos = c.get("/api/asistente/estado").json()
        assert datos["perfil"] == "avanzado" and [n["perfil"] for n in datos["niveles"]] == ["avanzado", "basico"]
        perfiles = {h["nombre"]: h["perfil"] for h in c.get("/api/asistente/herramientas").json()}
        assert perfiles["informe_turno"] == "avanzado" and perfiles["salud"] == "basico"
    finally:
        modulo.reiniciar()
