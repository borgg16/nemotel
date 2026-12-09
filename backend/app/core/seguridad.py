"""Protección común de las rutas con efecto real (Seguridad UE, Asistente…).

Una ruta que arranca, para o cambia algo del laboratorio solo se acepta:
  - desde este mismo equipo (127.0.0.1, localhost o ::1), tanto por la dirección del cliente
    como por la cabecera Host (esto último frena el «DNS rebinding»);
  - con la cabecera `X-Nemotel: 1`, que una web ajena abierta en el navegador no puede enviar
    sin permiso (CORS).

Uso en un router:  `proteger(request)` al principio de la ruta.
"""

from fastapi import HTTPException, Request

HOSTS_LOCALES = {"127.0.0.1", "localhost", "::1"}


def _nombre_host(cabecera: str) -> str:
    """«127.0.0.1:8000» → «127.0.0.1»; «[::1]:8000» → «::1»."""
    cabecera = cabecera.strip().lower()
    if cabecera.startswith("["):
        return cabecera[1 : cabecera.find("]")] if "]" in cabecera else cabecera
    return cabecera.rsplit(":", 1)[0] if cabecera.count(":") == 1 else cabecera


def proteger(request: Request) -> None:
    cliente = request.client.host if request.client else ""
    if cliente not in HOSTS_LOCALES or _nombre_host(request.headers.get("host", "")) not in HOSTS_LOCALES:
        raise HTTPException(
            status_code=403,
            detail="Las acciones con efecto solo se aceptan desde este equipo: abre NEMOTEL en http://127.0.0.1:8000.",
        )
    if request.headers.get("x-nemotel") != "1":
        raise HTTPException(status_code=403, detail="Falta la cabecera «X-Nemotel: 1» de la interfaz de NEMOTEL.")
