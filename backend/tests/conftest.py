"""Configuración común de las pruebas.

El token de acciones (app/core/seguridad.py) se fija aquí, antes de importar la aplicación, para que
las pruebas no lean ni escriban ~/.config/nemotel/token. Los clientes que llaman como la pantalla
envían PANTALLA (X-Nemotel y el token).
"""

import os

TOKEN_PRUEBAS = "token-de-pruebas-0123456789"
os.environ["NEMOTEL_TOKEN"] = TOKEN_PRUEBAS

PANTALLA = {"X-Nemotel": "1", "X-Nemotel-Token": TOKEN_PRUEBAS}
