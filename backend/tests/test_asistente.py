"""Pruebas del módulo Asistente que no necesitan LangGraph ni Ollama: herramientas, validación,
auditoría y rutas de estado. El agente completo se prueba en test_asistente_agente.py."""

import asyncio
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.modules.asistente import router as modulo
from app.modules.asistente.auditoria import Auditoria
from app.modules.asistente.herramientas import (
    HERRAMIENTAS,
    POR_NOMBRE,
    ErrorHerramienta,
    cliente_interno,
    compactar,
    ejecutar,
    esquemas,
    leer,
    proponer,
    validar,
)
from app.modules.asistente.schemas import EstadoPropuesta, Propuesta, Riesgo

client = TestClient(app)


@pytest.fixture(autouse=True)
def limpio():
    modulo.reiniciar()
    yield
    modulo.reiniciar()


# --- Catálogo y validación --------------------------------------------------------------------


def test_hay_herramientas_de_lectura_y_de_accion_con_nombres_unicos():
    nombres = [h.nombre for h in HERRAMIENTAS]
    assert len(nombres) == len(set(nombres))
    tipos = {h.tipo for h in HERRAMIENTAS}
    assert tipos == {"lectura", "accion"}
    for h in HERRAMIENTAS:
        if h.tipo == "accion":
            assert h.titulo and h.riesgo, h.nombre
            assert "PROPONE" in h.descripcion, h.nombre


def test_los_esquemas_tienen_el_formato_de_function_calling_y_enums_en_linea():
    for e in esquemas():
        assert e["type"] == "function"
        f = e["function"]
        assert f["name"] and f["description"]
        assert f["parameters"]["type"] == "object"
        assert "$defs" not in f["parameters"]  # los modelos pequeños se lían con $ref
    control = next(e for e in esquemas() if e["function"]["name"] == "controlar_laboratorio")
    assert "parar_gnb" in control["function"]["parameters"]["properties"]["accion"]["enum"]


@pytest.mark.parametrize(
    "nombre,args,mensaje",
    [
        ("no_existe", {}, "no existe"),
        ("simular_trafico", {"mbps": 500}, "mbps"),
        ("simular_trafico", {"segundos": 1}, "segundos"),
        ("controlar_laboratorio", {"accion": "rm -rf /"}, "accion"),
        ("controlar_laboratorio", {}, "accion"),
        ("actuar_sobre_ue", {"accion": "vigilar", "ue": "ue-1"}, "accion"),
        ("detalle_ue", {"ue": "../../etc"}, "ue"),
        ("detalle_ue", {"ue": "ue-1; reboot"}, "ue"),
        ("salud", {"extra": 1}, "extra"),
        ("salud", {"ventana": "2h"}, "ventana"),
    ],
)
def test_validar_rechaza_herramientas_y_argumentos_no_validos(nombre, args, mensaje):
    with pytest.raises(ErrorHerramienta, match=mensaje):
        validar(nombre, args)


def test_validar_acepta_args_vacios_o_nulos_y_aplica_los_valores_por_defecto():
    _h, args = validar("simular_trafico", None)
    assert (args.direccion, args.protocolo, args.mbps, args.segundos) == ("subida", "udp", 20, 60)
    _h, args = validar("salud", {})
    assert args.model_dump() == {"ventana": "15m"}
    _h, args = validar("estado_laboratorio", {})
    assert args.model_dump() == {}


def test_las_rutas_codifican_los_argumentos():
    h, args = validar("actuar_sobre_ue", {"accion": "bloquear", "ue": "ue-4601"})
    assert h.ruta(args) == "/api/seguridad_ue/acciones/bloquear?ue=ue-4601"
    h, args = validar("actuar_sobre_ue", {"accion": "bloquear", "ue": "ue-4601", "forzar": True})
    assert h.ruta(args) == "/api/seguridad_ue/acciones/bloquear?ue=ue-4601&forzar=true"
    assert proponer(h, args, "x", "y").riesgo is Riesgo.alto and "(forzado)" in proponer(h, args, "x", "y").titulo
    h, args = validar("simular_trafico", {"direccion": "bajada", "protocolo": "tcp", "mbps": 5, "segundos": 10})
    assert h.ruta(args) == "/api/seguridad_ue/simulador?direccion=bajada&protocolo=tcp&mbps=5&segundos=10"


def test_proponer_construye_la_propuesta_con_titulo_y_riesgo():
    h, args = validar("controlar_laboratorio", {"accion": "parar_gnb"})
    p = proponer(h, args, "llamada-1", "hilo-1")
    assert p.id == "llamada-1" and p.hilo_id == "hilo-1"
    assert p.titulo.startswith("Parar el gNB")
    assert p.riesgo is Riesgo.alto and p.estado is EstadoPropuesta.propuesta
    assert p.parametros == {"accion": "parar_gnb"}

    h, args = validar("controlar_laboratorio", {"accion": "iniciar_core"})
    assert proponer(h, args, "x", "y").riesgo is Riesgo.medio
    h, args = validar("actuar_sobre_ue", {"accion": "liberar", "ue": "ue-1"})
    assert proponer(h, args, "x", "y").riesgo is Riesgo.bajo


def test_compactar_resume_series_redondea_recorta_y_conserva_los_nulos():
    puntos = [{"ts": f"2026-12-07T10:0{i}:00Z", "value": v} for i, v in enumerate([73.0, 90.456, 70.0, 87.0])]
    datos = {
        "ts": "raiz",
        "source": "mock",
        "a": 1.23456,
        "nulo": None,
        "lista": list(range(30)),
        "trend": {"title": "RAM", "points": puntos},
        "indicators": [{"value": 1.0, "state": "ok", "ts": "repetido", "source": "mock", "label": "CPU"}],
        "eventos": [{"ts": "2026-12-07T10:00:00Z", "detalle": "x"}],
    }
    c = compactar(datos)
    # La serie se queda en el valor actual, extremos, inicial y media
    assert c["trend"]["points"] == {
        "puntos": 4, "desde": "2026-12-07T10:00:00Z", "hasta": "2026-12-07T10:03:00Z",
        "inicial": 73.0, "final": 87.0, "min": 70.0, "max": 90.46, "media": 80.11,
    }
    # En las métricas se quitan ts y source (repiten los de la raíz); en el resto, no
    assert c["indicators"] == [{"value": 1.0, "state": "correcto", "label": "CPU"}]
    assert c["ts"] == "raiz" and c["source"] == "mock" and c["eventos"][0]["ts"] == "2026-12-07T10:00:00Z"
    assert c["a"] == 1.23 and c["nulo"] is None  # null: «no se pudo comprobar»
    assert compactar({"n": 8.0, "m": 8.25}) == {"n": 8, "m": 8.25}  # «8 UEs», no «8.0»
    assert len(c["lista"]) == 26 and c["lista"][-1] == "… y 5 más"


# --- Lectura y ejecución contra la propia app (datos de ejemplo) ---------------------------------


def _correr(corrutina):
    return asyncio.run(corrutina)


def test_todas_las_herramientas_de_lectura_responden_con_datos_de_ejemplo():
    async def todas():
        async with cliente_interno(app) as cliente:
            salida = {}
            for h in HERRAMIENTAS:
                if h.tipo != "lectura":
                    continue
                _h, args = validar(h.nombre, {"ue": "ue-4601"} if h.nombre == "detalle_ue" else {})
                salida[h.nombre] = await leer(cliente, h, args)
            return salida

    salida = _correr(todas())
    for nombre, texto in salida.items():
        assert not texto.startswith("Error"), (nombre, texto[:200])
    assert '"global_status"' in salida["salud"] and '"inicial"' in salida["salud"]  # tendencias resumidas
    assert "ue-4601" in salida["detalle_ue"]
    # En el estado del laboratorio, lo que no se pudo comprobar va escrito (un null se leía como «no»)
    assert '"n2":"no se pudo comprobar"' in salida["estado_laboratorio"]


def test_leer_devuelve_el_error_de_la_api_como_texto():
    async def uno():
        async with cliente_interno(app) as cliente:
            h, args = validar("detalle_ue", {"ue": "ue-no-existe"})
            return await leer(cliente, h, args)

    assert _correr(uno()).startswith("Error 404")


def test_ejecutar_pasa_por_la_ruta_protegida_y_con_datos_de_ejemplo_no_actua():
    async def uno():
        async with cliente_interno(app) as cliente:
            h, args = validar("controlar_laboratorio", {"accion": "parar_gnb"})
            return await ejecutar(cliente, h, args)

    ok, mensaje = _correr(uno())
    assert ok is False and mensaje.startswith("Error 403")


def test_el_cliente_interno_supera_proteger_solo_con_la_cabecera():
    # Sin X-Nemotel, la misma ruta protegida responde 403 por la cabecera, no por el origen
    async def uno():
        async with cliente_interno(app) as cliente:
            return await cliente.post("/api/seguridad_ue/simulador/parar")

    r = _correr(uno())
    assert r.status_code == 403 and "X-Nemotel" in r.json()["detail"]


# --- Auditoría ----------------------------------------------------------------------------------


def _propuesta(id_="p1", ts=None) -> Propuesta:
    return Propuesta(
        id=id_,
        hilo_id="h1",
        herramienta="parar_simulacion",
        titulo="Parar la simulación de tráfico",
        parametros={},
        riesgo=Riesgo.bajo,
        revertible=False,
        ts=ts or datetime.now(timezone.utc),
    )


def test_la_auditoria_guarda_decide_y_lista_de_mas_reciente_a_mas_antigua(tmp_path):
    db = Auditoria(tmp_path / "a.db")
    db.guardar(_propuesta("vieja", datetime(2026, 1, 1, tzinfo=timezone.utc)))
    db.guardar(_propuesta("nueva", datetime(2026, 2, 1, tzinfo=timezone.utc)))
    db.guardar(_propuesta("nueva"))  # repetida: se ignora
    db.decidir("nueva", EstadoPropuesta.aplicada, "hecho")
    lista = db.listar()
    assert [p.id for p in lista] == ["nueva", "vieja"]
    assert lista[0].estado is EstadoPropuesta.aplicada and lista[0].resultado == "hecho"
    assert Auditoria(tmp_path / "a.db").obtener("vieja").titulo == "Parar la simulación de tráfico"


def test_la_auditoria_se_desactiva_con_motivo_si_no_puede_abrir_la_base(tmp_path):
    bloqueo = tmp_path / "fichero"
    bloqueo.write_text("no soy una carpeta")
    db = Auditoria(bloqueo / "a.db")
    assert db.disponible is False and db.motivo
    db.guardar(_propuesta())  # no lanza
    assert db.listar() == []


# --- Rutas ----------------------------------------------------------------------------------------


def test_estado_explica_que_ollama_no_responde(monkeypatch):
    monkeypatch.setenv("NEMOTEL_OLLAMA_URL", "http://127.0.0.1:9")  # puerto cerrado
    monkeypatch.setattr(modulo, "faltan_dependencias", lambda: [])
    r = client.get("/api/asistente/estado").json()
    assert r["disponible"] is False and r["ollama_ok"] is False
    assert "ollama serve" in r["motivo"]


def test_estado_explica_que_falta_el_modelo(monkeypatch):
    import httpx

    class Respuesta:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {"models": [{"name": "llama3.1:8b"}]}

    async def get(self, url):
        assert url.endswith("/api/tags")
        return Respuesta()

    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    monkeypatch.setattr(modulo, "faltan_dependencias", lambda: [])
    monkeypatch.setenv("NEMOTEL_EDGE_OLLAMA_URL", "http://127.0.0.1:11434")
    monkeypatch.setenv("NEMOTEL_OLLAMA_MODELO", "qwen3:8b")
    r = client.get("/api/asistente/estado").json()
    assert r["ollama_ok"] is True and r["modelo_ok"] is False and r["disponible"] is False
    assert "ollama pull qwen3:8b" in r["motivo"]

    monkeypatch.setenv("NEMOTEL_OLLAMA_MODELO", "llama3.1:8b")
    r = client.get("/api/asistente/estado").json()
    assert r["disponible"] is True and r["motivo"] is None


def test_sin_dependencias_el_chat_responde_503_y_lo_explica(monkeypatch):
    monkeypatch.setattr(modulo, "faltan_dependencias", lambda: ["langgraph"])
    r = client.post("/api/asistente/chat", json={"texto": "hola"}, headers={"X-Nemotel": "1"})
    assert r.status_code == 503 and "langgraph" in r.json()["detail"]
    estado = client.get("/api/asistente/estado").json()
    assert estado["dependencias_ok"] is False and "pip install" in estado["motivo"]


def test_herramientas_y_propuestas_responden_sin_el_agente():
    nombres = {h["nombre"] for h in client.get("/api/asistente/herramientas").json()}
    assert nombres == set(POR_NOMBRE)
    r = client.get("/api/asistente/propuestas").json()
    assert r == {"disponible": True, "motivo": None, "propuestas": []}


def test_el_mensaje_del_chat_se_valida():
    app.dependency_overrides[modulo.obtener_asistente] = lambda: object()  # no llega a usarse
    try:
        for cuerpo in ({"texto": ""}, {"texto": "x" * 4001}, {"texto": "hola", "hilo_id": "../x"}):
            assert client.post("/api/asistente/chat", json=cuerpo, headers={"X-Nemotel": "1"}).status_code == 422
        assert client.post("/api/asistente/chat", json={"texto": "hola"}).status_code == 403  # sin X-Nemotel
    finally:
        app.dependency_overrides.clear()


# --- Razonamiento y «propuestas fantasma» -------------------------------------------------------

from app.modules.asistente.pensamiento import FiltroPensamiento, sin_pensamiento  # noqa: E402
from app.modules.asistente.prompt import promete_accion, prompt_sistema  # noqa: E402


@pytest.mark.parametrize("tam", [1, 2, 3, 5, 8, 1000])
def test_el_filtro_quita_el_razonamiento_aunque_llegue_partido(tam):
    texto = "<think>\nrazono en inglés\n</think>\n\nRespuesta con <b> y < sueltos\n\nfin"
    f = FiltroPensamiento()
    salida = "".join(f(texto[i : i + tam]) for i in range(0, len(texto), tam)) + f.final()
    assert salida == "Respuesta con <b> y < sueltos\n\nfin"


def test_sin_pensamiento_casos_limite():
    assert sin_pensamiento("Hola") == "Hola"
    assert sin_pensamiento("<think>sin cerrar") == ""
    assert sin_pensamiento("Antes <think>x</think>después") == "Antes después"
    assert sin_pensamiento("termina en <thi") == "termina en <thi"


def test_promete_accion_detecta_propuestas_sin_herramienta():
    assert promete_accion("Se ha propuesto bloquear el UE ue-4603.")
    assert promete_accion("La acción está pendiente de su aprobación")
    assert promete_accion("Propongo parar el gNB")
    assert not promete_accion("El SNR del UE es 26,4 dB.")
    # Un ofrecimiento no es una afirmación: no debe empujar al modelo a proponer
    assert not promete_accion("No puedo borrar los logs, pero sí proponer el reinicio del gNB.")
    assert not promete_accion("¿Quieres que proponga parar el gNB?")


def test_el_prompt_nombra_las_herramientas_de_accion_y_el_contexto():
    texto = prompt_sistema()
    for nombre in ("controlar_laboratorio", "simular_trafico", "parar_simulacion", "actuar_sobre_ue"):
        assert nombre in texto
    assert "PLMN" in texto and "datos de ejemplo" in texto


def test_la_clave_accion_se_acepta_con_tilde():
    _h, args = validar("actuar_sobre_ue", {"acción": "bloquear", "ue": "ue-1"})
    assert args.model_dump() == {"accion": "bloquear", "ue": "ue-1", "forzar": False}
    _h, args = validar("controlar_laboratorio", {"acción": "parar_gnb"})
    assert args.accion == "parar_gnb"


def test_los_valores_por_defecto_son_los_evaluados(monkeypatch):
    from app.modules.asistente.ajustes import AjustesAsistente

    for variable in ("NEMOTEL_OLLAMA_MODELO", "NEMOTEL_ASISTENTE_RAZONAR", "NEMOTEL_OLLAMA_URL", "NEMOTEL_ASISTENTE_CTX"):
        monkeypatch.delenv(variable, raising=False)
    a = AjustesAsistente()
    assert (a.modelo, a.razonar, a.ollama_url, a.contexto) == ("qwen3.5:9b", False, "http://127.0.0.1:11434", 16384)
    monkeypatch.setenv("NEMOTEL_ASISTENTE_RAZONAR", "1")
    assert AjustesAsistente().razonar is True



# --- Ollama en otra máquina: URL, modelo y token -------------------------------------------------


def test_url_modelo_y_token_salen_del_entorno_y_el_token_no_se_muestra(monkeypatch):
    from app.modules.asistente.ajustes import AjustesAsistente

    monkeypatch.setenv("NEMOTEL_OLLAMA_URL", "https://usuario:clave@ia.ejemplo.org:8443/ollama/")
    monkeypatch.setenv("NEMOTEL_OLLAMA_MODELO", "llama3.1:8b")
    monkeypatch.setenv("NEMOTEL_OLLAMA_TOKEN", "secreto-123")
    monkeypatch.setenv("NEMOTEL_OLLAMA_TIMEOUT", "30")
    a = AjustesAsistente()
    assert a.ollama_url == "https://usuario:clave@ia.ejemplo.org:8443/ollama"
    assert a.ollama_url_visible == "https://ia.ejemplo.org:8443/ollama"
    assert (a.modelo, a.ollama_timeout) == ("llama3.1:8b", 30.0)
    assert a.cabeceras_ollama == {"Authorization": "Bearer secreto-123"}
    assert "secreto-123" not in repr(a)

    monkeypatch.setenv("NEMOTEL_OLLAMA_TOKEN", "")
    assert AjustesAsistente().cabeceras_ollama == {}


def test_estado_envia_el_token_y_explica_si_ollama_lo_rechaza(monkeypatch):
    import httpx

    vistas = []

    class Respuesta:
        def __init__(self, codigo):
            self.status_code = codigo

        def raise_for_status(self):
            pass

        def json(self):
            return {"models": [{"name": "qwen3.5:9b"}]}

    async def get(self, url):
        vistas.append((url, self.headers.get("authorization")))
        return Respuesta(codigo)

    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    monkeypatch.setattr(modulo, "faltan_dependencias", lambda: [])
    monkeypatch.setenv("NEMOTEL_OLLAMA_URL", "https://ia.ejemplo.org")
    monkeypatch.setenv("NEMOTEL_OLLAMA_MODELO", "qwen3.5:9b")
    monkeypatch.setenv("NEMOTEL_OLLAMA_TOKEN", "secreto-123")

    codigo = 200
    r = client.get("/api/asistente/estado")
    assert r.json()["disponible"] is True and r.json()["token"] is True
    assert vistas[-1] == ("https://ia.ejemplo.org/api/tags", "Bearer secreto-123")
    assert "secreto-123" not in r.text

    codigo = 401
    r = client.get("/api/asistente/estado").json()
    assert r["disponible"] is False and "NEMOTEL_OLLAMA_TOKEN" in r["motivo"] and "401" in r["motivo"]


def test_el_estado_no_muestra_las_credenciales_de_la_url(monkeypatch):
    monkeypatch.setenv("NEMOTEL_OLLAMA_URL", "http://usuario:clave@127.0.0.1:9")
    monkeypatch.setattr(modulo, "faltan_dependencias", lambda: [])
    r = client.get("/api/asistente/estado")
    assert "clave" not in r.text and r.json()["ollama_url"] == "http://127.0.0.1:9"



def test_los_estados_llegan_al_modelo_en_espanol():
    datos = {
        "global_status": {"state": "warning", "counts": {"ok": 11, "warning": 2, "nodata": 1}},
        "cards": [{"state": "ok", "indicators": [{"value": 1, "state": "critical", "label": "x"}]}],
        "ues": [{"estado": "serious", "seguridad": "sospechoso"}],
        "otro": "ok",  # solo se traducen los campos de estado
    }
    c = compactar(datos)
    assert c["global_status"] == {"state": "aviso", "counts": {"correcto": 11, "aviso": 2, "sin datos": 1}}
    assert c["cards"][0]["state"] == "correcto" and c["cards"][0]["indicators"][0]["state"] == "crítico"
    assert c["ues"][0] == {"estado": "grave", "seguridad": "sospechoso"} and c["otro"] == "ok"



def test_da_datos_ignora_las_cifras_del_contexto_y_las_enumeraciones():
    from app.modules.asistente.prompt import da_datos

    assert not da_datos("Hola, soy el asistente de la red 5G (PLMN 00101, banda n3, gnb0).")
    assert not da_datos("Puedo:\n1. Consultar la salud\n2. Proponer acciones")
    assert da_datos("Hay 3 UEs con SNR de 26,4 dB.")
    assert da_datos("La RAM está al 87 %.")


# --- Filtro de alcance ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "respuesta,atender",
    [("SI", True), ("Sí.", True), ("NO", False), ("No.", False), ("**NO**", False),
     ("<think>dudo</think>NO", False), ("ni idea", True), ("", True)],
)
def test_interpretar_la_clasificacion_ante_la_duda_atiende(respuesta, atender):
    from app.modules.asistente.prompt import interpretar_clasificacion

    assert interpretar_clasificacion(respuesta) is atender


def test_el_mensaje_para_clasificar_lleva_la_respuesta_anterior():
    from app.modules.asistente.prompt import mensaje_para_clasificar

    assert "Última respuesta del asistente: «¿Quieres bloquearlo?»" in mensaje_para_clasificar("sí", "¿Quieres bloquearlo?")
    assert "Última respuesta" not in mensaje_para_clasificar("hola", None)


def test_el_filtro_se_puede_desactivar(monkeypatch):
    from app.modules.asistente.ajustes import AjustesAsistente

    monkeypatch.delenv("NEMOTEL_ASISTENTE_FILTRO", raising=False)
    assert AjustesAsistente().filtro is True
    monkeypatch.setenv("NEMOTEL_ASISTENTE_FILTRO", "0")
    assert AjustesAsistente().filtro is False
    assert modulo.fabrica_clasificador(AjustesAsistente()) is None


# --- Tarjeta de estado ----------------------------------------------------------------------------


def test_consultar_salud_devuelve_el_resumen_para_la_tarjeta_y_las_demas_no():
    from app.modules.asistente.herramientas import consultar

    async def dos():
        async with cliente_interno(app) as cliente:
            h, a = validar("salud", {})
            salud = await consultar(cliente, h, a)
            h, a = validar("reglas_seguridad", {})
            return salud, await consultar(cliente, h, a)

    (texto, resumen), (_texto, nada) = _correr(dos())
    assert '"global_status"' in texto and nada is None
    assert resumen["estado"] == "warning" and resumen["titular"] == "RAM del gNB al 87 %"
    assert [e["id"] for e in resumen["elementos"]] == ["gnb", "core", "ues", "host"]
    assert resumen["fuente"] == "mock" and resumen["ts"]


def test_resumen_salud_tolera_datos_incompletos():
    from app.modules.asistente.herramientas import resumen_salud

    assert resumen_salud({}) is None and resumen_salud(None) is None


def test_las_cifras_que_ya_salieron_en_la_conversacion_no_cuentan_como_inventadas():
    from app.modules.asistente.prompt import da_datos

    conversacion = 'Pregunta. {"value":87,"unit":"%"} La memoria residente es 6.96 GB.'
    assert not da_datos("Antes te dije que la RAM estaba al 87 % (6,96 GB).", conversacion)
    assert da_datos("La RAM está al 91 %.", conversacion)
