"""Tráfico de cada UE según el gNB: cliente del WebSocket de métricas (remote_control de OCUDU).

Es el mismo WebSocket que usa Salud (y Telegraf para Grafana): al conectar se envía
`{"cmd": "metrics_subscribe"}` (solo lectura) y el gNB manda cada segundo un mensaje con `cells`,
cuya `ue_list` trae por UE su RNTI, `ul_brate` y `dl_brate` en bit/s (muestra real en
tests/fixtures/gnb_ws_muestra.json).

Salud tiene su propio cliente, pero un módulo no puede importar de otro (docs/MODULOS.md §7).
Si se mueve a app/core/, los dos módulos pueden compartirlo; hasta entonces, este solo guarda
lo que necesita Seguridad: la subida y la bajada de cada UE en los últimos minutos.

Corre en un hilo propio. Quien consulta solo lee el estado guardado, así que una caída del gNB
no bloquea la API: los UEs dejan de aparecer cuando sus datos envejecen.
"""

import json
import threading
import time
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class TraficoUE:
    rnti: str                                  # «0x4601»
    ul_mbps: float                             # media de los últimos segundos
    dl_mbps: float
    serie_ul: list[tuple[float, float]]        # (marca de inicio del intervalo, Mb/s medios), de antigua a reciente
    muestra: str | None = None                 # la última entrada del UE en el mensaje del gNB, tal cual (evidencia)
    muestra_ts: float | None = None            # cuándo llegó


def _conectar_por_defecto(url: str, **opciones):
    from websockets.sync.client import connect

    return connect(url, **opciones)


def rnti_hex(valor) -> str | None:
    """17921 → "0x4601". El gNB envía el RNTI como entero."""
    try:
        return f"0x{int(valor):04x}"
    except (TypeError, ValueError):
        return None


class ColectorUEs:
    def __init__(
        self,
        url: str,
        conectar=None,
        reloj=time.time,
        historial_s: float = 900.0,   # 15 minutos de historial por UE
        paso_s: float = 10.0,         # la serie agrupa las muestras de 10 en 10 segundos
        actual_s: float = 5.0,        # «actual» = media de los últimos 5 segundos
        hueco_s: float = 10.0,        # un UE que vuelve tras más de 10 s sin aparecer empieza de cero
    ):
        self._url = url
        self._conectar = conectar or _conectar_por_defecto
        self._reloj = reloj
        self._historial_s = historial_s
        self._paso_s = paso_s
        self._actual_s = actual_s
        self._hueco_s = hueco_s
        self._cerrojo = threading.Lock()
        self._muestras: dict[str, deque[tuple[float, float, float]]] = {}  # rnti → (marca, ul, dl)
        self._ultima: dict[str, tuple[float, str]] = {}  # rnti → (marca, su entrada del mensaje en JSON)
        self._ultimo_mensaje: float | None = None
        self._conectado = False
        self._parar = threading.Event()
        self._hilo: threading.Thread | None = None

    # --- ciclo de vida ---

    def iniciar(self) -> None:
        if self._hilo is not None:
            return
        self._hilo = threading.Thread(target=self._bucle, name="seguridad-ue-gnb", daemon=True)
        self._hilo.start()

    def detener(self) -> None:
        self._parar.set()

    def conectado(self) -> bool:
        return self._conectado

    def edad(self) -> float | None:
        """Segundos desde el último mensaje con métricas, o None si no ha llegado ninguno."""
        with self._cerrojo:
            ultimo = self._ultimo_mensaje
        return None if ultimo is None else max(0.0, self._reloj() - ultimo)

    # --- proceso de mensajes ---

    def procesar(self, mensaje: dict) -> None:
        """Guarda la subida y la bajada de cada UE si el mensaje lleva `cells`; ignora el resto."""
        celdas = mensaje.get("cells")
        if not celdas:
            return
        ahora = self._reloj()
        with self._cerrojo:
            self._ultimo_mensaje = ahora
            for ue in celdas[0].get("ue_list", []):
                rnti = rnti_hex(ue.get("rnti"))
                if rnti is None:
                    continue
                ul = float(ue.get("ul_brate", 0) or 0) / 1e6
                dl = float(ue.get("dl_brate", 0) or 0) / 1e6
                cola = self._muestras.setdefault(rnti, deque())
                if cola and ahora - cola[-1][0] > self._hueco_s:
                    # El UE se desconectó y volvió (con ZMQ suele recibir el mismo RNTI): es una
                    # sesión nueva, así que su línea base no debe heredar el tráfico de la anterior
                    cola.clear()
                cola.append((ahora, ul, dl))
                self._ultima[rnti] = (ahora, json.dumps(ue, ensure_ascii=False, sort_keys=True))
            limite = ahora - self._historial_s
            for rnti in list(self._muestras):
                cola = self._muestras[rnti]
                while cola and cola[0][0] < limite:
                    cola.popleft()
                if not cola:
                    del self._muestras[rnti]
                    self._ultima.pop(rnti, None)

    # --- lectura (segura entre hilos) ---

    def ues(self, max_edad_s: float = 5.0) -> list[TraficoUE]:
        """Los UEs que el gNB ha listado en los últimos `max_edad_s` segundos, con su tráfico."""
        ahora = self._reloj()
        with self._cerrojo:
            copia = {r: list(c) for r, c in self._muestras.items()}
            ultimas = dict(self._ultima)
        resultado = []
        for rnti, muestras in sorted(copia.items()):
            if not muestras or ahora - muestras[-1][0] > max_edad_s:
                continue
            recientes = [m for m in muestras if m[0] >= ahora - self._actual_s] or muestras[-1:]
            resultado.append(
                TraficoUE(
                    rnti=rnti,
                    ul_mbps=round(sum(m[1] for m in recientes) / len(recientes), 3),
                    dl_mbps=round(sum(m[2] for m in recientes) / len(recientes), 3),
                    serie_ul=self._serie(muestras),
                    muestra=ultimas.get(rnti, (None, None))[1],
                    muestra_ts=ultimas.get(rnti, (None, None))[0],
                )
            )
        return resultado

    def _serie(self, muestras: list[tuple[float, float, float]]) -> list[tuple[float, float]]:
        """Media de la subida por intervalos de `paso_s` segundos (el último puede estar incompleto)."""
        grupos: dict[int, list[float]] = {}
        for t, ul, _dl in muestras:
            grupos.setdefault(int(t // self._paso_s), []).append(ul)
        return [(k * self._paso_s, round(sum(v) / len(v), 3)) for k, v in sorted(grupos.items())]

    def _bucle(self) -> None:
        espera = 1.0
        while not self._parar.is_set():
            try:
                with self._conectar(self._url, open_timeout=5, close_timeout=2) as ws:
                    self._conectado = True
                    espera = 1.0
                    ws.send(json.dumps({"cmd": "metrics_subscribe"}))
                    while not self._parar.is_set():
                        try:
                            crudo = ws.recv(timeout=10)
                        except TimeoutError:
                            continue  # el gNB está callado: los UEs envejecen y dejan de listarse
                        self.procesar(json.loads(crudo))
            except Exception:
                pass  # sin conexión o conexión cerrada: se reintenta con espera creciente
            self._conectado = False
            self._parar.wait(espera)
            espera = min(espera * 2, 10.0)
