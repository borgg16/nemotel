"""Configuración común de las pruebas.

Las pruebas no leen el `.env` de quien las ejecuta: si no, darían distinto resultado según lo que cada
uno tenga configurado (p. ej. niveles del continuo del asistente). Las que prueban la carga del .env
le pasan el fichero explícitamente.
"""

import os

os.environ["NEMOTEL_ENV_FILE"] = ""
# Ni precargar el modelo de Edge en el Ollama de quien ejecuta las pruebas al arrancar la app
os.environ["NEMOTEL_EDGE_OLLAMA_PRECARGA"] = "0"


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def verificacion_rapida(monkeypatch):
    """La verificación del efecto de una acción espera de verdad (2 s entre comprobaciones, 15 s de
    margen): en las pruebas, al mínimo, para que no tarden minutos."""
    from app.modules.asistente import verificacion

    monkeypatch.setattr(verificacion, "INTERVALO", 0.001)
    monkeypatch.setattr(verificacion, "MARGEN", 0.01)


@pytest.fixture(autouse=True)
def respaldos_en_tmp(monkeypatch, tmp_path):
    """Las copias de los cambios de configuración del asistente, fuera de app/…/datos."""
    monkeypatch.setenv("NEMOTEL_ASISTENTE_RESPALDOS", str(tmp_path / "respaldos"))
