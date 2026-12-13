"""Un solo cliente del WebSocket de métricas del gNB (remote_control de OCUDU) para todo el portal.

Antes Salud y Seguridad UE abrían cada uno su conexión al mismo WebSocket. Ahora hay una por URL
(`compartido(url)`), y cada módulo se suscribe con una función que recibe cada mensaje ya decodificado:

    cliente = compartido(settings.gnb_ws_url)
    cliente.suscribir(mi_colector.procesar)
    cliente.iniciar()

Al conectar se envía `{"cmd": "metrics_subscribe"}` (orden de solo lectura, la única que se envía) y el gNB
manda mensajes periódicos; el que trae `cells` lleva las métricas de la celda y la lista de UEs (muestra real
en tests/fixtures/gnb_ws_muestra.json). Corre en un hilo propio con reconexión y espera creciente: una caída
del gNB no bloquea la API, los datos de cada módulo simplemente envejecen. Un suscriptor que falla no tumba
la conexión ni a los demás.
"""

import json
import threading
import time
from collections.abc import Callable

Suscriptor = Callable[[dict], None]


def _conectar_por_defecto(url: str, **opciones):
    from websockets.sync.client import connect

    return connect(url, **opciones)


class ClienteGnbWs:
    def __init__(
        self,
        url: str,
        conectar=None,
        reloj=time.time,
        espera_inicial: float = 1.0,
        espera_maxima: float = 10.0,
        nombre_hilo: str = "colector-gnb",
    ):
        self.url = url
        self._conectar = conectar or _conectar_por_defecto
        self._reloj = reloj
        self._espera_inicial = espera_inicial
        self._espera_maxima = espera_maxima
        self._nombre_hilo = nombre_hilo
        self._cerrojo = threading.Lock()
        self._suscriptores: list[Suscriptor] = []
        self._ultimo: float | None = None  # cuándo llegó el último mensaje
        self._conectado = False
        self._parar = threading.Event()
        self._hilo: threading.Thread | None = None

    # --- suscriptores ---

    def suscribir(self, funcion: Suscriptor) -> None:
        with self._cerrojo:
            if funcion not in self._suscriptores:
                self._suscriptores.append(funcion)

    def desuscribir(self, funcion: Suscriptor) -> None:
        with self._cerrojo:
            if funcion in self._suscriptores:
                self._suscriptores.remove(funcion)

    # --- ciclo de vida ---

    def iniciar(self) -> None:
        with self._cerrojo:
            if self._hilo is not None:
                return
            self._hilo = threading.Thread(target=self._bucle, name=self._nombre_hilo, daemon=True)
        self._hilo.start()

    def detener(self) -> None:
        self._parar.set()

    def conectado(self) -> bool:
        return self._conectado

    def edad(self) -> float | None:
        """Segundos desde el último mensaje, o None si no ha llegado ninguno."""
        with self._cerrojo:
            ultimo = self._ultimo
        return None if ultimo is None else max(0.0, self._reloj() - ultimo)

    # --- mensajes ---

    def repartir(self, mensaje: dict) -> None:
        """Entrega un mensaje a cada suscriptor (lo usa el hilo; las pruebas pueden llamarlo directamente)."""
        with self._cerrojo:
            self._ultimo = self._reloj()
            suscriptores = list(self._suscriptores)
        for funcion in suscriptores:
            try:
                funcion(mensaje)
            except Exception:  # un módulo con un fallo no deja sin datos a los demás
                pass

    def _bucle(self) -> None:
        """Conecta, escucha hasta que se corta y reintenta con espera creciente (se reinicia al conectar)."""
        espera = self._espera_inicial
        while not self._parar.is_set():
            try:
                self._escuchar()
            except Exception:
                pass  # sin conexión, conexión cerrada o un mensaje que no es JSON: se reintenta
            if self._conectado:
                espera = self._espera_inicial  # llegó a conectar: la siguiente espera vuelve a ser la corta
            self._conectado = False
            self._parar.wait(espera)
            espera = min(espera * 2, self._espera_maxima)

    def _escuchar(self) -> None:
        """Una conexión: se suscribe a las métricas y reparte cada mensaje hasta que se pide parar."""
        with self._conectar(self.url, open_timeout=5, close_timeout=2) as ws:
            self._conectado = True
            ws.send(json.dumps({"cmd": "metrics_subscribe"}))
            while not self._parar.is_set():
                self._recibir(ws)

    def _recibir(self, ws) -> None:
        try:
            crudo = ws.recv(timeout=10)
        except TimeoutError:
            return  # el gNB está callado: los datos envejecen y se verán como «sin datos»
        self.repartir(json.loads(crudo))


_clientes: dict[str, ClienteGnbWs] = {}
_cerrojo_clientes = threading.Lock()


def compartido(url: str) -> ClienteGnbWs:
    """El cliente de esa URL, el mismo para todos los módulos (se crea la primera vez)."""
    with _cerrojo_clientes:
        if url not in _clientes:
            _clientes[url] = ClienteGnbWs(url)
        return _clientes[url]
