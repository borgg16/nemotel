"""Evidencias: de dónde sale cada dato que enseña NEMOTEL. Común a todos los módulos.

Una evidencia apunta al origen exacto de un evento, para poder comprobarlo con un clic:

  - log:     una línea de un fichero (ruta + número de línea + marca de tiempo + el texto de la línea);
  - metrica: una muestra del WebSocket de métricas del gNB (marca de tiempo + la muestra tal cual);
  - orden:   una orden ejecutada en el laboratorio y lo que respondió.

Se guarda el texto en el momento en que se observa, así que la evidencia sigue valiendo aunque el log
se sobrescriba o se archive después. Con `ruta` y `linea` se puede leer además el contexto
(`fragmento`), que la API sirve en /api/logs/fragmento solo para ficheros del laboratorio.
"""

import gzip
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

TipoEvidencia = Literal["log", "metrica", "orden"]
MAX_TEXTO = 4000  # caracteres que se guardan como mucho (una muestra o la salida de una orden)
MAX_LINEA = 2000


class Evidencia(BaseModel):
    tipo: TipoEvidencia
    fuente: str | None = None        # id de la fuente en Logs (gnb, ue.ue1, gnb.consola…) o «gnb.ws»
    ruta: str | None = None          # fichero, si es un log
    linea: int | None = None         # número de línea (desde 1)
    ts: datetime | None = None       # cuándo ocurrió (la marca de la línea o de la muestra)
    texto: str | None = None         # la línea, la muestra (JSON) o la salida de la orden
    orden: str | None = None         # solo tipo «orden»
    nota: str | None = None          # qué demuestra («primer Registration Request», «subida > 5× la base»…)

    @classmethod
    def de_log(cls, ruta: str | Path, linea: int, texto: str, *, ts: datetime | None = None,
               fuente: str | None = None, nota: str | None = None) -> "Evidencia":
        return cls(tipo="log", ruta=str(ruta), linea=linea, texto=texto[:MAX_LINEA], ts=ts, fuente=fuente, nota=nota)

    @classmethod
    def de_orden(cls, orden: str, salida: str, *, ts: datetime | None = None, nota: str | None = None) -> "Evidencia":
        return cls(tipo="orden", orden=orden, texto=salida[-MAX_TEXTO:], ts=ts, nota=nota)

    @classmethod
    def de_metrica(cls, muestra: str, *, ts: datetime | None = None, fuente: str = "gnb.ws", nota: str | None = None) -> "Evidencia":
        return cls(tipo="metrica", fuente=fuente, texto=muestra[:MAX_TEXTO], ts=ts, nota=nota)


class LineaNumerada(BaseModel):
    n: int
    texto: str


class Fragmento(BaseModel):
    """Unas líneas alrededor de la línea de una evidencia."""

    ruta: str
    linea: int
    lineas: list[LineaNumerada] = Field(default_factory=list)
    encontrada: bool                 # False si el fichero tiene menos líneas (se sobrescribió o se archivó)


def fragmento(ruta: Path, linea: int, antes: int = 5, despues: int = 5) -> Fragmento:
    """Las líneas [linea-antes, linea+despues] de un fichero, comprimido (.gz) o no.

    Lee de principio a fin hasta la última línea pedida (sin cargar el fichero entero en memoria).
    Lanza OSError si no se puede abrir.
    """
    linea = max(1, linea)
    desde, hasta = max(1, linea - antes), linea + despues
    abrir = gzip.open if ruta.suffix == ".gz" else open
    lineas: list[LineaNumerada] = []
    with abrir(ruta, "rb") as f:
        for n, crudo in enumerate(f, start=1):
            if n < desde:
                continue
            if n > hasta:
                break
            lineas.append(LineaNumerada(n=n, texto=crudo.decode("utf-8", "replace").rstrip("\r\n")[:MAX_LINEA]))
    return Fragmento(ruta=str(ruta), linea=linea, lineas=lineas, encontrada=any(x.n == linea for x in lineas))


def dentro_de(ruta: Path, raices: list[Path]) -> bool:
    """¿Está la ruta (ya resuelta, sin enlaces) dentro de alguna de las carpetas o es uno de los ficheros?

    Un enlace simbólico nunca vale, ni como ruta pedida ni como raíz de tipo fichero: si el log está en /tmp
    (p. ej. /tmp/gnb.log), otro usuario del equipo podría dejar ahí un enlace a /etc/shadow o al token, y
    resolverlo antes de comparar lo daría por bueno.
    """
    try:
        if ruta.is_symlink():
            return False
        real = ruta.resolve(strict=True)
    except OSError:
        return False
    for raiz in raices:
        try:
            if raiz.is_symlink() and not raiz.is_dir():
                continue
            r = raiz.resolve()
        except OSError:
            continue
        if real == r or (r.is_dir() and real.is_relative_to(r)):
            return True
    return False
