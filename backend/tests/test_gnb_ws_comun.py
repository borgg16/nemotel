"""Un solo cliente del WebSocket de métricas del gNB para todo el portal (app/core/gnb_ws.py)."""

import json
import time
from pathlib import Path

from app.core import gnb_ws
from app.core.gnb_ws import ClienteGnbWs, compartido
from app.modules.salud.collectors.gnb_ws import ColectorGnb
from app.modules.seguridad_ue.collectors.gnb_ues import ColectorUEs

MUESTRA = Path(__file__).parent / "fixtures" / "gnb_ws_muestra.json"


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
            time.sleep(0.05)
            raise TimeoutError
        return self.mensajes.pop(0)


def esperar(condicion, segundos=3.0):
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        if condicion():
            return True
        time.sleep(0.01)
    return False


def mensaje_con_celda():
    datos = json.loads(MUESTRA.read_text(encoding="utf-8"))
    mensajes = datos if isinstance(datos, list) else [datos]
    return next(m for m in mensajes if m.get("cells"))


def test_salud_y_seguridad_ue_comparten_una_sola_conexion():
    conexiones = []

    def conectar(url, **opciones):
        ws = WebSocketFalso([json.dumps(mensaje_con_celda())])
        conexiones.append(ws)
        return ws

    cliente = ClienteGnbWs("ws://gnb", conectar=conectar, espera_inicial=0.01)
    salud, seguridad = [], []
    cliente.suscribir(salud.append)
    cliente.suscribir(seguridad.append)
    cliente.iniciar()
    cliente.iniciar()  # una segunda llamada no abre otra conexión
    try:
        assert esperar(lambda: salud and seguridad)
        assert len(conexiones) == 1 and conexiones[0].enviado == ['{"cmd": "metrics_subscribe"}']
        assert salud[0] is seguridad[0]
    finally:
        cliente.detener()


def test_un_suscriptor_que_falla_no_deja_sin_datos_a_los_demas():
    cliente = ClienteGnbWs("ws://gnb")
    recibidos = []

    def roto(_mensaje):
        raise ValueError("fallo del módulo")

    cliente.suscribir(roto)
    cliente.suscribir(recibidos.append)
    cliente.repartir({"cells": []})
    assert recibidos == [{"cells": []}] and cliente.edad() is not None


def test_sin_conectar_los_colectores_usan_el_cliente_comun(monkeypatch):
    monkeypatch.setattr(gnb_ws, "_clientes", {})
    salud = ColectorGnb("ws://172.19.1.1:8001")
    seguridad = ColectorUEs("ws://172.19.1.1:8001")
    assert salud._cliente is seguridad._cliente is compartido("ws://172.19.1.1:8001")
    # el mensaje del gNB llega a los dos
    salud._cliente.suscribir(salud.procesar)
    seguridad._cliente.suscribir(seguridad.procesar)
    salud._cliente.repartir(mensaje_con_celda())
    assert salud.ultima() is not None and seguridad.ues()
    assert compartido("ws://otro:8001") is not salud._cliente
