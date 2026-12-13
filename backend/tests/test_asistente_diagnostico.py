"""Diagnóstico con los logs del laboratorio (app/modules/asistente/diagnostico.py)."""

import asyncio
import json

import httpx
import pytest

from app.modules.asistente import diagnostico
from app.modules.asistente.diagnostico import PISTAS, pistas
from app.modules.asistente.herramientas import POR_NOMBRE, validar


def problemas(*mensajes):
    return [p["problema"] for p in pistas(list(mensajes))]


def test_cada_mensaje_da_su_pista_mas_especifica():
    # Un SQN desincronizado no es una clave incorrecta, aunque diga «Authentication failure»
    assert problemas("Authentication failure (synch failure) reported by the UE") == [
        "fallo de sincronización (SQN) en la autenticación"
    ]
    assert problemas("Authentication reject") == ["el core rechaza la autenticación o el registro del UE"]
    assert problemas("Received NGReset from AMF") == ["se ha reiniciado la interfaz N2 (NGReset)"]
    assert problemas("Invalid packet [IP version:6, Packet Length:48]") == ["el UPF descarta paquetes IPv6 del UE"]
    assert problemas("todo correcto", "Sending Registration Request") == []


def test_las_pistas_salen_una_vez_y_en_orden_de_prioridad():
    salida = problemas("CPU1 scaling governor is not set to performance", "NG Setup failure", "NG Setup failure")
    assert salida == ["el gNB no consigue o pierde el enlace N2 con el AMF", "avisos de rendimiento del equipo del gNB"]
    assert len({p.problema for p in PISTAS}) == len(PISTAS)


def test_es_una_herramienta_basica_de_lectura():
    h = POR_NOMBRE["diagnosticar_logs"]
    assert (h.tipo, h.perfil) == ("lectura", "basico")
    _, args = validar("diagnosticar_logs", {"elemento": "ue", "procedimiento": "registro"})
    assert (args.elemento, args.procedimiento) == ("ue", "registro")
    with pytest.raises(Exception):
        validar("diagnosticar_logs", {"procedimiento": "rm -rf"})


# --- Contra el módulo Logs con datos de ejemplo -------------------------------------------------------


def consultar(args: dict) -> dict:
    from app.main import app
    from app.modules.asistente.herramientas import cliente_interno, consultar as consultar_herramienta

    async def correr():
        async with cliente_interno(app) as cliente:
            herramienta, a = validar("diagnosticar_logs", args)
            texto, _ = await consultar_herramienta(cliente, herramienta, a)
            return json.loads(texto)

    return asyncio.run(correr())


@pytest.fixture()
def mock(monkeypatch):
    monkeypatch.setenv("NEMOTEL_SOURCE", "mock")


def test_reune_avisos_resumen_de_los_ues_y_posibles_causas(mock):
    d = consultar({})
    assert d["eventos"] and all(e["nivel"] in ("aviso", "grave", "crítico") for e in d["eventos"])
    assert {"fuente", "hora", "mensaje"} <= set(d["eventos"][0])
    causas = [c["problema"] for c in d["posibles_causas"]]
    assert "fallo de sincronización (SQN) en la autenticación" in causas
    assert "el core rechaza la autenticación o el registro del UE" not in causas
    assert d["ues"] and {"ue", "estado", "resumen"} <= set(d["ues"][0])


def test_se_limita_al_elemento_pedido(mock):
    d = consultar({"elemento": "core"})
    assert d["eventos"] and {e["fuente"] for e in d["eventos"]} == {"core"}
    assert "ues" not in d


def test_un_procedimiento_sale_entero_y_en_orden(mock):
    d = consultar({"elemento": "ue", "procedimiento": "registro"})
    assert d["procedimiento"] == "registro"
    horas = [e["hora"] for e in d["eventos"]]
    assert horas == sorted(horas) and any(e["nivel"] == "info" for e in d["eventos"])


# --- Sin el módulo Logs o sin registros ---------------------------------------------------------------


def recopilar(respuestas: dict, elemento="todo", procedimiento=None) -> dict:
    def responder(peticion: httpx.Request):
        codigo, cuerpo = respuestas[peticion.url.path]
        return httpx.Response(codigo, json=cuerpo)

    async def correr():
        async with httpx.AsyncClient(transport=httpx.MockTransport(responder), base_url="http://127.0.0.1") as c:
            return await diagnostico.recopilar(c, elemento, procedimiento)

    return asyncio.run(correr())


def test_si_logs_no_responde_se_dice():
    d = recopilar({"/api/logs/fuentes": (404, {"detail": "Not Found"})})
    assert "el módulo Logs no responde" in d["error"]


def test_sin_registros_del_elemento_se_explica_por_que():
    fuentes = {
        "registros": [{"id": "gnb", "nombre": "gNB", "bloque": "gnb", "tipo": "log", "disponible": False,
                       "estado": "nodata", "detalle": "no existe /tmp/gnb.log"}],
        "ues": [],
    }
    d = recopilar({"/api/logs/fuentes": (200, fuentes)}, elemento="gnb")
    assert d["aviso"] == "no hay ningún registro disponible de «gnb»"
    assert d["registros_no_disponibles"] == ["gNB: no existe /tmp/gnb.log"]
    assert d["sin_eventos"]
