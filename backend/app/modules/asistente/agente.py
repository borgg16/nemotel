"""El agente del Asistente, hecho con LangGraph.

Grafo:

    START → filtro ──(no trata de la red)──→ END (rechazo fijo)
              │
              ▼
            modelo ──(sin herramientas)──────────────────────────────→ END
              ▲  │
              │  └─(pide herramientas)→ herramientas ──(acción que procede)→ aprobacion ─┐
              │                              │                                          │
              └──────────────────────────────┴──────────────────────────────────────────┘

  - «filtro» pregunta al modelo, con una llamada corta, si el mensaje trata de la red del laboratorio.
    Si no, responde con un rechazo fijo y el agente no llega a verlo (prompt.py, CLASIFICADOR).
  - «modelo» llama al LLM del nivel del continuo que responda (ChatOllama o ChatOpenAI) con el prompt de
    sistema y las herramientas de su perfil, y aplica las correcciones automáticas (prompt.py): datos sin
    consultar, propuestas sin tarjeta y acciones que dice haber hecho sin hacerlas.
  - «herramientas» ejecuta las de lectura y comprueba la acción pedida (como mucho una): que se pueda
    ejecutar y, para un UE, que sea lo que recomiendan las reglas (herramientas.revisar). Si no
    procede, el modelo recibe el motivo y no hay tarjeta.
  - «aprobacion» se DETIENE con interrupt(propuesta). El grafo queda en pausa (guardado por el
    checkpointer) hasta que el router lo reanuda con Command(resume=decisión). La decisión la toma el
    operador y la acción la ejecuta el router, no el grafo: el modelo nunca tiene en la mano nada que
    tenga efecto real.

Al reanudar, LangGraph vuelve a ejecutar el nodo interrumpido desde el principio. Por eso la espera
está sola en su nodo: las lecturas y la comprobación previa no se repiten (tras bloquear un UE, la
recomendación ya habrá cambiado), y el id de la propuesta es el de la llamada a la herramienta.

Las conversaciones se guardan en memoria (InMemorySaver): se pierden al reiniciar el backend.
Lo que sí persiste es el registro de propuestas (auditoria.py).
"""

import json
import re
import uuid
from collections.abc import AsyncIterator, Iterator
from typing import Annotated, Any

from langchain_core.messages import AIMessage, AIMessageChunk, AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import Command, interrupt
from typing_extensions import TypedDict

from .ajustes import AjustesAsistente
from .auditoria import Auditoria
from .continuum import (
    AUTOR_INTERNO,
    ETIQUETAS,
    PERFILES,
    Disponibilidad,
    ModeloContinuo,
    Nivel,
    SinNiveles,
    leer_niveles,
)
from .herramientas import (
    POR_NOMBRE,
    ErrorHerramienta,
    admite,
    cliente_interno,
    consultar,
    esquemas,
    proponer,
    revisar,
    validar,
)
from .pensamiento import FiltroPensamiento, sin_pensamiento
from .prompt import (
    CLASIFICADOR,
    CORRECCION,
    CORRECCION_HECHO,
    CORRECCION_SIN_DATOS,
    FUERA_DE_ALCANCE,
    FUNCIONES_AVANZADAS,
    accion_no_hecha,
    afirma_accion,
    da_datos,
    interpretar_clasificacion,
    mensaje_para_clasificar,
    nota_basico,
    promete_accion,
    prompt_sistema,
)
from .schemas import MensajeHilo, Propuesta


AUTOR_CORRECCION = AUTOR_INTERNO  # nombre de los avisos del sistema al modelo (no se muestran al operador)


class Estado(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    pasos: int  # vueltas del modelo en el mensaje actual
    corregido: bool  # ya se le avisó de una «propuesta fantasma» en este mensaje
    propuesta: dict | None  # acción que espera al operador (nodo «aprobacion»)


def texto_de(contenido: Any) -> str:
    """El contenido de un mensaje puede ser texto o una lista de bloques: devuelve solo el texto."""
    if isinstance(contenido, str):
        return contenido
    if isinstance(contenido, list):
        return "".join(b if isinstance(b, str) else str(b.get("text", "")) for b in contenido if b)
    return ""


RESULTADO_ANTERIOR = (
    "(Resultado de una pregunta anterior, omitido para ahorrar contexto: los datos ya no están al día. "
    "Si los necesitas, vuelve a consultar la herramienta.)"
)


def para_el_modelo(mensajes: list[AnyMessage]) -> list[AnyMessage]:
    """Lo que ve el modelo: los resultados de herramientas de preguntas anteriores se sustituyen por
    una nota (pesan unos 2.000 tokens cada uno y llenarían el contexto en pocas preguntas). Se
    conservan las respuestas del modelo, para que no pierda el hilo, y los resultados de la pregunta
    actual. El historial guardado no cambia."""
    ultima = max(
        (i for i, m in enumerate(mensajes) if isinstance(m, HumanMessage) and m.name != AUTOR_CORRECCION),
        default=0,
    )
    return [
        m.model_copy(update={"content": RESULTADO_ANTERIOR}) if i < ultima and isinstance(m, ToolMessage) else m
        for i, m in enumerate(mensajes)
    ]


def texto_decision(decision: dict) -> str:
    if not decision.get("aprobada"):
        return "El operador ha RECHAZADO la acción. No se ha ejecutado nada."
    if not decision.get("ok"):
        return f"El operador ha aprobado la acción, pero ha fallado: {decision.get('resultado', '')}"
    texto = f"El operador ha aprobado la acción y se ha ejecutado: {decision.get('resultado', '')}"
    # Comprobación del efecto (verificacion.py): el modelo la explica tal cual, sin adornarla
    verificacion, detalle = decision.get("verificacion"), decision.get("verificacion_detalle", "")
    if verificacion == "verificada":
        texto += f". Comprobado: {detalle}."
    elif verificacion == "no_verificada":
        texto += f". Pero la comprobación NO lo confirma: {detalle}. Díselo claramente al operador."
    elif verificacion == "error":
        texto += f". Pero ha terminado con error: {detalle}. Díselo claramente al operador."
    elif verificacion == "sin_verificar":
        texto += f". No se ha podido comprobar el efecto: {detalle}."
    return texto


def modelo_openai(ajustes: AjustesAsistente, nivel: Nivel, razonar: bool | None = None, **opciones):
    """El LLM de un nivel con la API compatible con OpenAI (llama-swap, llama.cpp, vLLM…)."""
    from langchain_openai import ChatOpenAI

    max_tokens = opciones.pop("num_predict", None)  # el nombre de Ollama, en OpenAI es max_tokens
    # Sin razonamiento (NEMOTEL_ASISTENTE_RAZONAR=0), como en Ollama: plantillas tipo Qwen de llama.cpp.
    # Con él, el filtro de alcance se quedaría sin tokens para responder (el razonamiento se los come).
    razonar = nivel.razonar if razonar is None else razonar
    extra = None if razonar else {"chat_template_kwargs": {"enable_thinking": False}}
    return ChatOpenAI(
        **opciones,
        model=nivel.modelo,
        base_url=nivel.url_v1,
        api_key=nivel.token or "sin-token",  # el cliente exige una clave aunque el servidor no la pida
        temperature=ajustes.temperatura,
        timeout=nivel.timeout,
        max_retries=0,  # si falla, el continuo pasa al siguiente nivel en vez de reintentar
        max_tokens=max_tokens,
        extra_body=extra,
    )


def modelo_ollama(ajustes: AjustesAsistente, nivel: Nivel | None = None, razonar: bool | None = None, **opciones):
    """El LLM de verdad, de un nivel del continuo (o, sin nivel, el Ollama de NEMOTEL_OLLAMA_*).
    Se importa aquí para que las pruebas no necesiten langchain-ollama."""
    if nivel is not None and nivel.api == "openai":
        return modelo_openai(ajustes, nivel, razonar, **opciones)
    if razonar is None:
        razonar = nivel.razonar if nivel else ajustes.razonar
    from langchain_ollama import ChatOllama

    url, modelo, cabeceras, timeout = (
        (nivel.url, nivel.modelo, nivel.cabeceras, nivel.timeout)
        if nivel
        else (ajustes.ollama_url, ajustes.modelo, ajustes.cabeceras_ollama, ajustes.ollama_timeout)
    )
    return ChatOllama(
        **opciones,
        model=modelo,
        base_url=url,
        temperature=ajustes.temperatura,
        num_ctx=nivel.contexto if nivel else ajustes.contexto,
        # reasoning=True: Ollama devuelve el razonamiento aparte (no llega al texto del operador)
        reasoning=razonar,
        # Token (Ollama en otra máquina, detrás de un proxy) y tiempo máximo de cada respuesta
        client_kwargs={"headers": cabeceras, "timeout": timeout},
        # Edge se mantiene en memoria (precarga): si no, cada llamada lo devolvería a los 5 min de Ollama
        keep_alive=nivel.keep_alive if nivel else None,
    )


def modelo_continuo(ajustes: AjustesAsistente, disponibilidad: Disponibilidad | None = None) -> ModeloContinuo:
    """El modelo del agente: en cada llamada, el nivel más potente disponible (Cloud → Fog → Edge)."""
    disponibilidad = disponibilidad or Disponibilidad(ajustes.continuum_ttl, ajustes.continuum_sondeo)
    return ModeloContinuo(
        leer_niveles(ajustes), lambda nivel, **opciones: modelo_ollama(ajustes, nivel, **opciones), disponibilidad
    )


def clasificador_ollama(ajustes: AjustesAsistente, llm: ModeloContinuo | None = None):
    """Filtro de alcance: ¿trata el mensaje de la red del laboratorio? Usa el mismo continuo que el
    agente (mismo nivel, modelo y contexto: si no, Ollama lo recargaría) y respuestas muy cortas."""
    # Siempre sin razonar y con respuestas cortas: es una clasificación SI/NO y debe ser rápida
    llm = (llm or modelo_continuo(ajustes)).con_opciones(num_predict=8, razonar=False)

    async def clasificar(texto: str, anterior: str | None) -> bool:
        respuesta = await llm.ainvoke(
            [SystemMessage(content=CLASIFICADOR), HumanMessage(content=mensaje_para_clasificar(texto, anterior))]
        )
        return interpretar_clasificacion(texto_de(respuesta.content))

    return clasificar


class Asistente:
    def __init__(
        self, app, llm, ajustes: AjustesAsistente, auditoria: Auditoria, checkpointer=None, clasificador=None
    ):
        """`clasificador`: async (texto, última respuesta) → bool. None: sin filtro de alcance."""
        self._app = app
        if isinstance(llm, ModeloContinuo):
            # Cada nivel recibe las herramientas de su perfil; los básicos, además, una nota en el prompt
            self._llm = llm.bind_tools(
                {perfil: esquemas(perfil) for perfil in PERFILES},
                notas={"basico": nota_basico(FUNCIONES_AVANZADAS)},
            )
        else:
            self._llm = llm.bind_tools(esquemas())
        self._ultimo_nivel: dict[str, tuple[str, str]] = {}  # hilo → (nivel, perfil) de la última respuesta
        self._clasificador = clasificador
        self._ajustes = ajustes
        self.auditoria = auditoria
        self.grafo = self._construir().compile(checkpointer=checkpointer or InMemorySaver())

    # --- grafo -------------------------------------------------------------------------------

    def _construir(self) -> StateGraph:
        grafo = StateGraph(Estado)
        grafo.add_node("filtro", self._filtro)
        grafo.add_node("modelo", self._modelo)
        grafo.add_node("herramientas", self._herramientas)
        grafo.add_node("aprobacion", self._aprobacion)
        grafo.add_edge(START, "filtro")
        grafo.add_conditional_edges("filtro", self._tras_filtro, ["modelo", END])
        grafo.add_conditional_edges("modelo", self._enrutar, ["herramientas", "modelo", END])
        grafo.add_conditional_edges("herramientas", self._tras_herramientas, ["aprobacion", "modelo"])
        grafo.add_edge("aprobacion", "modelo")
        return grafo

    async def _filtro(self, estado: Estado) -> dict:
        """Si el mensaje no trata de la red, responde con el rechazo fijo sin pasar por el agente."""
        if self._clasificador is None:
            return {}
        mensajes = estado["messages"]
        anterior = next(
            (texto_de(m.content) for m in reversed(mensajes[:-1]) if isinstance(m, AIMessage) and texto_de(m.content)),
            None,
        )
        if await self._clasificador(texto_de(mensajes[-1].content), anterior):
            return {}
        return {"messages": [AIMessage(content=FUERA_DE_ALCANCE)]}

    @staticmethod
    def _tras_filtro(estado: Estado) -> str:
        return END if isinstance(estado["messages"][-1], AIMessage) else "modelo"

    async def _modelo(self, estado: Estado) -> dict:
        if estado.get("pasos", 0) >= self._ajustes.max_pasos:
            aviso = "He hecho demasiadas consultas para esta pregunta sin llegar a una respuesta. ¿Puedes concretarla?"
            return {"messages": [AIMessage(content=aviso)]}
        respuesta = await self._llm.ainvoke([SystemMessage(content=prompt_sistema()), *para_el_modelo(estado["messages"])])
        cambios = {"messages": [respuesta], "pasos": estado.get("pasos", 0) + 1}
        if estado.get("corregido") and not respuesta.tool_calls:
            # Ya corregido y sigue diciendo que ha hecho una acción que no se ha ejecutado: no se enseña
            if afirma_accion(sin_pensamiento(texto_de(respuesta.content))) and not self._hubo_accion(estado["messages"]):
                metadatos = {**(respuesta.response_metadata or {}), "sustituida": True}
                perfil = metadatos.get("nivel_perfil")
                cambios["messages"] = [AIMessage(content=accion_no_hecha(perfil), response_metadata=metadatos)]
            return cambios
        if respuesta.tool_calls or estado.get("corregido"):
            return cambios
        # Como mucho una corrección por pregunta
        texto = sin_pensamiento(texto_de(respuesta.content))
        correccion = None
        if promete_accion(texto) and not self._hubo_accion(estado["messages"]):
            correccion = CORRECCION  # dice que ha propuesto algo sin llamar a la herramienta
        elif afirma_accion(texto) and not self._hubo_accion(estado["messages"]):
            correccion = CORRECCION_HECHO  # dice que ha hecho algo y no se ha ejecutado nada
        elif da_datos(texto, self._texto_conversacion(estado["messages"]) + TEXTO_HERRAMIENTAS) and not self._consulto(
            estado["messages"]
        ):
            correccion = CORRECCION_SIN_DATOS  # da cifras sin haber consultado nada
        if correccion:
            aviso = HumanMessage(content=correccion, name=AUTOR_CORRECCION, id=uuid.uuid4().hex)
            cambios.update(messages=[respuesta, aviso], corregido=True)
        return cambios

    @staticmethod
    def _texto_conversacion(mensajes) -> str:
        """Todo lo dicho y consultado hasta ahora (completo, aunque al modelo le llegue recortado)."""
        return "\n".join(texto_de(m.content) for m in mensajes)

    @staticmethod
    def _consulto(mensajes) -> bool:
        """¿Se ha consultado alguna herramienta desde el último mensaje del operador?"""
        for m in reversed(mensajes):
            if isinstance(m, HumanMessage) and m.name != AUTOR_CORRECCION:
                return False
            if isinstance(m, ToolMessage):
                return True
        return False

    @staticmethod
    def _hubo_accion(mensajes) -> bool:
        """¿Se llamó a una herramienta de acción desde el último mensaje del operador?"""
        for m in reversed(mensajes):
            if isinstance(m, HumanMessage) and m.name != AUTOR_CORRECCION:
                return False
            if isinstance(m, AIMessage) and any(
                (h := POR_NOMBRE.get(c["name"])) and h.tipo == "accion" for c in m.tool_calls
            ):
                return True
        return False

    @staticmethod
    def _enrutar(estado: Estado) -> str:
        ultimo = estado["messages"][-1]
        if isinstance(ultimo, HumanMessage):  # corrección: el modelo vuelve a contestar
            return "modelo"
        return "herramientas" if isinstance(ultimo, AIMessage) and ultimo.tool_calls else END

    async def _herramientas(self, estado: Estado, config) -> dict:
        """Ejecuta las lecturas y comprueba la acción pedida (como mucho una). Si la acción procede,
        la deja en estado["propuesta"] para el nodo «aprobacion»; si no, el modelo recibe el motivo."""
        hilo_id = config["configurable"]["thread_id"]
        llamadas = estado["messages"][-1].tool_calls
        # Perfil del nivel que ha pedido las herramientas (sin continuo, p. ej. en pruebas: avanzado)
        perfil = (getattr(estado["messages"][-1], "response_metadata", None) or {}).get("nivel_perfil", "avanzado")
        anteriores = [texto_de(m.content) for m in estado["messages"] if isinstance(m, ToolMessage)]
        salida: dict[str, str] = {}
        artefactos: dict[str, dict] = {}

        async with cliente_interno(self._app) as cliente:
            propuesta = await self._revisar_accion(cliente, llamadas, anteriores, hilo_id, salida, perfil)
            await self._ejecutar_lecturas(cliente, llamadas, propuesta, salida, perfil, artefactos)

        # El artefacto viaja con el resultado, pero no se envía al modelo (solo a la interfaz)
        mensajes = [
            ToolMessage(content=salida[c["id"]], tool_call_id=c["id"], name=c["name"], artifact=artefactos.get(c["id"]))
            for c in llamadas
            if c["id"] in salida
        ]
        return {"messages": mensajes, "propuesta": propuesta}

    @staticmethod
    async def _revisar_accion(cliente, llamadas, anteriores, hilo_id, salida, perfil="avanzado") -> dict | None:
        """La acción pedida, si procede, como propuesta; si no, el motivo queda en `salida`."""
        acciones = [c for c in llamadas if (h := POR_NOMBRE.get(c["name"])) and h.tipo == "accion"]
        for sobrante in acciones[1:]:
            salida[sobrante["id"]] = "Solo se puede proponer una acción cada vez: propón esta cuando se resuelva la anterior."
        if not acciones:
            return None
        llamada = acciones[0]
        try:
            herramienta, args = validar(llamada["name"], llamada["args"])
        except ErrorHerramienta as error:
            salida[llamada["id"]] = str(error)
            return None
        if not admite(perfil, herramienta.perfil):
            salida[llamada["id"]] = _solo_avanzado(herramienta.nombre)
            return None
        revision = await revisar(cliente, herramienta, args, anteriores)
        if not revision.procede:
            salida[llamada["id"]] = revision.mensaje
            return None
        return proponer(herramienta, args, llamada["id"], hilo_id, revision.aviso, revision.diff).model_dump(mode="json")

    @staticmethod
    async def _ejecutar_lecturas(cliente, llamadas, propuesta, salida, perfil, artefactos) -> None:
        """Las demás llamadas (las lecturas) se ejecutan y su resultado queda en `salida` (y lo que es
        solo para la interfaz, p. ej. la tarjeta de estado, en `artefactos`)."""
        for llamada in llamadas:
            if llamada["id"] in salida or (propuesta and llamada["id"] == propuesta["id"]):
                continue
            try:
                herramienta, args = validar(llamada["name"], llamada["args"])
            except ErrorHerramienta as error:
                salida[llamada["id"]] = str(error)
                continue
            if not admite(perfil, herramienta.perfil):
                salida[llamada["id"]] = _solo_avanzado(herramienta.nombre)
                continue
            salida[llamada["id"]], artefacto = await consultar(cliente, herramienta, args)
            if artefacto:
                artefactos[llamada["id"]] = artefacto

    @staticmethod
    def _tras_herramientas(estado: Estado) -> str:
        return "aprobacion" if estado.get("propuesta") else "modelo"

    async def _aprobacion(self, estado: Estado) -> dict:
        """Espera la decisión del operador. Al reanudar, LangGraph vuelve a ejecutar solo este nodo:
        la comprobación previa no se repite (tras bloquear, la recomendación ya habrá cambiado)."""
        propuesta = estado["propuesta"]
        decision = interrupt(propuesta)
        respuesta = ToolMessage(
            content=texto_decision(decision), tool_call_id=propuesta["id"], name=propuesta["herramienta"]
        )
        return {"messages": [respuesta], "propuesta": None}

    # --- uso desde el router -------------------------------------------------------------------

    def _config(self, hilo_id: str) -> dict:
        return {"configurable": {"thread_id": hilo_id}, "recursion_limit": 4 * self._ajustes.max_pasos + 4}

    async def conversar(self, hilo_id: str, texto: str) -> AsyncIterator[dict]:
        entrada = {"messages": [HumanMessage(content=texto, id=uuid.uuid4().hex)], "pasos": 0, "corregido": False, "propuesta": None}
        async for evento in self._correr(entrada, hilo_id):
            yield evento

    async def reanudar(self, hilo_id: str, decision: dict) -> AsyncIterator[dict]:
        async for evento in self._correr(Command(resume=decision), hilo_id, consulto=True):
            yield evento

    async def pendiente(self, hilo_id: str) -> Propuesta | None:
        """La propuesta que espera al operador en este hilo, si hay alguna."""
        instantanea = await self.grafo.aget_state(self._config(hilo_id))
        for tarea in instantanea.tasks:
            for parada in tarea.interrupts:
                return Propuesta.model_validate(parada.value)
        return None

    async def mensajes(self, hilo_id: str) -> list[MensajeHilo]:
        """La conversación tal como se mostró en vivo (sin las correcciones internas)."""
        instantanea = await self.grafo.aget_state(self._config(hilo_id))
        mensajes = (instantanea.values or {}).get("messages", [])
        siguientes = [*mensajes[1:], None]
        visibles = (m for m, siguiente in zip(mensajes, siguientes) if not _oculto(m, siguiente))
        return [hilo for m in visibles if (hilo := self._a_hilo(m)) is not None]

    def _a_hilo(self, m) -> MensajeHilo | None:
        if isinstance(m, HumanMessage):
            return MensajeHilo(rol="usuario", texto=texto_de(m.content))
        if isinstance(m, AIMessage):
            texto = sin_pensamiento(texto_de(m.content))
            nivel = (getattr(m, "response_metadata", None) or {}).get("nivel")
            return MensajeHilo(rol="asistente", texto=texto, nivel=nivel) if texto else None
        if isinstance(m, ToolMessage):
            return self._a_hilo_herramienta(m)
        return None

    def _a_hilo_herramienta(self, m: ToolMessage) -> MensajeHilo:
        # Las tarjetas también vuelven al recuperar la conversación (p. ej. al cambiar de pestaña)
        estado = m.artifact if es_resumen_de_estado(m.artifact) else None
        es_accion = (h := POR_NOMBRE.get(m.name or "")) is not None and h.tipo == "accion"
        propuesta = self.auditoria.obtener(m.tool_call_id) if es_accion else None
        return MensajeHilo(
            rol="herramienta", texto=texto_de(m.content)[:500], nombre=m.name, estado=estado, propuesta=propuesta
        )

    async def _correr(self, entrada, hilo_id: str, consulto: bool = False) -> AsyncIterator[dict]:
        """Ejecuta el grafo y traduce lo que pasa a los eventos del contrato (schemas.py).

        Mientras el modelo no haya consultado ninguna herramienta en esta pregunta (`consulto`), su texto
        se retiene en vez de enviarse a trozos: si da cifras sin consultar, se le corrige y ese texto
        (posiblemente inventado) no llega nunca a la pantalla. Al reanudar tras una aprobación ya hay
        datos, así que se envía a trozos desde el principio."""
        traductor = _Traductor(self.auditoria, consulto, hilo_id, self._ultimo_nivel)
        try:
            async for modo, datos in self.grafo.astream(
                entrada, self._config(hilo_id), stream_mode=["messages", "updates"]
            ):
                for evento in traductor.traducir(modo, datos):
                    yield evento
        except Exception as error:  # Ollama caído, modelo sin descargar…: se explica en el chat
            yield {"tipo": "error", "detalle": explicar_error(error, self._ajustes)}
        if traductor.retenido:
            yield traductor.texto(traductor.retenido)
        yield {"tipo": "fin", "hilo_id": hilo_id}


# Las descripciones de las herramientas: sus cifras («15m, 1h, 24h», «1 a 100 Mb/s»…) no son datos
# inventados si el modelo las repite al explicar lo que puede hacer
# (salvo las de un solo dígito: un «5» suelto también podría ser un dato inventado, «hay 5 UEs»).
TEXTO_HERRAMIENTAS = "\n" + " ".join(
    p for p in re.findall(r"[\w.,:-]*\d[\w.,:-]*", json.dumps(esquemas(), ensure_ascii=False)) if not re.fullmatch(r"\d", p.strip(".,:-"))
)


def es_resumen_de_estado(artefacto) -> bool:
    """¿Es el artefacto un resumen de estado de Salud (herramientas.resumen_salud)? Lo traen «salud» y
    «informe_turno»; la interfaz lo pinta como tarjeta de estado."""
    return isinstance(artefacto, dict) and "estado" in artefacto and "elementos" in artefacto


def aviso_cambio_de_nivel(anterior: tuple[str, str], nivel: str, perfil: str | None) -> str:
    """«Ahora responde Edge (perfil básico): …» al cambiar de nivel en mitad de una conversación."""
    texto = (
        f"Cambio de nivel: {ETIQUETAS.get(anterior[0], anterior[0])} → {ETIQUETAS.get(nivel, nivel)} "
        f"(perfil {'avanzado' if perfil == 'avanzado' else 'básico'}). La conversación sigue con el mismo contexto."
    )
    if perfil == "basico" and anterior[1] == "avanzado":
        texto += f" Mientras tanto no están disponibles las funciones avanzadas ({FUNCIONES_AVANZADAS})."
    elif perfil == "avanzado" and anterior[1] == "basico":
        texto += " Las funciones avanzadas vuelven a estar disponibles."
    return texto


class _Traductor:
    """Traduce los mensajes que emite el grafo a los eventos del contrato y guarda lo que queda a medias
    de la respuesta del modelo (el texto retenido y el filtro del razonamiento).

    Sus métodos son generadores a propósito: cada evento sale en cuanto se produce, antes de seguir
    con lo siguiente (p. ej. una propuesta se guarda en la auditoría justo antes de enviarse)."""

    def __init__(self, auditoria, consulto: bool, hilo_id: str, ultimo_nivel: dict[str, tuple[str, str]]):
        self._auditoria = auditoria
        self.consulto = consulto  # ¿ha consultado ya el modelo alguna herramienta en esta pregunta?
        self._hilo_id = hilo_id
        self._ultimo_nivel = ultimo_nivel  # hilo → (nivel, perfil) de la última respuesta (del Asistente)
        self._nivel_avisado = None  # último nivel del continuo comunicado a la interfaz en esta respuesta
        self._recorte_avisado = False
        self._hubo_texto = False  # ¿se ha enviado ya texto en esta pregunta?
        self._nueva_respuesta()

    def _nueva_respuesta(self) -> None:
        self.hubo_tokens = False
        self.retenido = ""
        self._filtro = FiltroPensamiento()  # por si el modelo escribe su razonamiento dentro del texto
        self._texto_en_esta = False  # ¿ha enviado ya texto esta respuesta del modelo?

    def texto(self, texto: str) -> dict:
        """Evento de texto. Una respuesta nueva del modelo (p. ej. tras consultar una herramienta) empieza
        en otro párrafo: si no, «Voy a revisar los logs.» y «El fallo…» salen pegados («logs.El fallo»)."""
        if self._hubo_texto and not self._texto_en_esta:
            texto = "\n\n" + texto.lstrip()
        self._hubo_texto = self._texto_en_esta = True
        return {"tipo": "texto", "texto": texto}

    def traducir(self, modo: str, datos) -> Iterator[dict]:
        if modo == "messages":
            yield from self._trozo(*datos)
            return
        for nodo, valor in datos.items():
            yield from self._actualizacion(nodo, valor)

    def _trozo(self, trozo, meta) -> Iterator[dict]:
        if meta.get("langgraph_node") != "modelo" or not isinstance(trozo, AIMessageChunk):
            return
        crudo = texto_de(trozo.content)
        self.hubo_tokens = self.hubo_tokens or bool(crudo)
        texto = self._filtro(crudo)
        if texto and self.consulto:
            yield self.texto(texto)
        else:
            self.retenido += texto

    def _actualizacion(self, nodo: str, valor) -> Iterator[dict]:
        if nodo == "__interrupt__":
            yield from self._propuestas(valor)
        elif nodo == "herramientas" and valor:
            # Tarjeta de estado: sale de los datos consultados, no del texto del modelo
            for m in valor.get("messages", []):
                if isinstance(m, ToolMessage) and es_resumen_de_estado(m.artifact):
                    yield {"tipo": "estado", "estado": m.artifact}
        elif nodo == "filtro" and valor:  # fuera de alcance: el rechazo fijo
            yield self.texto(texto_de(valor["messages"][-1].content))
        elif nodo == "modelo" and valor:
            yield from self._respuesta_del_modelo(valor["messages"])

    def _propuestas(self, paradas) -> Iterator[dict]:
        for parada in paradas:
            propuesta = Propuesta.model_validate(parada.value)
            self._auditoria.guardar(propuesta)
            yield {"tipo": "propuesta", "propuesta": propuesta.model_dump(mode="json")}

    def _respuesta_del_modelo(self, mensajes) -> Iterator[dict]:
        mensaje = next(m for m in reversed(mensajes) if isinstance(m, AIMessage))
        # el resto del texto (o entero, si el modelo no envió trozos)
        resto = self._filtro.final() if self.hubo_tokens else sin_pensamiento(texto_de(mensaje.content))
        texto = resto if self.consulto else self.retenido + resto
        if (getattr(mensaje, "response_metadata", None) or {}).get("sustituida"):
            texto = texto_de(mensaje.content)  # el texto fijo, no lo que escribió el modelo
        correccion = mensajes[-1] if isinstance(mensajes[-1], HumanMessage) else None
        sin_datos = correccion is not None and correccion.content == CORRECCION_SIN_DATOS
        hecho = correccion is not None and correccion.content == CORRECCION_HECHO
        if sin_datos or hecho:
            texto = ""  # respuesta con datos sin consultar o con una acción que no se ha hecho: no se enseña
        if texto:
            yield self.texto(texto)
        metadatos = getattr(mensaje, "response_metadata", None) or {}
        yield from self._nivel(metadatos)
        yield from self._recorte(metadatos)
        self._nueva_respuesta()
        for llamada in getattr(mensaje, "tool_calls", None) or []:
            self.consulto = True
            yield {"tipo": "herramienta", "nombre": llamada["name"], "args": llamada["args"]}
        if correccion is not None:
            detalle = (
                "El asistente revisa su respuesta: iba a contestar sin consultar los datos."
                if sin_datos
                else "El asistente revisa su respuesta: decía que había hecho una acción que no se ha ejecutado."
                if hecho
                else "El asistente revisa su respuesta: no había creado la propuesta."
            )
            yield {"tipo": "aviso", "detalle": detalle}

    def _nivel(self, metadatos: dict) -> Iterator[dict]:
        """Qué nivel del continuo ha respondido, y si ha cambiado en mitad de la conversación."""
        nivel = metadatos.get("nivel")
        if not nivel or nivel == self._nivel_avisado:
            return
        self._nivel_avisado = nivel
        perfil = metadatos.get("nivel_perfil")
        yield {
            "tipo": "nivel",
            "nivel": nivel,
            "etiqueta": ETIQUETAS.get(nivel, nivel),
            "modelo": metadatos.get("nivel_modelo"),
            "perfil": perfil,
        }
        anterior = self._ultimo_nivel.get(self._hilo_id)
        self._ultimo_nivel[self._hilo_id] = (nivel, perfil)
        if anterior and anterior[0] != nivel:
            yield {"tipo": "aviso", "detalle": aviso_cambio_de_nivel(anterior, nivel, perfil)}

    def _recorte(self, metadatos: dict) -> Iterator[dict]:
        """Aviso (una vez por respuesta) de que la conversación no cabía en el contexto del nivel."""
        if not metadatos.get("recortados") or self._recorte_avisado:
            return
        self._recorte_avisado = True
        yield {
            "tipo": "aviso",
            "detalle": (
                f"La conversación no cabe entera en el contexto de "
                f"{ETIQUETAS.get(metadatos.get('nivel'), 'este nivel')} "
                f"({metadatos.get('nivel_contexto')} tokens): se le ha enviado "
                f"{metadatos.get('recorte')}. Aquí la sigues viendo completa."
            ),
        }


def _solo_avanzado(nombre: str) -> str:
    return (
        f"«{nombre}» necesita un nivel avanzado del continuo (Cloud o Fog), y ahora responde un nivel "
        "básico. Díselo al operador y ofrece lo que sí puedes hacer."
    )


def _es_correccion(m) -> bool:
    return isinstance(m, HumanMessage) and m.name == AUTOR_CORRECCION


def _oculto(m, siguiente) -> bool:
    """Lo que no se mostró en vivo: las correcciones internas y la respuesta que una corrección sustituyó
    (con cifras sin consultar o con una acción que no se ha ejecutado)."""
    if _es_correccion(m):
        return True
    return isinstance(m, AIMessage) and _es_correccion(siguiente) and siguiente.content in (
        CORRECCION_SIN_DATOS,
        CORRECCION_HECHO,
    )


def _nombre(error: Exception) -> str:
    return type(error).__name__


# (¿es este caso?, mensaje para el operador), en orden: gana el primero que encaja
_ERRORES_OLLAMA = [
    (lambda e, bajo: getattr(e, "status_code", None) in (401, 403) or "unauthorized" in bajo or "forbidden" in bajo,
     lambda a: f"Ollama ({a.ollama_url_visible}) rechaza la autenticación: revisa NEMOTEL_OLLAMA_TOKEN."),
    (lambda e, bajo: "timed out" in bajo or "timeout" in _nombre(e).lower(),
     lambda a: f"Ollama ({a.ollama_url_visible}) no ha respondido a tiempo (NEMOTEL_OLLAMA_TIMEOUT={a.ollama_timeout:g} s)."),
    (lambda e, bajo: "connect" in bajo or "refused" in bajo or _nombre(e) in ("ConnectError", "ConnectionError"),
     lambda a: f"No se puede conectar con Ollama en {a.ollama_url_visible}. Comprueba que está en marcha («ollama serve») y la URL."),
    (lambda e, bajo: "not found" in bajo and "model" in bajo,
     lambda a: f"Ollama no tiene el modelo «{a.modelo}». Descárgalo con «ollama pull {a.modelo}»."),
    (lambda e, bajo: "does not support tools" in bajo,
     lambda a: f"El modelo «{a.modelo}» no admite herramientas. Usa qwen3.5:9b, lfm2.5:8b o llama3.1:8b (NEMOTEL_OLLAMA_MODELO)."),
    (lambda e, bajo: "does not support thinking" in bajo,
     lambda a: f"El modelo «{a.modelo}» no razona: arranca el backend con NEMOTEL_ASISTENTE_RAZONAR=0."),
]


def explicar_error(error: Exception, ajustes: AjustesAsistente) -> str:
    """Un error del modelo explicado al operador, con qué revisar."""
    if isinstance(error, SinNiveles):
        return str(error)  # ya dice qué le pasa a cada nivel
    texto = str(error) or _nombre(error)
    bajo = texto.lower()
    for encaja, mensaje in _ERRORES_OLLAMA:
        if encaja(error, bajo):
            return mensaje(ajustes)
    if ajustes.ollama_token:  # por si el error repite la petición con sus cabeceras
        texto = texto.replace(ajustes.ollama_token, "***")
    return f"Error del asistente: {texto}"
