"""Continuo Edge-Cloud del asistente: tres niveles de Ollama, del más potente al básico.

    Cloud  (nivel superior)    NEMOTEL_CLOUD_OLLAMA_URL, _MODELO, _TOKEN, _TIMEOUT, _CTX
    Fog    (nivel intermedio)  NEMOTEL_FOG_OLLAMA_URL, _MODELO, _TOKEN, _TIMEOUT, _CTX
    Edge   (caso base)         NEMOTEL_EDGE_OLLAMA_URL, _MODELO, _TOKEN, _TIMEOUT, _CTX
                               (si no están, las de siempre: NEMOTEL_OLLAMA_*; por defecto, el Ollama local)

Cloud y Fog solo existen si tienen URL; Edge existe siempre. En cada llamada al modelo se usa el primer
nivel disponible en ese orden. «Disponible» = responde, acepta el token y tiene el modelo descargado.

Para no penalizar cada pregunta, la disponibilidad de cada nivel se recuerda durante
NEMOTEL_CONTINUUM_TTL segundos (30 por defecto): un nivel caído se vuelve a probar pasado ese tiempo,
así que cuando Cloud vuelve, se recupera solo. Si el nivel elegido falla al llamarlo (no conecta, tiempo
agotado, token rechazado, modelo inexistente), se marca como caído y la misma llamada se repite en el
siguiente nivel. Si falla cuando ya ha empezado a responder, no se repite (se duplicaría el texto).

Cambiar de nivel en mitad de una conversación no pierde el contexto: la conversación vive en el estado
del agente (LangGraph) y cada llamada envía el historial al nivel que responde. Si ese historial no cabe
en el contexto del nivel (_CTX; por defecto NEMOTEL_ASISTENTE_CTX), se recorta solo lo que se le envía
(ajustar_al_contexto): se conservan los mensajes del operador y se quitan antes las consultas y las
respuestas antiguas del asistente. El historial guardado, y el que ve la interfaz, sigue completo.

Este fichero no depende de LangChain: el modelo de cada nivel lo crea una «fábrica» que se le pasa.
"""

import json

import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import httpx

from .ajustes import AjustesAsistente, url_sin_credenciales

ORDEN = ("cloud", "fog", "edge")
ETIQUETAS = {"cloud": "Cloud", "fog": "Fog", "edge": "Edge"}


@dataclass(frozen=True)
class Nivel:
    nombre: str  # cloud | fog | edge
    url: str
    modelo: str
    token: str | None = field(default=None, repr=False)  # nunca en trazas
    timeout: float = 120.0
    contexto: int = 16384  # tokens de contexto del modelo de este nivel

    @property
    def etiqueta(self) -> str:
        return ETIQUETAS[self.nombre]

    @property
    def cabeceras(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    @property
    def url_visible(self) -> str:
        return url_sin_credenciales(self.url)

    def variable(self, campo: str) -> str:
        """La variable de entorno de un campo (Edge acepta también las NEMOTEL_OLLAMA_* de siempre)."""
        propia = f"NEMOTEL_{self.nombre.upper()}_OLLAMA_{campo}"
        return f"{propia} o NEMOTEL_OLLAMA_{campo}" if self.nombre == "edge" else propia


def _entorno(nivel: str, campo: str) -> str | None:
    return os.getenv(f"NEMOTEL_{nivel.upper()}_OLLAMA_{campo}") or None


def leer_niveles(ajustes: AjustesAsistente) -> list[Nivel]:
    """Los niveles configurados, del más potente al básico."""
    niveles = []
    for nombre in ("cloud", "fog"):
        url = _entorno(nombre, "URL")
        if url:
            niveles.append(
                Nivel(
                    nombre=nombre,
                    url=url.rstrip("/"),
                    modelo=_entorno(nombre, "MODELO") or ajustes.modelo,
                    token=_entorno(nombre, "TOKEN"),
                    timeout=float(_entorno(nombre, "TIMEOUT") or ajustes.ollama_timeout),
                    contexto=int(_entorno(nombre, "CTX") or ajustes.contexto),
                )
            )
    niveles.append(
        Nivel(
            nombre="edge",
            url=(_entorno("edge", "URL") or ajustes.ollama_url).rstrip("/"),
            modelo=_entorno("edge", "MODELO") or ajustes.modelo,
            token=_entorno("edge", "TOKEN") or ajustes.ollama_token,
            timeout=float(_entorno("edge", "TIMEOUT") or ajustes.ollama_timeout),
            contexto=int(_entorno("edge", "CTX") or ajustes.contexto),
        )
    )
    return niveles


# --- Disponibilidad ------------------------------------------------------------------------------


@dataclass
class Sonda:
    disponible: bool
    motivo: str | None
    hasta: float  # hasta cuándo vale (time.monotonic)
    responde: bool = False  # el servidor contesta, aunque falte el modelo o rechace el token


class Disponibilidad:
    """Sabe qué niveles están disponibles, y lo recuerda `ttl` segundos."""

    def __init__(self, ttl: float = 30.0, timeout_sondeo: float = 2.0, reloj=time.monotonic):
        self._ttl = ttl
        self._timeout = timeout_sondeo
        self._reloj = reloj
        self._sondas: dict[str, Sonda] = {}

    async def sondear(self, nivel: Nivel) -> tuple[bool, str | None, bool]:
        """Pregunta al Ollama del nivel si responde y tiene el modelo (GET /api/tags).
        Devuelve (disponible, motivo si no lo está, si el servidor responde)."""
        try:
            async with httpx.AsyncClient(timeout=self._timeout, headers=nivel.cabeceras) as cliente:
                respuesta = await cliente.get(f"{nivel.url}/api/tags")
        except (httpx.HTTPError, OSError):
            return False, f"no se puede conectar con {nivel.url_visible} (¿está en marcha «ollama serve»?)", False
        if respuesta.status_code in (401, 403):
            return (
                False,
                f"{nivel.url_visible} rechaza la autenticación (HTTP {respuesta.status_code}): "
                f"revisa {nivel.variable('TOKEN')}",
                True,
            )
        if respuesta.status_code >= 400:
            return False, f"{nivel.url_visible} responde HTTP {respuesta.status_code}", True
        try:
            nombres = {m.get("name", "") for m in respuesta.json().get("models", [])}
        except (ValueError, AttributeError):
            return False, f"{nivel.url_visible} no responde como un Ollama", True
        buscado = nivel.modelo if ":" in nivel.modelo else f"{nivel.modelo}:latest"
        if buscado not in nombres:
            return False, f"no tiene el modelo «{nivel.modelo}»: descárgalo con «ollama pull {nivel.modelo}»", True
        return True, None, True

    async def estado(self, nivel: Nivel, forzar: bool = False) -> tuple[bool, str | None]:
        sonda = self._sondas.get(nivel.nombre)
        if forzar or sonda is None or self._reloj() >= sonda.hasta:
            disponible, motivo, responde = await self.sondear(nivel)
            sonda = Sonda(disponible, motivo, self._reloj() + self._ttl, responde)
            self._sondas[nivel.nombre] = sonda
        return sonda.disponible, sonda.motivo

    def ultima(self, nivel: Nivel) -> Sonda | None:
        return self._sondas.get(nivel.nombre)

    def marcar_caido(self, nivel: Nivel, motivo: str) -> None:
        self._sondas[nivel.nombre] = Sonda(False, motivo, self._reloj() + self._ttl)


# --- Ajuste al contexto de cada nivel -------------------------------------------------------------

AUTOR_INTERNO = "nemotel"  # nombre de los avisos del sistema al modelo (agente.py): no son del operador
CARACTERES_POR_TOKEN = 3.0  # estimación prudente para español y JSON (los tokenizadores dan ~3,5-4)
RESERVA_RESPUESTA = 1024  # tokens que se dejan libres para que el modelo responda
MAX_MENSAJE_ANTIGUO = 300  # caracteres a los que se acorta un mensaje antiguo del operador si hace falta

NOTA_RECORTE = (
    "\n\n(Nota: esta conversación no cabe entera en tu contexto y se te envía recortada: {detalle}. "
    "Si necesitas un dato anterior, vuelve a consultarlo.)"
)


@dataclass
class Recorte:
    """Qué se ha quitado de lo que se envía a un nivel para que quepa en su contexto."""

    asistente: int = 0  # mensajes del asistente omitidos (respuestas y consultas a herramientas)
    operador_acortados: int = 0  # mensajes antiguos del operador acortados
    operador_omitidos: int = 0  # mensajes antiguos del operador omitidos (último recurso)

    @property
    def total(self) -> int:
        return self.asistente + self.operador_acortados + self.operador_omitidos

    def describir(self) -> str:
        partes = []
        if self.asistente:
            partes.append(f"sin {self.asistente} mensajes antiguos del asistente")
        if self.operador_acortados:
            partes.append(f"con {self.operador_acortados} mensajes antiguos del operador acortados")
        if self.operador_omitidos:
            partes.append(f"sin {self.operador_omitidos} mensajes antiguos del operador")
        if not self.operador_acortados and not self.operador_omitidos:
            partes.append("con todos los mensajes del operador")
        return ", ".join(partes)


def tokens_aprox(texto: str) -> int:
    return int(len(texto) / CARACTERES_POR_TOKEN) + 1


def _texto(m) -> str:
    contenido = getattr(m, "content", "")
    return contenido if isinstance(contenido, str) else json.dumps(contenido, ensure_ascii=False, default=str)


def _tokens(m) -> int:
    llamadas = getattr(m, "tool_calls", None) or []
    return tokens_aprox(_texto(m)) + (tokens_aprox(json.dumps(llamadas, ensure_ascii=False, default=str)) if llamadas else 0) + 4


def _es_del_operador(m) -> bool:
    return getattr(m, "type", None) == "human" and getattr(m, "name", None) != AUTOR_INTERNO


def _es_consulta(m) -> bool:
    """Un mensaje del asistente que pide herramientas (su resultado llega aparte, con type «tool»)."""
    return m.type == "ai" and bool(getattr(m, "tool_calls", None))


def _partir(mensajes: list) -> tuple[list, list, list]:
    """(sistema, anteriores, actuales): el prompt de sistema, lo anterior a la pregunta actual y la
    pregunta actual con sus consultas, que nunca se recortan."""
    sistema = [mensajes[0]] if mensajes[0].type == "system" else []
    resto = mensajes[len(sistema) :]
    inicio = max((i for i, m in enumerate(resto) if _es_del_operador(m)), default=0)
    return sistema, list(resto[:inicio]), list(resto[inicio:])


class _Recortador:
    """Quita de los mensajes anteriores, paso a paso, hasta que la petición cabe en el presupuesto."""

    def __init__(self, anteriores: list, fijo: int, presupuesto: int):
        self.anteriores = anteriores
        self.fijo = fijo  # tokens que no se tocan: sistema, pregunta actual y nota del recorte
        self.presupuesto = presupuesto
        self.recorte = Recorte()

    def cabe(self) -> bool:
        return self.fijo + sum(_tokens(m) for m in self.anteriores) <= self.presupuesto

    def quitar_consultas(self) -> None:
        """1. Las consultas antiguas a herramientas: la llamada y su resultado, juntos."""
        if self.cabe():
            return
        self.recorte.asistente += sum(1 for m in self.anteriores if _es_consulta(m))
        self.anteriores = [m for m in self.anteriores if m.type != "tool" and not _es_consulta(m)]

    def quitar_respuestas(self) -> None:
        """2. Las respuestas antiguas del asistente (y avisos internos), de la más antigua a la más reciente."""
        while not self.cabe():
            i = next((i for i, m in enumerate(self.anteriores) if not _es_del_operador(m)), None)
            if i is None:
                return
            self.recorte.asistente += self.anteriores[i].type == "ai"
            del self.anteriores[i]

    def acortar_operador(self) -> None:
        """3. Los mensajes antiguos del operador largos se acortan, empezando por el más largo."""
        for m in sorted(self.anteriores, key=lambda m: -len(_texto(m))):
            if self.cabe() or len(_texto(m)) <= MAX_MENSAJE_ANTIGUO:
                return
            acortado = m.model_copy(update={"content": _texto(m)[:MAX_MENSAJE_ANTIGUO] + "…"})
            self.anteriores[self.anteriores.index(m)] = acortado
            self.recorte.operador_acortados += 1

    def quitar_operador(self) -> None:
        """4. Último recurso: los mensajes más antiguos del operador."""
        while not self.cabe() and self.anteriores:
            del self.anteriores[0]
            self.recorte.operador_omitidos += 1


def _con_nota(sistema: list, recorte: Recorte) -> list:
    """El prompt de sistema con la nota que avisa al modelo de que la conversación va recortada."""
    if not sistema:
        return sistema
    nota = NOTA_RECORTE.format(detalle=recorte.describir())
    return [sistema[0].model_copy(update={"content": _texto(sistema[0]) + nota})]


def ajustar_al_contexto(
    mensajes: list, contexto: int, extra: int = 0, reserva: int = RESERVA_RESPUESTA
) -> tuple[list, Recorte]:
    """Lo que se envía a un nivel, recortado para que quepa en su contexto, y qué se ha quitado
    (Recorte). Nunca se tocan el prompt de sistema ni la pregunta actual
    (con sus consultas). De lo anterior se quita, por orden, hasta que quepa:
      1. las consultas antiguas a herramientas (la llamada y su resultado, juntos);
      2. las respuestas antiguas del asistente, de la más antigua a la más reciente;
      3. el texto de los mensajes antiguos del operador más largos (se acortan);
      4. como último recurso, los mensajes más antiguos del operador.
    `extra` son tokens que ocupan otras cosas de la petición (p. ej. la definición de las herramientas)."""
    if not mensajes or any(not hasattr(m, "type") for m in mensajes):
        return mensajes, Recorte()  # no son mensajes de chat: no se sabe recortarlos
    presupuesto = contexto - reserva - extra
    if sum(_tokens(m) for m in mensajes) <= presupuesto:
        return mensajes, Recorte()

    sistema, anteriores, actuales = _partir(mensajes)
    fijo = sum(_tokens(m) for m in sistema + actuales) + tokens_aprox(NOTA_RECORTE)
    r = _Recortador(anteriores, fijo, presupuesto)
    for paso in (r.quitar_consultas, r.quitar_respuestas, r.acortar_operador, r.quitar_operador):
        paso()
    return _con_nota(sistema, r.recorte) + r.anteriores + actuales, r.recorte


# --- Modelo que recorre los niveles ----------------------------------------------------------


class SinNiveles(Exception):
    """Ningún nivel del continuo está disponible."""


def es_fallo_del_nivel(error: Exception) -> bool:
    """¿Es un fallo del servidor del nivel (y tiene sentido probar el siguiente)? Un error en los datos
    de la petición no lo es: fallaría igual en cualquier nivel."""
    if isinstance(error, (httpx.TransportError, ConnectionError, TimeoutError, OSError)):
        return True
    estado_http = getattr(error, "status_code", None)
    if estado_http in (401, 403, 404, 408, 429) or (isinstance(estado_http, int) and estado_http >= 500):
        return True
    texto = str(error).lower()
    return any(p in texto for p in ("connect", "refused", "timed out", "unauthorized", "not found"))


class ModeloContinuo:
    """Se usa como un modelo de chat de LangChain (bind_tools, ainvoke), pero en cada llamada elige
    el nivel más potente disponible y, si falla, pasa al siguiente.

    `fabrica(nivel, **opciones)` crea el modelo de un nivel (ChatOllama, o uno falso en las pruebas).
    """

    def __init__(
        self,
        niveles: list[Nivel],
        fabrica: Callable,
        disponibilidad: Disponibilidad,
        opciones: dict | None = None,
        herramientas: list | None = None,
    ):
        self.niveles = niveles
        self._fabrica = fabrica
        self.disponibilidad = disponibilidad
        self._opciones = opciones or {}
        self._herramientas = herramientas
        self._modelos: dict[str, object] = {}
        # Lo que ocupa la definición de las herramientas en cada petición (cuenta para el contexto)
        self._tokens_herramientas = (
            tokens_aprox(json.dumps(herramientas, ensure_ascii=False, default=str)) if herramientas else 0
        )

    def bind_tools(self, herramientas: list) -> "ModeloContinuo":
        return ModeloContinuo(self.niveles, self._fabrica, self.disponibilidad, self._opciones, herramientas)

    def con_opciones(self, **opciones) -> "ModeloContinuo":
        """El mismo continuo con otras opciones de llamada (p. ej. respuestas cortas para el filtro)."""
        return ModeloContinuo(
            self.niveles, self._fabrica, self.disponibilidad, {**self._opciones, **opciones}, self._herramientas
        )

    def _modelo(self, nivel: Nivel):
        if nivel.nombre not in self._modelos:
            modelo = self._fabrica(nivel, **self._opciones)
            self._modelos[nivel.nombre] = modelo.bind_tools(self._herramientas) if self._herramientas else modelo
        return self._modelos[nivel.nombre]

    async def ainvoke(self, mensajes, *args, **kwargs):
        motivos = []
        for nivel in self.niveles:
            disponible, motivo = await self.disponibilidad.estado(nivel)
            if not disponible:
                motivos.append(f"{nivel.etiqueta}: {motivo}")
                continue
            enviados, recortados = ajustar_al_contexto(mensajes, nivel.contexto, self._tokens_herramientas)
            try:
                respuesta = await self._modelo(nivel).ainvoke(enviados, *args, **kwargs)
            except Exception as error:
                if not es_fallo_del_nivel(error):
                    raise
                motivo = str(error) or type(error).__name__
                self.disponibilidad.marcar_caido(nivel, motivo)
                motivos.append(f"{nivel.etiqueta}: {motivo}")
                continue
            # Qué nivel ha respondido: lo enseña la interfaz («Asistente · Fog»)
            metadatos = getattr(respuesta, "response_metadata", None)
            if isinstance(metadatos, dict):
                metadatos["nivel"] = nivel.nombre
                metadatos["nivel_modelo"] = nivel.modelo
                metadatos["nivel_contexto"] = nivel.contexto
                metadatos["recortados"] = recortados.total
                metadatos["recorte"] = recortados.describir() if recortados.total else None
            return respuesta
        raise SinNiveles("Ningún nivel del continuo Edge-Cloud está disponible. " + "; ".join(motivos))
