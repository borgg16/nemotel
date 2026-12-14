"""Cliente mínimo de la API HTTP de Prometheus.

Devuelve `None` (o listas vacías) cuando una consulta no tiene resultado, y lanza ErrorPrometheus
cuando Prometheus no responde: quien lo use decide cómo presentar cada caso. «No hay datos» y
«Prometheus caído» no son lo mismo.
"""

import math
import time
from datetime import datetime, timezone

import httpx


class ErrorPrometheus(Exception):
    """Prometheus no responde o devuelve un error."""


class Prometheus:
    def __init__(self, url: str, timeout: float = 3.0, cliente: httpx.Client | None = None, reloj=time.time):
        self._url = url.rstrip("/")
        self._cliente = cliente or httpx.Client(timeout=timeout)
        self._reloj = reloj

    def _pedir(self, ruta: str, parametros: dict) -> dict:
        try:
            respuesta = self._cliente.get(f"{self._url}{ruta}", params=parametros)
            respuesta.raise_for_status()
            datos = respuesta.json()
        except (httpx.HTTPError, ValueError) as error:
            raise ErrorPrometheus(f"Prometheus no responde: {error}") from error
        if datos.get("status") != "success":
            raise ErrorPrometheus(f"Prometheus devolvió un error: {datos.get('error', datos)}")
        return datos["data"]

    def instant(self, consulta: str) -> float | None:
        """Valor actual de la primera serie, o None si la consulta no devuelve nada (o es NaN)."""
        resultado = self._pedir("/api/v1/query", {"query": consulta})["result"]
        if not resultado:
            return None
        valor = float(resultado[0]["value"][1])
        return None if math.isnan(valor) else valor

    def serie(self, consulta: str, minutos: int, pasos: int = 30) -> list[tuple[datetime, float]]:
        """Serie de la primera serie de la consulta durante los últimos `minutos`, en unos `pasos` puntos.

        En ventanas largas (p. ej. 24 h → paso 48 min), un proceso recién arrancado devolvería < 2 puntos;
        en ese caso se pide con paso fino sobre la última hora para no dejar la tarjeta sin gráfica.
        """
        fin = self._reloj()
        puntos = self._rango(consulta, fin - minutos * 60, fin, max(1, int(minutos * 60 / pasos)))
        if len(puntos) < 2 and minutos > 60:
            puntos = self._rango(consulta, fin - 3600, fin, 30)
        return puntos

    def _rango(self, consulta: str, inicio: float, fin: float, paso: int) -> list[tuple[datetime, float]]:
        datos = self._pedir(
            "/api/v1/query_range", {"query": consulta, "start": inicio, "end": fin, "step": paso}
        )["result"]
        if not datos:
            return []
        return [
            (datetime.fromtimestamp(float(t), timezone.utc), float(v))
            for t, v in datos[0]["values"]
            if not math.isnan(float(v))
        ]
