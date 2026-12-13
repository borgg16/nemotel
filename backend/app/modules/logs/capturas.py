"""Decodificación de las capturas PCAP con tshark, con los ajustes de Wireshark de la instalación.

Al instalar el laboratorio se configuró Wireshark (perfil «5G», guía OCUDU §6.5) con estos DLT de usuario:
    148 → nas-5gs · 149 → udp · 152 → ngap · 157 → mac-nr-framed
y el analizador heurístico `mac_nr_udp` (MAC-NR dentro de UDP), más RLC y PDCP. Aquí se pasan a tshark
como opciones (`-o uat:user_dlts:…`), así que no dependen del perfil del usuario que ejecuta la API.

Seguridad: tshark se ejecuta sin shell, con una lista de argumentos; el filtro de visualización es un solo
argumento y tshark lo valida (un filtro mal escrito devuelve su error, no ejecuta nada). Hay un tiempo máximo.
"""

import functools
import shlex
import shutil
import subprocess
import threading
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path

from ...core.estado import Estado
from .schemas import Paquete

DLT_USUARIO = [
    '"User 1 (DLT=148)","nas-5gs","0","","0",""',
    '"User 2 (DLT=149)","udp","0","","0",""',
    '"User 5 (DLT=152)","ngap","0","","0",""',
    '"User 10 (DLT=157)","mac-nr-framed","0","","0",""',
]
HEURISTICOS = ["mac_nr_udp", "rlc_nr_udp", "pdcp_nr_udp"]
PREFERENCIAS = ["nas-5gs.null_decipher:TRUE"]  # el laboratorio usa cifrado nulo: se puede leer el NAS

CAMPOS = [
    "frame.number", "frame.time_epoch", "frame.len", "mac-nr.direction", "mac-nr.rnti",
    "_ws.col.Protocol", "_ws.col.Info", "_ws.expert.severity", "_ws.malformed",
]

# Códigos de salida de tshark que dejan una lista válida (0: bien; 2: aviso; 14: el fichero acaba a medio
# paquete porque el programa lo está escribiendo). 4 es «filtro no válido».
SALIDAS_VALIDAS = {0, 2, 14}

# Como mucho dos tshark a la vez: cada uno puede tardar segundos con una captura grande
_TSHARK_A_LA_VEZ = threading.BoundedSemaphore(2)

AVISO_EXPERTO = 0x00600000  # PI_WARN
ERROR_EXPERTO = 0x00800000  # PI_ERROR


class ErrorFiltro(ValueError):
    """El filtro de visualización no es válido. El mensaje es el de tshark."""


class ErrorCaptura(RuntimeError):
    """tshark no está o no pudo leer la captura."""


def tshark_bin() -> str | None:
    return shutil.which("tshark")


@functools.cache
def version() -> str | None:
    binario = tshark_bin()
    if not binario:
        return None
    try:
        r = subprocess.run([binario, "--version"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    primera = (r.stdout or "").splitlines()[:1]
    return primera[0].strip() if primera else None


def opciones() -> list[str]:
    args: list[str] = []
    for d in DLT_USUARIO:
        args += ["-o", f"uat:user_dlts:{d}"]
    for p in PREFERENCIAS:
        args += ["-o", p]
    for h in HEURISTICOS:
        args += ["--enable-heuristic", h]
    return args


def orden_wireshark(ruta: Path, filtro: str | None) -> str:
    """La orden para abrir la misma vista en Wireshark (con los mismos ajustes), lista para copiar."""
    partes = ["wireshark", *opciones(), "-r", str(ruta)]
    if filtro:
        partes += ["-Y", filtro]
    return shlex.join(partes)


def validar_filtro(filtro: str) -> str:
    filtro = filtro.strip()
    if len(filtro) > 400:
        raise ErrorFiltro("El filtro es demasiado largo (máximo 400 caracteres)")
    if any(c in filtro for c in "\n\r\x00"):
        raise ErrorFiltro("El filtro no puede tener saltos de línea")
    return filtro


def _binario() -> str:
    binario = tshark_bin()
    if not binario:
        raise ErrorCaptura("tshark no está instalado (sudo apt install tshark)")
    return binario


def _ejecutar(args: list[str], timeout: float, ejecutar) -> subprocess.CompletedProcess:
    binario = _binario()
    with _TSHARK_A_LA_VEZ:
        try:
            return ejecutar([binario, *args], capture_output=True, text=True, errors="replace", timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise ErrorCaptura(f"tshark tardó más de {timeout:.0f} s: prueba un filtro más concreto") from exc
        except OSError as exc:
            raise ErrorCaptura(f"No se pudo ejecutar tshark: {exc}") from exc


def _lineas_tshark(args: list[str], maximo: int, timeout: float) -> tuple[list[str], int, str, bool]:
    """Ejecuta tshark y lee su salida línea a línea; al pasar de `maximo` líneas lo para (no guarda en memoria
    la decodificación entera de una captura grande). Devuelve (líneas, código, stderr, cortado)."""
    binario = _binario()
    with _TSHARK_A_LA_VEZ:
        try:
            proc = subprocess.Popen(
                [binario, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace"
            )
        except OSError as exc:
            raise ErrorCaptura(f"No se pudo ejecutar tshark: {exc}") from exc
        reloj = threading.Timer(timeout, proc.kill)
        reloj.start()
        lineas: list[str] = []
        cortado = False
        try:
            assert proc.stdout is not None
            for linea in proc.stdout:
                lineas.append(linea.rstrip("\n"))
                if len(lineas) > maximo:
                    cortado = True
                    proc.kill()
                    break
            _salida, stderr = proc.communicate()
        finally:
            reloj.cancel()
        if not cortado and proc.returncode is not None and proc.returncode < 0:
            raise ErrorCaptura(f"tshark tardó más de {timeout:.0f} s: prueba un filtro más concreto")
        return lineas, (0 if cortado else proc.returncode), stderr or "", cortado


def _error_tshark(stderr: str) -> str:
    lineas = [x.rstrip() for x in (stderr or "").splitlines() if x.strip()]
    texto = "\n".join(lineas[:3])
    return texto.removeprefix("tshark: ") or "tshark no pudo leer la captura"


def _aviso(severidades: str, malformado: str) -> Estado | None:
    valores = []
    for s in severidades.split(","):
        try:
            valores.append(int(s, 0))
        except ValueError:
            continue
    maximo = max(valores, default=0)
    if malformado or maximo >= ERROR_EXPERTO:
        return Estado.serious
    if maximo >= AVISO_EXPERTO:
        return Estado.warning
    return None


def _paquete(linea: str) -> Paquete | None:
    c = linea.split("\t")
    if len(c) < len(CAMPOS):
        c += [""] * (len(CAMPOS) - len(c))
    numero, epoch, longitud, direccion, rnti, protocolo, info, severidad, malformado = c[: len(CAMPOS)]
    try:
        n = int(numero)
    except ValueError:
        return None
    try:
        ts = datetime.fromtimestamp(float(epoch), tz=timezone.utc)
    except ValueError:
        ts = None
    return Paquete(
        numero=n,
        ts=ts,
        longitud=int(longitud) if longitud.isdigit() else None,
        protocolo=protocolo or "—",
        info=" ".join(info.split()),
        direccion={"0": "UL", "1": "DL"}.get(direccion.split(",")[0]),
        rnti=rnti.split(",")[0] or None,
        aviso=_aviso(severidad, malformado),
    )


_CACHE: "OrderedDict[tuple, tuple[list[Paquete], bool, str | None]]" = OrderedDict()
_CERROJO = threading.Lock()


_MAX_CACHE = 32
_ERRORES_DE_FILTRO = ("unexpected", "not a valid", "neither a field")


def _guardado(clave: tuple):
    with _CERROJO:
        guardado = _CACHE.get(clave)
        if guardado is not None:
            _CACHE.move_to_end(clave)
        return guardado


def _guardar(clave: tuple, resultado) -> None:
    with _CERROJO:
        _CACHE[clave] = resultado
        while len(_CACHE) > _MAX_CACHE:
            _CACHE.popitem(last=False)


def _args_paquetes(ruta: Path, filtro: str | None) -> list[str]:
    args = [*opciones(), "-r", str(ruta), "-T", "fields", "-E", "separator=/t", "-E", "occurrence=a", "-E", "aggregator=,"]
    for campo in CAMPOS:
        args += ["-e", campo]
    return args + (["-Y", filtro] if filtro else [])


def _comprobar_salida(codigo: int, stderr: str) -> None:
    """ErrorFiltro si tshark rechazó el filtro; ErrorCaptura si falló por otra cosa."""
    if codigo in SALIDAS_VALIDAS:
        return
    motivo = _error_tshark(stderr)
    if codigo == 4 or any(texto in motivo for texto in _ERRORES_DE_FILTRO):
        raise ErrorFiltro(motivo)
    raise ErrorCaptura(motivo)


def _primeros(salida: list[str], limite: int) -> tuple[list[Paquete], bool]:
    """Los primeros `limite` paquetes legibles y si había más."""
    lista: list[Paquete] = []
    for p in filter(None, map(_paquete, salida)):
        if len(lista) >= limite:
            return lista, True
        lista.append(p)
    return lista, False


def paquetes(ruta: Path, filtro: str | None, limite: int, *, timeout: float = 20.0, ejecutar=None) -> tuple[list[Paquete], bool, str | None]:
    """Los primeros `limite` paquetes que cumplen el filtro. Devuelve (paquetes, truncado, aviso).

    Lanza ErrorFiltro si tshark rechaza el filtro y ErrorCaptura si no puede leer el fichero.
    `ejecutar` (como subprocess.run) solo se usa en las pruebas; sin él, la salida se lee en streaming
    y el resultado se guarda en una caché por fichero, filtro y límite."""
    try:
        st = ruta.stat()
    except OSError as exc:
        raise ErrorCaptura(f"No se pudo leer la captura: {exc.strerror or exc}") from exc
    clave = (str(ruta), st.st_size, st.st_mtime_ns, filtro, limite)
    usar_cache = ejecutar is None
    if usar_cache and (guardado := _guardado(clave)) is not None:
        return guardado
    args = _args_paquetes(ruta, filtro)
    if usar_cache:
        salida, codigo, stderr, _cortado = _lineas_tshark(args, limite, timeout)
    else:
        r = _ejecutar(args, timeout, ejecutar)
        salida, codigo, stderr = (r.stdout or "").splitlines(), r.returncode, r.stderr or ""
    _comprobar_salida(codigo, stderr)
    lista, truncado = _primeros(salida, limite)
    aviso = "La captura se está escribiendo: el último paquete está incompleto y no se muestra" if codigo == 14 else None
    resultado = (lista, truncado, aviso)
    if usar_cache:
        _guardar(clave, resultado)
    return resultado


def detalle(ruta: Path, numero: int, *, timeout: float = 20.0, ejecutar=subprocess.run) -> str:
    """El árbol de protocolos de un paquete (lo que Wireshark enseña en su panel central)."""
    if not ruta.exists():
        raise ErrorCaptura("La captura ya no existe")
    args = [*opciones(), "-r", str(ruta), "-Y", f"frame.number == {int(numero)}", "-V"]
    r = _ejecutar(args, timeout, ejecutar)
    if r.returncode not in SALIDAS_VALIDAS:
        raise ErrorCaptura(_error_tshark(r.stderr))
    texto = (r.stdout or "").strip()
    if not texto:
        raise LookupError(numero)
    return texto
