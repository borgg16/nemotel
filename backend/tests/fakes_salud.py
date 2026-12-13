"""Dobles de prueba que simulan las fuentes reales del módulo Salud (Prometheus, gNB y core).

Permiten probar cómo se ensamblan los estados sin laboratorio: cada prueba parte de un sistema sano
y cambia solo lo que quiere comprobar.
"""

import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.modules.salud.collectors import real
from app.modules.salud.collectors.gnb_ws import Medicion
from app.modules.salud.collectors.prometheus import ErrorPrometheus
from app.modules.salud.umbrales import ConfigUmbrales, umbrales_por_defecto

MUESTRA = Path(__file__).parent / "fixtures" / "gnb_ws_muestra.json"
AHORA = datetime(2026, 12, 2, 10, 0, 0, tzinfo=timezone.utc)

RAM_TOTAL = 16e9


def ue_base() -> dict:
    """Un UE real de la muestra capturada del gNB (en reposo: sin tráfico y SNR sin medida)."""
    mensajes = json.loads(MUESTRA.read_text(encoding="utf-8"))
    celdas = next(m for m in mensajes if "cells" in m)["cells"]
    return copy.deepcopy(celdas[0]["ue_list"][0])


def ue(**cambios) -> dict:
    return {**ue_base(), **cambios}


def ue_con_trafico(rnti=17921, snr=26.4, ok=100, nok=0, dl_mbps=28.9, ul_mbps=4.2, mcs=26, indice=0) -> dict:
    return ue(
        rnti=rnti, ue=indice, pucch_snr_db=snr, dl_nof_ok=ok, dl_nof_nok=nok, dl_mcs=mcs,
        dl_brate=dl_mbps * 1e6, ul_brate=ul_mbps * 1e6,
    )


def serie(inicio: float, fin: float, n: int = 5) -> list:
    paso = (fin - inicio) / (n - 1)
    return [(AHORA - timedelta(minutes=n - i), inicio + paso * i) for i in range(n)]


class PrometheusFalso:
    """Responde por consulta exacta. Por defecto, un sistema sano."""

    def __init__(self, caido: bool = False, **cambios):
        self.caido = caido
        self.minutos_pedidos: list[int] = []
        self.valores: dict[str, float | None] = {
            real.Q_PROM_MUESTRAS: 3.0,
            real.Q_PROCESOS_UP: 1.0,
            real.Q_NCORES: 16.0,
            real.Q_RAM_TOTAL: RAM_TOTAL,
            real.Q_HOST_CPU: 26.0,
            real.Q_HOST_RAM: 40.0,
            real.Q_DISCO: 47.0,
            real.Q_TEMP: None,  # este equipo no tiene sensor
            real.Q_GNB_PROCS: 1.0,
            real.Q_GNB_RAM_BYTES: 0.17 * RAM_TOTAL,  # 17 % del equipo
            real.Q_GNB_CPU_NUCLEOS: 1.6,  # 10 % de 16 núcleos
            real.Q_GNB_HILOS: 13.0,
            real.Q_GNB_UPTIME: 96.0,
            real.Q_GNB_REINICIOS: 0.0,
            real.Q_CORE_CPU_NUCLEOS: 0.16,
            real.Q_CORE_RAM_BYTES: 0.02 * RAM_TOTAL,
            real.Q_CORE_FUNCIONES: 11.0,
        }
        self.series = {
            real.S_GNB_RAM: serie(17.0, 18.0),
            real.S_CORE_SMF_UPF: serie(0.1, 0.2),
            real.Q_HOST_CPU: serie(25.0, 26.0),
        }
        for consulta, valor in cambios.items():
            self.valores[getattr(real, consulta)] = valor

    def instant(self, consulta: str):
        if self.caido:
            raise ErrorPrometheus("Prometheus no responde")
        return self.valores.get(consulta)

    def serie(self, consulta: str, minutos: int, pasos: int = 30) -> list:
        if self.caido:
            raise ErrorPrometheus("Prometheus no responde")
        self.minutos_pedidos.append(minutos)
        return self.series.get(consulta, [])


class GnbFalso:
    def __init__(self, ues=None, edad_s: float | None = 0.5, historial=None):
        self._ues = [] if ues is None else ues
        self._edad = edad_s
        self._historial = historial or []

    def ultima(self):
        if self._edad is None:
            return None
        return Medicion(recibido=1000.0, ues=self._ues, celda={})

    def edad(self):
        return self._edad

    def historial_dl(self, segundos: float):
        return self._historial


class CoreFalso:
    def __init__(self, valor="por_defecto"):
        self._valor = {"ues_activos": 1.0, "sesiones_pdu": 1.0} if valor == "por_defecto" else valor
        self.forzado = 0

    def leer(self, forzar: bool = False):
        if forzar:
            self.forzado += 1
        return self._valor


def fuentes(prom=None, gnb=None, core=None, umbrales: ConfigUmbrales | None = None, proceso="por_defecto", **ajustes):
    """Un conjunto de fuentes sano; cada prueba sustituye lo que necesite."""
    info = {"pid": 1849, "threads": 24, "policy": "SCHED_FIFO (prioridad 98)"}
    return real.Fuentes(
        prom=prom or PrometheusFalso(),
        gnb=gnb or GnbFalso(ues=[ue_con_trafico()]),
        core=core or CoreFalso(),
        umbrales=umbrales or umbrales_por_defecto(),
        proceso=(lambda nombre: info) if proceso == "por_defecto" else (lambda nombre: proceso),
        **ajustes,
    )


def construir(f=None, ventana="15m"):
    return real.construir_todo(f or fuentes(), ventana=ventana, ahora=AHORA)


def tarjeta(resultado, id_):
    return next(t for t in resultado.overview.cards if t.id == id_)


def indicador(tarjeta_, id_):
    return next(i for i in tarjeta_.indicators if i.id == id_)


def fila(resultado, id_):
    return next(r for r in resultado.comprobaciones.rows if r.id == id_)
