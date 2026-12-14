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

from ....core.config_lab import leer_ue_conf
from ....core.evidencia import Evidencia

LINEA = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?)\s+\[[^\]]*\]\s*(?:\[[A-Z]\]\s*)?(.*)$")
RNTI = re.compile(r"c-rnti=(0x[0-9a-fA-F]+)")
IP = re.compile(r"IP:\s*(\d+\.\d+\.\d+\.\d+)")

INICIO = "Sending Registration Request"
ACCESO = "Random Access Complete"
RRC = "RRC Connected"
EXITO = "PDU Session Establishment successful"
FALLOS = {
    "Completed with failure": "El UE no encontró la celda (Cell Selection - Completed with failure)",
    "Could not finish setup request": "No se completó el establecimiento de la conexión",
    "Registration Reject": "El core rechazó el registro (Registration Reject)",
    "Authentication Reject": "El core rechazó la autenticación (Authentication Reject)",
}
SIN_RESPUESTA_S = 120  # un intento sin final pasado este tiempo cuenta como fallido
MAX_EVIDENCIAS = 10    # líneas que se guardan como evidencia de un recuento (las más recientes)
CABECERA_BYTES = 524_288  # primeros 512 KB donde queda el registro inicial cuando el log supera 2 MB


@dataclass(frozen=True)
class Recuento:
    intentos: int
    exitos: int
    fallos: int
    evidencias_intentos: list[Evidencia] = field(default_factory=list)
    evidencias_fallos: list[Evidencia] = field(default_factory=list)


class Lineas(list):
    """Las líneas leídas de un log, con el fichero y el número de línea de la primera (para las evidencias)."""

    def __init__(self, lineas=(), ruta: Path | None = None, primera: int = 1):
        super().__init__(lineas)
        self.ruta = ruta
        self.primera = primera

    def numero(self, indice: int) -> int:
        return self.primera + indice


@dataclass
class Intento:
    """Un intento de registro completo, con la duración de cada fase."""

    inicio: datetime
    ok: bool = False
    causa: str = ""
    rnti: str | None = None
    ip: str | None = None
    fin: datetime | None = None
    acceso: datetime | None = None
    rrc: datetime | None = None
    fases: list[tuple[str, float]] = field(default_factory=list)
    evidencias: list[Evidencia] = field(default_factory=list)


_contados: dict[tuple, tuple[int, int]] = {}
_cabeceras: dict[tuple, Lineas] = {}
_cerrojo = threading.Lock()


def _lineas_antes(f, ruta: Path, inodo: int, hasta: int) -> int:
    """Cuántos saltos de línea hay en los primeros `hasta` bytes (incremental si el fichero solo crece)."""
    clave = (str(ruta), inodo)
    with _cerrojo:
        desde, cuenta = _contados.get(clave, (0, 0))
    if desde > hasta:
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
    """Las últimas líneas completas del fichero, con el número de línea de la primera."""
    try:
        with open(ruta, "rb") as f:
            st = os.fstat(f.fileno())
            inicio = max(0, st.st_size - max_bytes)
            antes = _lineas_antes(f, ruta, st.st_ino, inicio) if inicio else 0
            cortada = False
            if inicio:
                f.seek(inicio - 1)
                cortada = f.read(1) != b"\n"
            f.seek(inicio)
            datos = f.read()
    except OSError:
        return Lineas(ruta=Path(ruta))
    if cortada:
        corte = datos.find(b"\n")
        datos = datos[corte + 1:] if corte >= 0 else b""
        antes += 1
    return Lineas(datos.decode("utf-8", "replace").splitlines(), ruta=Path(ruta), primera=antes + 1)


def leer_cabecera(ruta: Path, max_bytes: int = CABECERA_BYTES) -> Lineas:
    """Primeras líneas completas de `ue.log` (cacheadas por inodo) para no perder el C-RNTI ni la IP inicial."""
    try:
        with open(ruta, "rb") as f:
            st = os.fstat(f.fileno())
            tope = min(st.st_size, max_bytes)
            clave = (str(ruta), st.st_ino, tope)
            with _cerrojo:
                if clave in _cabeceras:
                    return _cabeceras[clave]
            datos = f.read(tope)
            if tope < st.st_size:
                ultimo_nl = datos.rfind(b"\n")
                datos = datos[:ultimo_nl] if ultimo_nl >= 0 else b""
    except OSError:
        return Lineas(ruta=Path(ruta))
    resultado = Lineas(datos.decode("utf-8", "replace").splitlines(), ruta=Path(ruta), primera=1)
    with _cerrojo:
        if len(_cabeceras) > 16:
            _cabeceras.clear()
        _cabeceras[clave] = resultado
    return resultado


def ultimo_rnti(lineas: list[str]) -> str | None:
    """El C-RNTI del último acceso aleatorio presente en `lineas`."""
    for linea in reversed(lineas):
        if m := RNTI.search(linea):
            return m.group(1).lower()
    return None


def _evidencia(lineas, indice: int, ts: datetime, nota: str, fuente: str = "ue.ue1") -> Evidencia | None:
    ruta = getattr(lineas, "ruta", None)
    if ruta is None:
        return None
    return Evidencia.de_log(
        ruta, lineas.numero(indice), lineas[indice], ts=ts.replace(tzinfo=timezone.utc), fuente=fuente, nota=nota
    )


def _sin_zona(ahora: datetime) -> datetime:
    return ahora.astimezone(timezone.utc).replace(tzinfo=None) if ahora.tzinfo else ahora


def _mensajes(lineas: list[str]):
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


def contar(
    lineas: list[str], ahora: datetime, ventana: timedelta = timedelta(minutes=1), *, fuente: str = "ue.ue1"
) -> Recuento:
    """Cuenta intentos, éxitos y fallos de registro ocurridos en la ventana que termina en `ahora`."""
    ahora = _sin_zona(ahora)
    desde = ahora - ventana
    intentos_n = exitos = fallos = 0
    ev_intentos: list[Evidencia] = []
    ev_fallos: list[Evidencia] = []
    for ts, mensaje, i in _mensajes(lineas):
        if not desde < ts <= ahora:
            continue
        if INICIO in mensaje:
            intentos_n += 1
            ev_intentos.append(_evidencia(lineas, i, ts, "intento de registro", fuente))
        elif EXITO in mensaje:
            exitos += 1
        elif causa := _causa_fallo(mensaje):
            fallos += 1
            ev_fallos.append(_evidencia(lineas, i, ts, causa, fuente))
    return Recuento(
        intentos=intentos_n,
        exitos=exitos,
        fallos=fallos,
        evidencias_intentos=[e for e in ev_intentos if e][-MAX_EVIDENCIAS:],
        evidencias_fallos=[e for e in ev_fallos if e][-MAX_EVIDENCIAS:],
    )


def _cerrar(intento: Intento, fin: datetime, ok: bool, causa: str) -> Intento:
    intento.ok, intento.causa, intento.fin = ok, causa, fin
    puntos = [(intento.inicio, "")]
    for nombre, marca in (("Búsqueda y acceso aleatorio", intento.acceso), ("Conexión RRC", intento.rrc)):
        if marca is not None:
            puntos.append((marca, nombre))
    puntos.append((fin, "Registro y sesión PDU" if ok else "Hasta el fallo"))
    intento.fases = [(b[1], round((b[0] - a[0]).total_seconds(), 2)) for a, b in zip(puntos, puntos[1:])]
    return intento


def _apuntar_evidencia(intento: Intento, lineas, i: int, ts: datetime, nota: str, fuente: str) -> None:
    if ev := _evidencia(lineas, i, ts, nota, fuente):
        intento.evidencias.append(ev)


def _avanzar_intento(
    actual: Intento, ts: datetime, mensaje: str, i: int, lineas, fuente: str
) -> tuple[Intento | None, Intento | None]:
    """Actualiza el intento en curso con una línea; devuelve (intento_abierto, intento_cerrado)."""
    if ACCESO in mensaje and actual.acceso is None:
        actual.acceso = ts
        actual.rnti = m.group(1).lower() if (m := RNTI.search(mensaje)) else None
        _apuntar_evidencia(actual, lineas, i, ts, "acceso aleatorio completado (C-RNTI)", fuente)
        return actual, None
    if RRC in mensaje and actual.rrc is None:
        actual.rrc = ts
        _apuntar_evidencia(actual, lineas, i, ts, "conexión RRC", fuente)
        return actual, None
    if EXITO in mensaje:
        actual.ip = m.group(1) if (m := IP.search(mensaje)) else None
        _apuntar_evidencia(actual, lineas, i, ts, "sesión PDU establecida", fuente)
        return None, _cerrar(actual, ts, True, "")
    if causa := _causa_fallo(mensaje):
        _apuntar_evidencia(actual, lineas, i, ts, causa, fuente)
        return None, _cerrar(actual, ts, False, causa)
    return actual, None


def intentos(lineas: list[str], ahora: datetime, *, fuente: str = "ue.ue1") -> list[Intento]:
    """Todos los intentos de registro terminados que hay en las líneas, de antiguo a reciente."""
    ahora = _sin_zona(ahora)
    terminados: list[Intento] = []
    actual: Intento | None = None

    for ts, mensaje, i in _mensajes(lineas):
        if INICIO in mensaje:
            actual = Intento(inicio=ts)
            _apuntar_evidencia(actual, lineas, i, ts, "empieza el registro (Registration Request)", fuente)
            continue
        if actual is None:
            continue
        actual, cerrado = _avanzar_intento(actual, ts, mensaje, i, lineas, fuente)
        if cerrado is not None:
            terminados.append(cerrado)

    if actual is not None and (ahora - actual.inicio).total_seconds() > SIN_RESPUESTA_S:
        fin = actual.inicio + timedelta(seconds=SIN_RESPUESTA_S)
        terminados.append(_cerrar(actual, fin, False, "Sin respuesta en 2 minutos"))
    return terminados


def imsi_de_config(ruta: Path) -> str | None:
    """El IMSI del UE, leído de ue_zmq.conf."""
    datos = leer_ue_conf(ruta)
    return datos.imsi if datos else None
