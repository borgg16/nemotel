"""Punto de entrada de la API de NEMOTEL.

Descubre automáticamente cada módulo de app/modules/<nombre>/ que tenga un router.py
y lo monta bajo /api/<nombre>. Añadir un módulo no exige editar este fichero.
"""

import importlib
import pkgutil
from pathlib import Path

from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .core.entorno import cargar_env

# nemotel.env (NEMOTEL_*) se carga antes que nada, con las mismas reglas que scripts/nemotel-env.sh: así vale
# igual con scripts/arrancar.sh, con uvicorn directamente y con sudo. Lo que ya está en el entorno manda.
cargar_env()

from . import modules  # noqa: E402
from .core.config import APP_VERSION  # noqa: E402

# Carpeta de la interfaz (nemotel/frontend). Se sirve desde la raíz, así que la
# interfaz y la API comparten origen y no hace falta configurar CORS.
FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"

app = FastAPI(title="NEMOTEL API", version=APP_VERSION)


@app.get("/api/health", tags=["core"])
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    icono = FRONTEND_DIR / "assets" / "nemo-app-icon-dark-small.svg"
    if icono.is_file():
        return FileResponse(icono, media_type="image/svg+xml")
    return Response(status_code=204)


def _montar_modulos() -> None:
    for info in pkgutil.iter_modules(modules.__path__):
        # Las carpetas que empiezan por «_» (como _plantilla) no son módulos: no se montan.
        if not info.ispkg or info.name.startswith("_"):
            continue
        try:
            mod = importlib.import_module(f"{modules.__name__}.{info.name}.router")
        except ModuleNotFoundError as exc:
            # Paquete sin router.py (todavía en preparación): se ignora.
            if exc.name == f"{modules.__name__}.{info.name}.router":
                continue
            raise
        app.include_router(mod.router, prefix=f"/api/{info.name}", tags=[info.name])


_montar_modulos()


# Cualquier ruta /api/... que ningún módulo reconozca responde 404 en JSON.
# Va antes de montar la interfaz para que esta no devuelva un 404 en texto plano.
@app.api_route(
    "/api/{ruta:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    include_in_schema=False,
)
def api_no_encontrada(ruta: str) -> None:
    raise HTTPException(status_code=404, detail="Ruta de API no encontrada")


# La interfaz se monta la última: lo que no sea /api, /docs o /openapi.json
# se busca como fichero estático (index.html en la raíz).
class _InterfazSinCache(StaticFiles):
    """Ficheros de la interfaz con «Cache-Control: no-cache».

    Sin esta cabecera el navegador decide por su cuenta cuánto tiempo reutilizar los .js y .css, y tras
    actualizar el código puede seguir mostrando la versión antigua. Con «no-cache» pregunta siempre al
    servidor; si el fichero no ha cambiado, la respuesta es un 304 sin contenido (gracias al ETag).
    """

    def file_response(self, *args, **kwargs):
        respuesta = super().file_response(*args, **kwargs)
        respuesta.headers["Cache-Control"] = "no-cache"
        return respuesta


if FRONTEND_DIR.is_dir():
    app.mount("/", _InterfazSinCache(directory=FRONTEND_DIR, html=True), name="frontend")
