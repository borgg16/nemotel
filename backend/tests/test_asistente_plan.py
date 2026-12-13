"""Planes de varias acciones (herramienta plan_de_acciones, app/modules/asistente/plan.py)."""

import asyncio
import json

import pytest

from app.modules.asistente.herramientas import POR_NOMBRE, ErrorHerramienta, proponer, validar
from app.modules.asistente.plan import ejecutar_plan, resumir
from app.modules.asistente.verificacion import Verificacion

LEVANTAR = {
    "objetivo": "Levantar el laboratorio",
    "pasos": [
        {"accion": "controlar_laboratorio", "parametros": {"accion": "iniciar_core"}},
        {"accion": "controlar_laboratorio", "parametros": {"accion": "iniciar_gnb"}},
        {"accion": "controlar_laboratorio", "parametros": {"accion": "iniciar_ue"}},
    ],
}


def test_cada_paso_se_valida_como_su_herramienta():
    with pytest.raises(ErrorHerramienta, match="paso 2"):
        validar("plan_de_acciones", {"objetivo": "x" * 5, "pasos": [
            {"accion": "parar_simulacion"}, {"accion": "simular_trafico", "parametros": {"mbps": 500}}]})
    with pytest.raises(ErrorHerramienta):  # un plan de un solo paso no es un plan
        validar("plan_de_acciones", {"objetivo": "Parar", "pasos": [{"accion": "parar_simulacion"}]})
    with pytest.raises(ErrorHerramienta):  # solo acciones, nunca otra cosa
        validar("plan_de_acciones", {"objetivo": "Leer", "pasos": [{"accion": "salud"}, {"accion": "salud"}]})
    _, args = validar("plan_de_acciones", {"objetivo": "Simular y parar", "pasos": [
        {"acción": "simular_trafico", "parametros": {"mbps": 30}}, {"accion": "parar_simulacion"}]})
    # Se guarda normalizado: lo que se aprueba es lo que se ejecuta
    assert args.pasos[0].parametros == {"direccion": "subida", "protocolo": "udp", "mbps": 30, "segundos": 60}


def test_la_propuesta_lleva_los_pasos_y_el_riesgo_mayor():
    h, args = validar("plan_de_acciones", LEVANTAR)
    p = proponer(h, args, "p1", "h1")
    assert p.titulo == "Plan: Levantar el laboratorio (3 pasos)"
    assert [x.titulo for x in p.pasos] == ["Iniciar el core 5G", "Iniciar el gNB", "Iniciar el UE"]
    assert all(x.estado == "pendiente" for x in p.pasos)
    riesgos = [POR_NOMBRE[x.herramienta].riesgo(validar(x.herramienta, x.parametros)[1]) for x in p.pasos]
    assert p.riesgo == max(riesgos, key=["bajo", "medio", "alto"].index)
    assert POR_NOMBRE["plan_de_acciones"].perfil == "avanzado"


def test_el_esquema_no_usa_referencias():
    from app.modules.asistente.herramientas import esquema

    texto = json.dumps(esquema(POR_NOMBRE["plan_de_acciones"]))
    assert "$ref" not in texto and "$defs" not in texto and "controlar_laboratorio" in texto


# --- Ejecución paso a paso ---------------------------------------------------------------------------


def correr(plan: dict, resultados: dict[str, tuple[bool, str]], verificaciones: dict[str, str]):
    h, args = validar("plan_de_acciones", plan)
    pasos = proponer(h, args, "p", "h").pasos
    ejecutadas = []

    async def ejecutar(cliente, herramienta, a):
        clave = a.model_dump().get("accion", herramienta.nombre)
        ejecutadas.append(clave)
        return resultados.get(clave, (True, "en curso"))

    async def verificar(cliente, herramienta, a):
        clave = a.get("accion", herramienta)
        return Verificacion(verificaciones.get(clave, "verificada"), f"comprobado {clave}")

    async def todo():
        return [[p.estado for p in estado] async for estado in ejecutar_plan(None, args, pasos, ejecutar, verificar)]

    return asyncio.run(todo()), pasos, ejecutadas


def test_todos_los_pasos_bien():
    historia, pasos, ejecutadas = correr(LEVANTAR, {}, {})
    assert ejecutadas == ["iniciar_core", "iniciar_gnb", "iniciar_ue"]
    assert historia[0] == ["en_curso", "pendiente", "pendiente"] and historia[-1] == ["verificada"] * 3
    r = resumir(pasos)
    assert (r.ok, r.verificacion) == (True, "verificada")
    assert r.resultado.startswith("Los 3 pasos se han completado y se ha comprobado su efecto.")


def test_si_un_paso_no_se_verifica_el_plan_se_detiene():
    historia, pasos, ejecutadas = correr(LEVANTAR, {}, {"iniciar_gnb": "no_verificada"})
    assert ejecutadas == ["iniciar_core", "iniciar_gnb"]  # el UE no se llega a iniciar
    assert historia[-1] == ["verificada", "no_verificada", "omitido"]
    r = resumir(pasos)
    assert (r.ok, r.verificacion) == (False, "no_verificada")
    assert "detenido en el paso 2" in r.detalle and "1 de 3 pasos completados" in r.detalle


def test_si_un_paso_falla_el_plan_se_detiene():
    historia, pasos, _ = correr(LEVANTAR, {"iniciar_core": (False, "Error 403: control desactivado")}, {})
    assert historia[-1] == ["fallida", "omitido", "omitido"]
    r = resumir(pasos)
    assert (r.ok, r.verificacion) == (False, "error") and "control desactivado" in r.resultado


def test_sin_poder_comprobar_un_paso_se_sigue():
    plan = {"objetivo": "Simular y arrancar", "pasos": [
        {"accion": "simular_trafico", "parametros": {"mbps": 10}},
        {"accion": "controlar_laboratorio", "parametros": {"accion": "iniciar_core"}}]}
    historia, pasos, _ = correr(plan, {}, {"simular_trafico": "sin_verificar"})
    assert historia[-1] == ["sin_verificar", "verificada"]
    assert (resumir(pasos).ok, resumir(pasos).verificacion) == (True, "sin_verificar")


# --- Con la ruta de aprobar ----------------------------------------------------------------------------


@pytest.fixture()
def entorno(monkeypatch):
    pytest.importorskip("langgraph")
    from fastapi.testclient import TestClient
    from langchain_core.messages import AIMessage

    from app.main import app
    from app.modules.asistente import router as router_asistente
    from app.modules.asistente.agente import Asistente
    from app.modules.asistente.ajustes import AjustesAsistente
    from app.modules.asistente.auditoria import Auditoria
    from tests.conftest import PANTALLA

    ejecutadas = []

    async def ejecutar(cliente, herramienta, args):
        ejecutadas.append(args.model_dump().get("accion"))
        return True, "en curso"

    async def verificar(cliente, herramienta, args):
        return Verificacion("verificada", f"hecho {args.get('accion')}")

    monkeypatch.setattr(router_asistente, "ejecutar", ejecutar)
    monkeypatch.setattr(router_asistente, "verificar", verificar)

    class Modelo:
        def __init__(self, perfil="avanzado"):
            self.llamadas = []
            self.perfil = perfil

        def bind_tools(self, herramientas):
            return self

        async def ainvoke(self, mensajes, *a, **k):
            self.llamadas.append(list(mensajes))
            meta = {"nivel_perfil": self.perfil}
            if len(self.llamadas) == 1:
                return AIMessage(content="", response_metadata=meta,
                                 tool_calls=[{"name": "plan_de_acciones", "args": LEVANTAR, "id": "plan1"}])
            return AIMessage(content="Laboratorio levantado.", response_metadata=meta)

    def crear(perfil="avanzado"):
        modelo = Modelo(perfil)
        asistente = Asistente(app, modelo, AjustesAsistente(), Auditoria(None))
        app.dependency_overrides[router_asistente.obtener_asistente] = lambda: asistente
        cliente = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 5), headers=PANTALLA)
        return cliente, asistente, modelo

    yield crear, ejecutadas
    app.dependency_overrides.clear()


def sse(respuesta):
    return [json.loads(l[5:]) for l in respuesta.text.splitlines() if l.startswith("data:")]


def test_al_aprobar_un_plan_se_ejecuta_paso_a_paso(entorno):
    from langchain_core.messages import ToolMessage

    crear, ejecutadas = entorno
    c, asistente, modelo = crear()
    ev = sse(c.post("/api/asistente/chat", json={"texto": "Levanta todo el laboratorio"}))
    propuesta = next(e["propuesta"] for e in ev if e["tipo"] == "propuesta")
    assert len(propuesta["pasos"]) == 3 and ejecutadas == []  # nada se ejecuta sin aprobar

    ev = sse(c.post(f"/api/asistente/hilos/{ev[-1]['hilo_id']}/aprobar", json={"propuesta_id": "plan1"}))
    planes = [e["propuesta"] for e in ev if e["tipo"] == "plan"]
    assert planes[0]["estado"] == "en_curso"
    assert [p["estado"] for p in planes[-1]["pasos"]] == ["verificada"] * 3
    final = next(e["propuesta"] for e in ev if e["tipo"] == "resultado")
    assert (final["estado"], final["verificacion"]) == ("aplicada", "verificada")
    assert ejecutadas == ["iniciar_core", "iniciar_gnb", "iniciar_ue"]

    guardada = asistente.auditoria.obtener("plan1")
    assert guardada.estado.value == "aplicada" and [p.estado for p in guardada.pasos] == ["verificada"] * 3
    decision = [m for m in modelo.llamadas[-1] if isinstance(m, ToolMessage)][-1].content
    assert "Los 3 pasos se han completado" in decision
    assert "Laboratorio levantado." in "".join(e.get("texto", "") for e in ev if e["tipo"] == "texto")


def test_un_nivel_basico_no_puede_proponer_un_plan(entorno):
    from langchain_core.messages import ToolMessage

    crear, ejecutadas = entorno
    c, asistente, modelo = crear("basico")
    ev = sse(c.post("/api/asistente/chat", json={"texto": "Levanta todo el laboratorio"}))
    assert not [e for e in ev if e["tipo"] == "propuesta"]
    respuesta = [m for m in modelo.llamadas[-1] if isinstance(m, ToolMessage)][-1].content
    assert "necesita un nivel avanzado" in respuesta
