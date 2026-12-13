"""Configuración común de las pruebas.

El token de acciones (app/core/seguridad.py) se fija aquí, antes de importar la aplicación, para que
las pruebas no lean ni escriban ~/.config/nemotel/token. Los clientes que llaman como la pantalla
envían PANTALLA (X-Nemotel y el token).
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

PANTALLA = {"X-Nemotel": "1", "X-Nemotel-Token": TOKEN_PRUEBAS}
