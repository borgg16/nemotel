"""Métricas del gNB para Salud, del WebSocket de métricas (remote_control de OCUDU).

La conexión es la común del portal (app/core/gnb_ws.py), la misma que usa Seguridad UE: aquí solo se procesa
cada mensaje. El que interesa es el que lleva `cells`, con las métricas de la celda y la lista de UEs (muestra
real en tests/fixtures/gnb_ws_muestra.json). Se guarda la última medición y la bajada total de los últimos
minutos; quien consulta solo lee ese estado, así que una caída del gNB no bloquea la API: la medición
envejece y se presenta como «sin datos».
"""

import threading
import time
from collections import deque
from dataclasses import dataclass

from ....core.gnb_ws import ClienteGnbWs, compartido


@dataclass(frozen=True)
class Medicion:
    recibido: float  # marca del reloj en que llegó
    ues: list[dict]
    celda: dict


class ColectorGnb:
    def __init__(
        self,
        url: str,
        conectar=None,
        reloj=time.time,
        historial_s: float = 900.0,
        espera_inicial: float = 1.0,
        espera_maxima: float = 10.0,
    ):
        # Con `conectar` (las pruebas) se usa un cliente propio; si no, el común del portal
        self._cliente = (
            ClienteGnbWs(url, conectar=conectar, espera_inicial=espera_inicial, espera_maxima=espera_maxima)
            if conectar is not None else compartido(url)
        )
        self._reloj = reloj
        self._historial_s = historial_s
        self._cerrojo = threading.Lock()
        self._ultima: Medicion | None = None
        self._historial: deque[tuple[float, float]] = deque()  # (marca, Mb/s de bajada total)

    # --- ciclo de vida ---

    def iniciar(self) -> None:
        self._cliente.suscribir(self.procesar)
        self._cliente.iniciar()

    def detener(self) -> None:
        self._cliente.desuscribir(self.procesar)
        if self._cliente is not compartido(self._cliente.url):
            self._cliente.detener()  # el común sigue para los demás módulos

    @property
    def _hilo(self) -> threading.Thread | None:
        return self._cliente._hilo

    # --- lectura (segura entre hilos) ---

    def ultima(self) -> Medicion | None:
        with self._cerrojo:
            return self._ultima

    def edad(self) -> float | None:
        """Segundos desde el último mensaje de métricas, o None si no ha llegado ninguno."""
        medicion = self.ultima()
        return None if medicion is None else max(0.0, self._reloj() - medicion.recibido)

    def conectado(self) -> bool:
        return self._cliente.conectado()

    def historial_dl(self, segundos: float) -> list[tuple[float, float]]:
        """Bajada total (Mb/s) de los últimos `segundos`, desde que arrancó el colector."""
        limite = self._reloj() - segundos
        with self._cerrojo:
            return [(t, v) for t, v in self._historial if t >= limite]

    # --- proceso de mensajes ---

    def procesar(self, mensaje: dict) -> None:
        """Guarda la medición si el mensaje es de los que llevan `cells`; ignora el resto."""
        celdas = mensaje.get("cells")
        if not celdas:
            return
        celda = celdas[0]
        ues = list(celda.get("ue_list", []))
        ahora = self._reloj()
        total_dl = sum(float(u.get("dl_brate", 0) or 0) for u in ues) / 1e6
        with self._cerrojo:
            self._ultima = Medicion(recibido=ahora, ues=ues, celda=dict(celda.get("cell_metrics", {})))
            self._historial.append((ahora, total_dl))
            while self._historial and self._historial[0][0] < ahora - self._historial_s:
                self._historial.popleft()
