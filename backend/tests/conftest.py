"""Configuración común de las pruebas.

El token de acciones (app/core/seguridad.py) se fija aquí, antes de importar la aplicación, para que
las pruebas no lean ni escriban ~/.config/nemotel/token. Los clientes que llaman como la pantalla
envían PANTALLA (X-Nemotel y el token).

Las pruebas tampoco leen el fichero de configuración de quien las ejecuta (nemotel.env): si no, darían
distinto resultado según lo que cada uno tenga configurado (p. ej. niveles del continuo del asistente).
Las que prueban la carga del fichero se lo pasan explícitamente.
"""

import os
import tempfile
from pathlib import Path

TOKEN_PRUEBAS = "token-de-pruebas-0123456789"
os.environ["NEMOTEL_TOKEN"] = TOKEN_PRUEBAS

# El log del portal se engancha al importar la aplicación: sin esto, lo que registran las pruebas
# acababa en el log real del laboratorio (~/Logs/nemotel_portal.log) y salía en Resumen y en Logs
# como si fuera del laboratorio («PRUEBAS · El gNB no responde»)
os.environ["NEMOTEL_PORTAL_LOG"] = str(Path(tempfile.mkdtemp(prefix="nemotel-pruebas-")) / "portal.log")

# Ni nemotel.env del equipo, ni precargar el modelo de Edge en el Ollama de quien ejecuta las pruebas
os.environ["NEMOTEL_ENV"] = "ninguno"
os.environ["NEMOTEL_EDGE_OLLAMA_PRECARGA"] = "0"

# Sin pantalla, ninguna prueba puede abrir una terminal de verdad (que pediría la contraseña de sudo y
# actuaría sobre el laboratorio de quien las ejecuta). Las que prueban la terminal pasan su propio entorno.
os.environ.pop("DISPLAY", None)
os.environ.pop("WAYLAND_DISPLAY", None)

PANTALLA = {"X-Nemotel": "1", "X-Nemotel-Token": TOKEN_PRUEBAS}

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
