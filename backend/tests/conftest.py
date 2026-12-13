"""Configuración común de las pruebas.

Las pruebas no leen el `.env` de quien las ejecuta: si no, darían distinto resultado según lo que cada
uno tenga configurado (p. ej. niveles del continuo del asistente). Las que prueban la carga del .env
le pasan el fichero explícitamente.
"""

import os

os.environ["NEMOTEL_ENV_FILE"] = ""
# Ni precargar el modelo de Edge en el Ollama de quien ejecuta las pruebas al arrancar la app
os.environ["NEMOTEL_EDGE_OLLAMA_PRECARGA"] = "0"
