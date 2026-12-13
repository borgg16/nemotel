"""Continuo Edge-Cloud del asistente: tres niveles de Ollama, del más potente al básico.

    Cloud   NEMOTEL_CLOUD_OLLAMA_URL, _MODELO, _TOKEN, _TIMEOUT, _CTX, _API, _PERFIL, _RAZONAR
    Fog     NEMOTEL_FOG_OLLAMA_URL, _MODELO, _TOKEN, _TIMEOUT, _CTX, _API, _PERFIL, _RAZONAR
    Edge    NEMOTEL_EDGE_OLLAMA_URL, _MODELO, _TOKEN, _TIMEOUT, _CTX, _API, _PERFIL, _RAZONAR
            (también valen las de antes del continuo, NEMOTEL_OLLAMA_*; lo normal es el Ollama local)

_API es «ollama» (por defecto) u «openai» para servidores con la API compatible con OpenAI
(/v1/models y /v1/chat/completions: llama-swap, llama.cpp, vLLM…).

_PERFIL es «avanzado» (por defecto en Cloud y Fog) o «basico» (por defecto en Edge): un nivel básico no
recibe las herramientas avanzadas (p. ej. el informe de turno). _RAZONAR (1/0) activa el razonamiento
del modelo de ese nivel; por defecto, NEMOTEL_ASISTENTE_RAZONAR.

Se configuran en nemotel.env (plantilla: nemotel.env.example). Cada nivel existe solo si tiene URL, y
cualquiera puede faltar. El orden es siempre Cloud → Fog → Edge entre los que existan: el primero es el
nivel superior y el último, el inferior (con uno solo, son el mismo). En cada llamada al modelo se usa el
primer nivel disponible. «Disponible» = responde, acepta el token y tiene el modelo descargado.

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

import asyncio
import json
import logging
import re

import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import urlsplit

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
    api: str = "ollama"  # ollama | openai (llama-swap, llama.cpp, vLLM… con /v1/chat/completions)
    keep_alive: str | int | None = None  # cuánto mantiene Ollama el modelo en memoria (None: su valor, 5 min)
    perfil: str = "basico"  # basico | avanzado: qué herramientas recibe (ver herramientas.py)
    razonar: bool = False  # el modelo razona antes de responder (más lento, mejor en tareas largas)

    @property
    def etiqueta(self) -> str:
        return ETIQUETAS[self.nombre]

    @property
    def cabeceras(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    @property
    def url_visible(self) -> str:
        return url_sin_credenciales(self.url)

    @property
    def url_v1(self) -> str:
        """La base de la API compatible con OpenAI (acepta la URL con o sin /v1)."""
        return self.url if self.url.endswith("/v1") else f"{self.url}/v1"

    def variable(self, campo: str) -> str:
        """La variable de entorno de un campo (Edge acepta también las NEMOTEL_OLLAMA_* de siempre)."""
        propia = f"NEMOTEL_{self.nombre.upper()}_OLLAMA_{campo}"
        return f"{propia} o NEMOTEL_OLLAMA_{campo}" if self.nombre == "edge" else propia


def _entorno(nivel: str, campo: str) -> str | None:
    return os.getenv(f"NEMOTEL_{nivel.upper()}_OLLAMA_{campo}") or None


def _entorno_edge(campo: str) -> str | None:
    """Edge acepta también las variables de antes del continuo (NEMOTEL_OLLAMA_*)."""
    return _entorno("edge", campo) or os.getenv(f"NEMOTEL_OLLAMA_{campo}") or None


def leer_niveles(ajustes: AjustesAsistente) -> list[Nivel]:
    """Los niveles configurados, del superior al inferior (Cloud → Fog → Edge).

    Cada nivel existe solo si tiene URL; cualquiera puede faltar. Sin ninguno, el asistente no está
    disponible (y /estado explica cómo configurarlo: nemotel.env, plantilla en nemotel.env.example)."""
    niveles = []
    for nombre in ORDEN:
        leer = _entorno_edge if nombre == "edge" else (lambda campo, n=nombre: _entorno(n, campo))
        url = leer("URL")
        if not url:
            continue
        niveles.append(
            Nivel(
                nombre=nombre,
                url=url.rstrip("/"),
                modelo=leer("MODELO") or ajustes.modelo,
                token=leer("TOKEN"),
                timeout=float(leer("TIMEOUT") or ajustes.ollama_timeout),
                contexto=int(leer("CTX") or ajustes.contexto),
                api=_api(nombre, leer("API")),
                keep_alive=_keep_alive(leer("KEEP_ALIVE")) if nombre == "edge" else None,
                perfil=_perfil(nombre, leer("PERFIL")),
                razonar=(leer("RAZONAR") == "1") if leer("RAZONAR") is not None else ajustes.razonar,
            )
        )
    return niveles


PERFILES = ("basico", "avanzado")  # de menos a más capaz
PERFIL_POR_DEFECTO = {"cloud": "avanzado", "fog": "avanzado", "edge": "basico"}


def _perfil(nivel: str, valor: str | None) -> str:
    perfil = (valor or PERFIL_POR_DEFECTO[nivel]).strip().lower().replace("á", "a")
    if perfil not in PERFILES:
        raise ValueError(f"NEMOTEL_{nivel.upper()}_OLLAMA_PERFIL debe ser «basico» o «avanzado», no «{valor}»")
    return perfil


def _keep_alive(valor: str | None) -> str | int:
    """Edge (normalmente local) se mantiene en memoria para estar listo cuando caigan los niveles
    superiores: por defecto -1, sin límite. Acepta lo mismo que Ollama: segundos o «30m», «2h»…"""
    valor = (valor or "-1").strip()
    return int(valor) if re.fullmatch(r"-?\d+", valor) else valor


APIS = ("ollama", "openai")


def _api(nivel: str, valor: str | None) -> str:
    api = (valor or "ollama").strip().lower()
    if api not in APIS:
        raise ValueError(f"NEMOTEL_{nivel.upper()}_OLLAMA_API debe ser «ollama» u «openai», no «{valor}»")
    return api


def superior_e_inferior(niveles: list[Nivel]) -> tuple[Nivel | None, Nivel | None]:
    """El nivel superior (el primero que se intenta) y el inferior (el último recurso). Con un solo nivel
    son el mismo; sin ninguno, (None, None)."""
    return (niveles[0], niveles[-1]) if niveles else (None, None)


SIN_NIVELES = (
    "No hay ningún nivel del continuo configurado. Define al menos uno en nemotel.env "
    "(plantilla: nemotel.env.example), p. ej. el Ollama local: NEMOTEL_EDGE_OLLAMA_URL=http://127.0.0.1:11434."
)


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
        """Pregunta al servidor del nivel si responde y tiene el modelo: GET /api/tags (Ollama) o
        GET /v1/models (API compatible con OpenAI). Devuelve (disponible, motivo si no lo está, si el
        servidor responde)."""
        ruta = f"{nivel.url_v1}/models" if nivel.api == "openai" else f"{nivel.url}/api/tags"
        try:
            async with httpx.AsyncClient(timeout=self._timeout, headers=nivel.cabeceras) as cliente:
                respuesta = await cliente.get(ruta)
                otra_api = None
                if nivel.api == "ollama" and respuesta.status_code == 404:
                    # ¿Es un servidor compatible con OpenAI (llama-swap, llama.cpp, vLLM…)?
                    otra_api = await cliente.get(f"{nivel.url_v1}/models")
        except (httpx.HTTPError, OSError):
            pista = "¿está en marcha «ollama serve»?" if nivel.api == "ollama" else "¿está en marcha el servidor?"
            return False, f"no se puede conectar con {nivel.url_visible} ({pista})", False
        if respuesta.status_code in (401, 403):
            return (
                False,
                f"{nivel.url_visible} rechaza la autenticación (HTTP {respuesta.status_code}): "
                f"revisa {nivel.variable('TOKEN')}",
                True,
            )
        if otra_api is not None and otra_api.status_code == 200:
            return (
                False,
                f"{nivel.url_visible} no es un Ollama sino un servidor compatible con OpenAI: "
                f"pon {nivel.variable('API')}=openai",
                True,
            )
        if respuesta.status_code >= 400:
            return False, f"{nivel.url_visible} responde HTTP {respuesta.status_code}", True
        try:
            if nivel.api == "openai":
                nombres = {m.get("id", "") for m in respuesta.json().get("data", [])}
            else:
                nombres = {m.get("name", "") for m in respuesta.json().get("models", [])}
        except (ValueError, AttributeError):
            return False, f"{nivel.url_visible} no responde como se esperaba (API {nivel.api})", True
        if nivel.api == "openai":
            if nivel.modelo not in nombres:
                disponibles = ", ".join(sorted(nombres)) or "ninguno"
                return False, f"no tiene el modelo «{nivel.modelo}» (tiene: {disponibles})", True
            return True, None, True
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
    Las herramientas pueden ser una lista (todas para todos) o un diccionario por perfil: así un nivel
    básico (Edge) no ve las herramientas avanzadas. `notas` añade al prompt de sistema un texto según
    el perfil del nivel que responde (p. ej. qué no puede hacer un nivel básico).
    """

    def __init__(
        self,
        niveles: list[Nivel],
        fabrica: Callable,
        disponibilidad: Disponibilidad,
        opciones: dict | None = None,
        herramientas: list | dict | None = None,
        notas: dict | None = None,
    ):
        self.niveles = niveles
        self._fabrica = fabrica
        self.disponibilidad = disponibilidad
        self._opciones = opciones or {}
        self._herramientas = herramientas
        self._notas = notas or {}
        self._modelos: dict[str, object] = {}

    def bind_tools(self, herramientas: list | dict, notas: dict | None = None) -> "ModeloContinuo":
        return ModeloContinuo(self.niveles, self._fabrica, self.disponibilidad, self._opciones, herramientas, notas)

    def con_opciones(self, **opciones) -> "ModeloContinuo":
        """El mismo continuo con otras opciones de llamada (p. ej. respuestas cortas para el filtro)."""
        return ModeloContinuo(
            self.niveles,
            self._fabrica,
            self.disponibilidad,
            {**self._opciones, **opciones},
            self._herramientas,
            self._notas,
        )

    def herramientas_de(self, nivel: Nivel) -> list | None:
        if isinstance(self._herramientas, dict):
            return self._herramientas.get(nivel.perfil) or None
        return self._herramientas

    def _modelo(self, nivel: Nivel):
        if nivel.nombre not in self._modelos:
            modelo = self._fabrica(nivel, **self._opciones)
            herramientas = self.herramientas_de(nivel)
            self._modelos[nivel.nombre] = modelo.bind_tools(herramientas) if herramientas else modelo
        return self._modelos[nivel.nombre]

    def _con_nota(self, mensajes: list, nivel: Nivel) -> list:
        nota = self._notas.get(nivel.perfil)
        if not nota or not mensajes or getattr(mensajes[0], "type", None) != "system":
            return mensajes
        return [mensajes[0].model_copy(update={"content": _texto(mensajes[0]) + nota}), *mensajes[1:]]

    async def ainvoke(self, mensajes, *args, **kwargs):
        motivos = []
        for nivel in self.niveles:
            disponible, motivo = await self.disponibilidad.estado(nivel)
            if not disponible:
                motivos.append(f"{nivel.etiqueta}: {motivo}")
                continue
            herramientas = self.herramientas_de(nivel)
            extra = tokens_aprox(json.dumps(herramientas, ensure_ascii=False, default=str)) if herramientas else 0
            enviados, recortados = ajustar_al_contexto(self._con_nota(mensajes, nivel), nivel.contexto, extra)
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
                metadatos["nivel_perfil"] = nivel.perfil
                metadatos["nivel_contexto"] = nivel.contexto
                metadatos["recortados"] = recortados.total
                metadatos["recorte"] = recortados.describir() if recortados.total else None
            return respuesta
        if not self.niveles:
            raise SinNiveles(SIN_NIVELES)
        raise SinNiveles("Ningún nivel del continuo Edge-Cloud está disponible. " + "; ".join(motivos))


# --- Precarga del nivel local ----------------------------------------------------------------------
# Si Edge está en este equipo, su modelo se carga al arrancar el backend (y se mantiene en memoria con
# keep_alive) para que, cuando caigan Cloud o Fog, responda en segundos y no tras cargar el modelo
# (más de un minuto con qwen3.5:9b). Se carga con el mismo contexto que usará el chat: con otro, Ollama
# lo volvería a cargar en la primera pregunta.

log = logging.getLogger("nemotel.asistente")
LOCALES = {"127.0.0.1", "localhost", "::1"}


def es_local(nivel: Nivel) -> bool:
    return (urlsplit(nivel.url).hostname or "").lower() in LOCALES


@dataclass
class EstadoPrecarga:
    estado: str = "pendiente"  # pendiente | cargando | lista | error | desactivada
    motivo: str | None = None


async def precargar(nivel: Nivel, timeout: float = 300.0) -> tuple[bool, str | None]:
    """Carga el modelo del nivel en memoria. Ollama: /api/generate sin texto, con el num_ctx y el
    keep_alive del chat. API compatible con OpenAI: una petición mínima (el servidor lo carga)."""
    try:
        async with httpx.AsyncClient(timeout=timeout, headers=nivel.cabeceras) as cliente:
            if nivel.api == "openai":
                r = await cliente.post(
                    f"{nivel.url_v1}/chat/completions",
                    json={"model": nivel.modelo, "messages": [{"role": "user", "content": "hola"}], "max_tokens": 1},
                )
            else:
                cuerpo = {"model": nivel.modelo, "prompt": "", "options": {"num_ctx": nivel.contexto}}
                if nivel.keep_alive is not None:
                    cuerpo["keep_alive"] = nivel.keep_alive
                r = await cliente.post(f"{nivel.url}/api/generate", json=cuerpo)
    except (httpx.HTTPError, OSError) as error:
        return False, f"no se puede conectar con {nivel.url_visible} ({type(error).__name__})"
    if r.status_code >= 400:
        return False, f"{nivel.url_visible} responde HTTP {r.status_code}: {r.text[:200]}"
    return True, None


async def esta_en_memoria(nivel: Nivel) -> bool | None:
    """¿Tiene Ollama el modelo cargado? (GET /api/ps). None si no se puede saber."""
    if nivel.api != "ollama":
        return None
    try:
        async with httpx.AsyncClient(timeout=5, headers=nivel.cabeceras) as cliente:
            datos = (await cliente.get(f"{nivel.url}/api/ps")).json()
    except (httpx.HTTPError, OSError, ValueError):
        return None
    buscado = nivel.modelo if ":" in nivel.modelo else f"{nivel.modelo}:latest"
    return any(m.get("name") == buscado or m.get("model") == buscado for m in datos.get("models", []))


async def mantener_precargado(
    nivel: Nivel, estado: EstadoPrecarga, reintento: float = 30.0, vigilancia: float = 60.0
) -> None:
    """Precarga el nivel y lo vigila mientras el backend esté en marcha: si Ollama no responde, lo
    reintenta cada `reintento` segundos; una vez cargado, comprueba cada `vigilancia` segundos que
    sigue en memoria (p. ej. si se reinicia Ollama) y, si no, lo vuelve a cargar."""
    while True:
        if estado.estado != "lista" or await esta_en_memoria(nivel) is False:
            estado.estado, estado.motivo = "cargando", None
            ok, motivo = await precargar(nivel)
            if ok:
                estado.estado = "lista"
                log.info("Modelo %s precargado en %s (%s)", nivel.modelo, nivel.etiqueta, nivel.url_visible)
            else:
                estado.estado, estado.motivo = "error", motivo
                log.warning("No se pudo precargar %s en %s: %s", nivel.modelo, nivel.etiqueta, motivo)
                await asyncio.sleep(reintento)
                continue
            if nivel.api != "ollama":
                return  # sin forma de saber si sigue cargado: la carga la gestiona el servidor
        await asyncio.sleep(vigilancia)
