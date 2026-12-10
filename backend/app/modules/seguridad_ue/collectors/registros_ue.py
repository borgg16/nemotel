"""Intentos de registro de un UE a partir de su log (ue.log de srsue).

Alimenta las reglas «tormenta de señalización» y «fallos de registro» y el historial de registros.
Los patrones y las fases vienen del portal de monitorización de Edison, que los usaba con el
ue.log del laboratorio:

  - un intento empieza con «Sending Registration Request»,
  - pasa por «Random Access Complete» (con el C-RNTI) y «RRC Connected»,
  - termina bien con «PDU Session Establishment successful» o mal con un fallo.

Formato de una línea de ue.log (marca de tiempo en UTC, sin zona):
    2026-11-18T16:44:40.491975 [NAS5G  ] [I] Sending Registration Request
"""

import os
import re
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ....core.evidencia import Evidencia

LINEA = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?)\s+\[[^\]]*\]\s*(?:\[[A-Z]\]\s*)?(.*)$")
RNTI = re.compile(r"c-rnti=(0x[0-9a-fA-F]+)")
IP = re.compile(r"IP:\s*(\d+\.\d+\.\d+\.\d+)")

INICIO = "Sending Registration Request"
ACCESO = "Random Access Complete"
RRC = "RRC Connected"
EXITO = "PDU Session Establishment successful"
# Los dos primeros vienen del portal de Edison; los rechazos son los mensajes NAS de rechazo de 5G.
FALLOS = {
    "Completed with failure": "El UE no encontró la celda (Cell Selection - Completed with failure)",
    "Could not finish setup request": "No se completó el establecimiento de la conexión",
    "Registration Reject": "El core rechazó el registro (Registration Reject)",
    "Authentication Reject": "El core rechazó la autenticación (Authentication Reject)",
}
SIN_RESPUESTA_S = 120  # un intento sin final pasado este tiempo cuenta como fallido
MAX_EVIDENCIAS = 10    # líneas que se guardan como evidencia de un recuento (las más recientes)


@dataclass(frozen=True)
class Recuento:
    intentos: int  # registros iniciados dentro de la ventana
    exitos: int    # sesiones PDU establecidas dentro de la ventana
    fallos: int    # intentos que terminaron en fallo dentro de la ventana
    # Las líneas que se han contado (las más recientes), con fichero y número de línea
    evidencias_intentos: list[Evidencia] = field(default_factory=list)
    evidencias_fallos: list[Evidencia] = field(default_factory=list)


class Lineas(list):
    """Las líneas leídas de un log, con el fichero y el número de línea de la primera (para las evidencias).
    Es una lista de str, así que sirve donde antes se pasaba una lista."""

    def __init__(self, lineas=(), ruta: Path | None = None, primera: int = 1):
        super().__init__(lineas)
        self.ruta = ruta
        self.primera = primera

    def numero(self, indice: int) -> int:
        return self.primera + indice


@dataclass
class Intento:
    """Un intento de registro completo, con la duración de cada fase."""

    inicio: datetime                       # UTC, sin zona (como el log)
    ok: bool = False
    causa: str = ""
    rnti: str | None = None
    ip: str | None = None
    fin: datetime | None = None
    acceso: datetime | None = None         # «Random Access Complete»
    rrc: datetime | None = None            # «RRC Connected»
    fases: list[tuple[str, float]] = field(default_factory=list)  # (nombre, segundos)
    evidencias: list[Evidencia] = field(default_factory=list)      # las líneas de cada hito del intento


# Líneas que hay antes de un desplazamiento, por fichero: así no se cuentan desde el principio en cada lectura
_contados: dict[tuple, tuple[int, int]] = {}  # (ruta, inodo) → (desplazamiento, líneas antes de él)
_cerrojo = threading.Lock()


def _lineas_antes(f, ruta: Path, inodo: int, hasta: int) -> int:
    """Cuántos saltos de línea hay en los primeros `hasta` bytes (incremental si el fichero solo crece)."""
    clave = (str(ruta), inodo)
    with _cerrojo:
        desde, cuenta = _contados.get(clave, (0, 0))
    if desde > hasta:  # el fichero se ha sobrescrito: se cuenta de nuevo
        desde, cuenta = 0, 0
    f.seek(desde)
    resto = hasta - desde
    while resto > 0:
        bloque = f.read(min(resto, 1 << 20))
        if not bloque:
            break
        cuenta += bloque.count(b"\n")
        resto -= len(bloque)
    with _cerrojo:
        _contados[clave] = (hasta, cuenta)
    return cuenta


def leer(ruta: Path, max_bytes: int = 2_000_000) -> Lineas:
    """Las últimas líneas completas del fichero (ue.log crece mucho: solo se leen los últimos `max_bytes`),
    con el número de línea de la primera."""
    try:
        with open(ruta, "rb") as f:
            st = os.fstat(f.fileno())
            inicio = max(0, st.st_size - max_bytes)
            antes = _lineas_antes(f, ruta, st.st_ino, inicio) if inicio else 0
            cortada = False
            if inicio:
                f.seek(inicio - 1)
                cortada = f.read(1) != b"\n"  # ¿empieza la lectura a mitad de una línea?
            f.seek(inicio)
            datos = f.read()
    except OSError:
        return Lineas(ruta=Path(ruta))
    if cortada:
        corte = datos.find(b"\n")  # la primera línea está cortada por la mitad: se descarta
        datos = datos[corte + 1:] if corte >= 0 else b""
        antes += 1
    return Lineas(datos.decode("utf-8", "replace").splitlines(), ruta=Path(ruta), primera=antes + 1)


def _evidencia(lineas, indice: int, ts: datetime, nota: str) -> Evidencia | None:
    """La línea `indice` como evidencia (solo si se sabe de qué fichero salió)."""
    ruta = getattr(lineas, "ruta", None)
    if ruta is None:
        return None
    return Evidencia.de_log(ruta, lineas.numero(indice), lineas[indice], ts=ts.replace(tzinfo=timezone.utc),
                            fuente="ue", nota=nota)


def _sin_zona(ahora: datetime) -> datetime:
    return ahora.astimezone(timezone.utc).replace(tzinfo=None) if ahora.tzinfo else ahora


def _mensajes(lineas: list[str]):
    """(marca, mensaje, índice de la línea) de cada línea con formato de ue.log, en orden de tiempo."""
    resultado = []
    for i, linea in enumerate(lineas):
        m = LINEA.match(linea)
        if not m:
            continue
        try:
            resultado.append((datetime.fromisoformat(m.group(1)), m.group(2), i))
        except ValueError:
            continue
    resultado.sort(key=lambda x: x[0])
    return resultado


def _causa_fallo(mensaje: str) -> str | None:
    return next((causa for patron, causa in FALLOS.items() if patron in mensaje), None)


def contar(lineas: list[str], ahora: datetime, ventana: timedelta = timedelta(minutes=1)) -> Recuento:
    """Cuenta intentos, éxitos y fallos de registro ocurridos en la ventana que termina en `ahora`."""
    ahora = _sin_zona(ahora)
    desde = ahora - ventana
    intentos = exitos = fallos = 0
    ev_intentos: list[Evidencia] = []
    ev_fallos: list[Evidencia] = []
    for ts, mensaje, i in _mensajes(lineas):
        if not desde < ts <= ahora:
            continue
        if INICIO in mensaje:
            intentos += 1
            ev_intentos.append(_evidencia(lineas, i, ts, "intento de registro"))
        elif EXITO in mensaje:
            exitos += 1
        elif causa := _causa_fallo(mensaje):
            fallos += 1
            ev_fallos.append(_evidencia(lineas, i, ts, causa))
    return Recuento(intentos=intentos, exitos=exitos, fallos=fallos,
                    evidencias_intentos=[e for e in ev_intentos if e][-MAX_EVIDENCIAS:],
                    evidencias_fallos=[e for e in ev_fallos if e][-MAX_EVIDENCIAS:])


def _cerrar(intento: Intento, fin: datetime, ok: bool, causa: str) -> Intento:
    intento.ok, intento.causa, intento.fin = ok, causa, fin
    puntos = [(intento.inicio, "")]
    for nombre, marca in (("Búsqueda y acceso aleatorio", intento.acceso), ("Conexión RRC", intento.rrc)):
        if marca is not None:
            puntos.append((marca, nombre))
    puntos.append((fin, "Registro y sesión PDU" if ok else "Hasta el fallo"))
    intento.fases = [(b[1], round((b[0] - a[0]).total_seconds(), 2)) for a, b in zip(puntos, puntos[1:])]
    return intento


def intentos(lineas: list[str], ahora: datetime) -> list[Intento]:
    """Todos los intentos de registro terminados que hay en las líneas, de antiguo a reciente.

    Un intento sin final que lleva más de 2 minutos abierto se da por fallido «sin respuesta».
    """
    ahora = _sin_zona(ahora)
    terminados: list[Intento] = []
    actual: Intento | None = None

    def apuntar(i: int, ts: datetime, nota: str) -> None:
        ev = _evidencia(lineas, i, ts, nota)
        if ev is not None:
            actual.evidencias.append(ev)

    for ts, mensaje, i in _mensajes(lineas):
        if INICIO in mensaje:
            actual = Intento(inicio=ts)
            apuntar(i, ts, "empieza el registro (Registration Request)")
            continue
        if actual is None:
            continue
        if ACCESO in mensaje and actual.acceso is None:
            actual.acceso = ts
            m = RNTI.search(mensaje)
            actual.rnti = m.group(1).lower() if m else None
            apuntar(i, ts, "acceso aleatorio completado (C-RNTI)")
        elif RRC in mensaje and actual.rrc is None:
            actual.rrc = ts
            apuntar(i, ts, "conexión RRC")
        elif EXITO in mensaje:
            m = IP.search(mensaje)
            actual.ip = m.group(1) if m else None
            apuntar(i, ts, "sesión PDU establecida")
            terminados.append(_cerrar(actual, ts, True, ""))
            actual = None
        else:
            causa = _causa_fallo(mensaje)
            if causa:
                apuntar(i, ts, causa)
                terminados.append(_cerrar(actual, ts, False, causa))
                actual = None
    if actual is not None and (ahora - actual.inicio).total_seconds() > SIN_RESPUESTA_S:
        fin = actual.inicio + timedelta(seconds=SIN_RESPUESTA_S)
        terminados.append(_cerrar(actual, fin, False, "Sin respuesta en 2 minutos"))
    return terminados


def imsi_de_config(ruta: Path) -> str | None:
    """El IMSI del UE, leído de la sección [usim] de ue_zmq.conf (línea `imsi = ...`)."""
    try:
        texto = ruta.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    m = re.search(r"^\s*imsi\s*=\s*(\d{6,15})\s*$", texto, re.MULTILINE)
    return m.group(1) if m else None
