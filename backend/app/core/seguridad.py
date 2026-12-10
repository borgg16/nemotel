"""Protección común de las rutas con efecto real (Seguridad UE, Asistente…).

Una ruta que arranca, para o cambia algo del laboratorio solo se acepta:
  - desde este mismo equipo (127.0.0.1, localhost o ::1), tanto por la dirección del cliente
    como por la cabecera Host (esto último frena el «DNS rebinding»);
  - con la cabecera `X-Nemotel: 1`, que una web ajena abierta en el navegador no puede enviar
    sin permiso (CORS);
  - con el token de acciones en la cabecera `X-Nemotel-Token` (riesgo R7 del plan, T36). Así
    tampoco puede pedirlas otro programa u otro usuario de este equipo, que sí podría enviar las
    dos cabeceras anteriores.

El token es NEMOTEL_TOKEN si está definido; si no, el que hay en ~/.config/nemotel/token (del
usuario que lanzó sudo; NEMOTEL_TOKEN_FILE para otro sitio) y, si no hay, uno aleatorio que se
guarda ahí con permisos 0600 y se reutiliza en los siguientes arranques. Al arrancar, el portal
escribe en la terminal el enlace con el token (http://127.0.0.1:8000/#token=…): la interfaz lo
recoge de la dirección, lo guarda en el navegador y lo envía en cada acción.

Uso en un router:  `proteger(request)` al principio de la ruta.
"""

import hmac
import os
import pwd
import secrets
import sys
import threading
from pathlib import Path

from fastapi import HTTPException, Request

HOSTS_LOCALES = {"127.0.0.1", "localhost", "::1"}
CABECERA_TOKEN = "x-nemotel-token"

_token: dict[str, str | None] = {"valor": None}
_cerrojo = threading.Lock()


def _nombre_host(cabecera: str) -> str:
    """«127.0.0.1:8000» → «127.0.0.1»; «[::1]:8000» → «::1»."""
    cabecera = cabecera.strip().lower()
    if cabecera.startswith("["):
        return cabecera[1 : cabecera.find("]")] if "]" in cabecera else cabecera
    return cabecera.rsplit(":", 1)[0] if cabecera.count(":") == 1 else cabecera


# --- Token de acciones (R7) -----------------------------------------------------------------------


def _carpeta_personal() -> Path:
    nombre = os.environ.get("NEMOTEL_USER") or os.environ.get("SUDO_USER")
    if nombre:
        try:
            return Path(pwd.getpwnam(nombre).pw_dir)
        except KeyError:
            pass
    return Path.home()


def fichero_token() -> Path:
    valor = os.environ.get("NEMOTEL_TOKEN_FILE")
    if valor:
        return _carpeta_personal() / valor[2:] if valor.startswith("~/") else Path(valor)
    return _carpeta_personal() / ".config" / "nemotel" / "token"


def _devolver_al_usuario(ruta: Path) -> None:
    """Con sudo lo crea root: se le devuelve al usuario que lanzó sudo, para que pueda leerlo."""
    uid, gid = os.environ.get("SUDO_UID"), os.environ.get("SUDO_GID")
    if not uid or not gid or os.geteuid() != 0:
        return
    try:
        os.chown(ruta, int(uid), int(gid))
    except (OSError, ValueError):
        pass


def _guardar(ruta: Path, valor: str) -> None:
    nuevas = [p for p in (ruta.parent.parent, ruta.parent) if not p.exists()]
    ruta.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as f:
        f.write(valor + "\n")
    os.chmod(ruta, 0o600)
    for p in [*nuevas, ruta]:
        _devolver_al_usuario(p)


def token_actual() -> str:
    """El token de acciones: NEMOTEL_TOKEN, el guardado en el fichero o uno nuevo (que se guarda)."""
    entorno = os.environ.get("NEMOTEL_TOKEN")
    if entorno:
        return entorno
    with _cerrojo:
        if _token["valor"]:
            return _token["valor"]
        ruta = fichero_token()
        try:
            valor = ruta.read_text(encoding="utf-8").strip()
        except OSError:
            valor = ""
        if len(valor) < 16:
            valor = secrets.token_urlsafe(24)
            try:
                _guardar(ruta, valor)
            except OSError as error:
                print(f"NEMOTEL: no se pudo guardar el token en {ruta} ({error}); vale solo hasta que pare el portal.",
                      file=sys.stderr, flush=True)
        _token["valor"] = valor
        return valor


def enlace() -> str:
    """La dirección con la que abrir la consola para que sus acciones lleven el token."""
    return f"http://127.0.0.1:{os.environ.get('NEMOTEL_PORT', '8000')}/#token={token_actual()}"


def anunciar() -> None:
    """Escribe en la terminal el enlace con el token (no va al log del portal, que se ve en la web)."""
    print(
        f"\n  NEMOTEL · las acciones con efecto piden un token (R7). Abre la consola con:\n"
        f"    {enlace()}\n"
        f"  El token está también en {fichero_token() if not os.environ.get('NEMOTEL_TOKEN') else 'NEMOTEL_TOKEN'}.\n",
        file=sys.stderr,
        flush=True,
    )


# --- La comprobación ---------------------------------------------------------------------------------


def proteger(request: Request) -> None:
    cliente = request.client.host if request.client else ""
    if cliente not in HOSTS_LOCALES or _nombre_host(request.headers.get("host", "")) not in HOSTS_LOCALES:
        raise HTTPException(
            status_code=403,
            detail="Las acciones con efecto solo se aceptan desde este equipo: abre NEMOTEL en http://127.0.0.1:8000.",
        )
    if request.headers.get("x-nemotel") != "1":
        raise HTTPException(status_code=403, detail="Falta la cabecera «X-Nemotel: 1» de la interfaz de NEMOTEL.")
    recibido = request.headers.get(CABECERA_TOKEN, "")
    if not recibido or not hmac.compare_digest(recibido.encode(), token_actual().encode()):
        raise HTTPException(
            status_code=403,
            detail=(
                "Falta el token de acciones o no es válido: abre NEMOTEL con el enlace que el portal escribe al "
                f"arrancar (http://127.0.0.1:…/#token=…). El token está en {fichero_token()}."
            ),
        )


anunciar()
