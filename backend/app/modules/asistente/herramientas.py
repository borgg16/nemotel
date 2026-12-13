"""Herramientas del Asistente: qué puede consultar y qué puede proponer el modelo.

Dos tipos:
  - lectura: el agente las ejecuta solo. Piden a la API propia (GET /api/salud/..., /api/seguridad_ue/...)
    y devuelven el JSON compactado, para no llenar el contexto de un modelo pequeño.
  - accion: el agente NUNCA las ejecuta. Solo crean una Propuesta; la ejecuta el router cuando el
    operador la aprueba, llamando a la ruta protegida de Seguridad UE que ya existe. Esa ruta sigue
    exigiendo sudo, NEMOTEL_SEGURIDAD_CONTROL=1 y, para los UEs, que la acción sea la recomendada.

Los argumentos se validan con Pydantic (enums cerrados y rangos): el modelo no puede pasar texto
libre a ningún comando. Este fichero no depende de LangChain, para poder probarlo solo.

Las llamadas van «en proceso» (httpx + ASGITransport sobre la propia app): mismas rutas, mismos
contratos y mismas protecciones que usa la interfaz, sin abrir otra conexión de red.
"""

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Literal
from urllib.parse import quote, urlencode

import httpx
from pydantic import AliasChoices, BaseModel, ConfigDict, Field, ValidationError

from ...core.seguridad import token_actual
from ..laboratorio.schemas import Accion as AccionLab  # arrancar y parar: el módulo Laboratorio (scripts/lab.sh)
from ..seguridad_ue.schemas import Direccion, Protocolo
from .schemas import Propuesta, Riesgo

# --- Argumentos -----------------------------------------------------------------------------------


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


# Los modelos en español a veces escriben la clave con tilde («acción»): se aceptan las dos
_ACCION = AliasChoices("accion", "acción")


class SinArgs(_Args):
    pass


class ArgsSalud(_Args):
    ventana: Literal["live", "15m", "1h", "24h"] = Field(
        default="15m",
        description="Ventana de las tendencias: 15m (por defecto), 1h, 24h o live. Úsala si preguntan por la "
        "evolución en un periodo («en la última hora» → 1h).",
    )


class ArgsUE(_Args):
    ue: str = Field(pattern=r"^[A-Za-z0-9_.:-]{1,64}$", description="Identificador del UE, p. ej. «ue-4601».")


class ArgsControl(_Args):
    accion: Literal[tuple(a.value for a in AccionLab)] = Field(  # type: ignore[valid-type]
        validation_alias=_ACCION,
        description="Qué hacer: iniciar/parar/reiniciar el core, el gNB, el UE o todo (iniciar_todo, parar_todo).",
    )


class ArgsSimulador(_Args):
    direccion: Literal[tuple(d.value for d in Direccion)] = Field(  # type: ignore[valid-type]
        default="subida", description="subida (el UE envía) o bajada (el UE recibe)."
    )
    protocolo: Literal[tuple(p.value for p in Protocolo)] = Field(  # type: ignore[valid-type]
        default="udp", description="udp (caudal fijo, el ataque de prueba) o tcp."
    )
    mbps: int = Field(default=20, ge=1, le=100, description="Caudal en Mb/s (1 a 100).")
    segundos: int = Field(default=60, ge=5, le=300, description="Duración en segundos (5 a 300).")


class ArgsAccionUE(_Args):
    accion: Literal["limitar", "bloquear", "liberar"] = Field(
        validation_alias=_ACCION, description="limitar, bloquear o liberar el UE."
    )
    ue: str = Field(pattern=r"^[A-Za-z0-9_.:-]{1,64}$", description="Identificador del UE, p. ej. «ue-4601».")
    forzar: bool = Field(
        default=False,
        description="true SOLO si las reglas no recomiendan esta acción y el operador ha confirmado expresamente "
        "en el chat que quiere hacerla de todos modos.",
    )


# --- Catálogo -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Herramienta:
    nombre: str
    tipo: Literal["lectura", "accion"]
    descripcion: str  # la lee el modelo: decide cuándo usarla
    args: type[_Args]
    ruta: Callable[[Any], str]  # lectura: GET; accion: POST
    titulo: Callable[[Any], str] | None = None
    riesgo: Callable[[Any], Riesgo] | None = None
    revertible: bool = False
    # Nombre de una función de este módulo que comprueba, antes de proponer, si la acción procede
    # (por nombre, para poder sustituirla en las pruebas).
    revisar: str | None = None
    # Texto que sustituye a los null del primer nivel del resultado. Un modelo pequeño lee un null
    # como «no» (p. ej. «no hay enlace N2» cuando solo no se pudo comprobar).
    nulos: str | None = None
    # Resumen para la interfaz (no lo ve el modelo), sacado de la respuesta completa de la API:
    # p. ej. la tarjeta de estado que el chat muestra al consultar Salud.
    artefacto: Callable[[Any], dict | None] | None = None


def _q(texto: str) -> str:
    return quote(texto, safe="")


TITULOS_LAB = {
    "iniciar_core": "Iniciar el core 5G",
    "parar_core": "Parar el core 5G (para antes el gNB y los UEs)",
    "reiniciar_core": "Reiniciar el core 5G",
    "iniciar_gnb": "Iniciar el gNB",
    "parar_gnb": "Parar el gNB (para también el UE)",
    "reiniciar_gnb": "Reiniciar el gNB",
    "iniciar_ue": "Iniciar el UE",
    "parar_ue": "Parar el UE",
    "reiniciar_ue": "Reiniciar el UE",
    "iniciar_ues": "Iniciar todos los UEs",
    "parar_ues": "Parar todos los UEs",
    "iniciar_todo": "Iniciar todo el laboratorio (core, gNB y UEs)",
    "parar_todo": "Parar todo el laboratorio (UEs, gNB y core)",
    "reiniciar_todo": "Reiniciar todo el laboratorio",
}

TITULOS_UE = {"limitar": "Limitar la subida del UE", "bloquear": "Bloquear el UE", "liberar": "Liberar el UE"}


def _riesgo_lab(a: ArgsControl) -> Riesgo:
    if a.accion.startswith(("parar", "reiniciar")):
        return Riesgo.alto
    return Riesgo.medio


def _riesgo_ue(a: ArgsAccionUE) -> Riesgo:
    return {"bloquear": Riesgo.alto, "limitar": Riesgo.medio}.get(a.accion, Riesgo.bajo)


HERRAMIENTAS: list[Herramienta] = [
    # Lectura: Salud (todo lo que muestra la pestaña, en una sola llamada)
    Herramienta(
        "salud",
        "lectura",
        "Todo lo que muestra la pestaña Salud: datos del laboratorio (nombre, nodo, PLMN, gNBs); aviso global; "
        "tarjetas del gNB, el core, los UEs y el equipo (CPU, RAM, disco, temperatura, UEs registrados, "
        "sesiones PDU, caudal, BLER…) con su tendencia en la ventana elegida; el proceso del gNB (PID, hilos, "
        "planificación, memoria, E/S, tiempo en marcha, reinicios); la tabla de UEs conectados (RNTI, IMSI, SNR, "
        "BLER, MCS, caudal de bajada y subida) y las comprobaciones de salud con sus umbrales. Úsala para "
        "cualquier pregunta sobre el estado, el rendimiento o los recursos de la red.",
        ArgsSalud,
        lambda a: "/api/salud/snapshot?" + urlencode({"ventana": a.ventana}),
        artefacto=lambda datos: resumen_salud(datos),
    ),
    # Lectura: Seguridad UE
    Herramienta(
        "panorama_seguridad",
        "lectura",
        "Todos los UEs evaluados por las reglas de seguridad: riesgo, clasificación (normal, sospechoso, "
        "bloqueado…), motivos y acción recomendada. Úsala para «¿hay algún UE sospechoso?».",
        SinArgs,
        lambda a: "/api/seguridad_ue/panorama",
    ),
    Herramienta(
        "detalle_ue",
        "lectura",
        "Ficha de seguridad de un UE concreto: factores de riesgo, explicación y recomendación.",
        ArgsUE,
        lambda a: f"/api/seguridad_ue/ues/{_q(a.ue)}",
    ),
    Herramienta(
        "reglas_seguridad",
        "lectura",
        "Las reglas de detección de UEs maliciosos y sus umbrales.",
        SinArgs,
        lambda a: "/api/seguridad_ue/reglas",
    ),
    Herramienta(
        "historial_seguridad",
        "lectura",
        "Últimos intentos de registro del UE y últimas acciones ejecutadas (auditoría).",
        SinArgs,
        lambda a: "/api/seguridad_ue/historial?limite=10",
    ),
    Herramienta(
        "estado_laboratorio",
        "lectura",
        "Control del laboratorio: si el control está activado (y, si no, por qué), si están en marcha el "
        "core, el gNB y el UE, y si el gNB tiene enlace N2 (SCTP) con el AMF del core, dato que no está en "
        "salud. Consúltala antes de proponer una acción de control, o para saber si el gNB está conectado "
        "al core. No sirve para el estado general de la red: para eso usa salud.",
        SinArgs,
        lambda a: "/api/seguridad_ue/control",
        nulos="no se pudo comprobar",
    ),
    # Acciones: solo se proponen
    Herramienta(
        "controlar_laboratorio",
        "accion",
        "PROPONE arrancar, parar o reiniciar el core, el gNB, el UE o todo el laboratorio. Úsala siempre que el "
        "operador lo pida. No lo ejecuta: muestra una tarjeta para que el operador lo apruebe; al aprobarla se abre "
        "una terminal en el equipo donde el operador escribe su contraseña de sudo (módulo Laboratorio).",
        ArgsControl,
        lambda a: f"/api/laboratorio/acciones/{_q(a.accion)}",
        titulo=lambda a: TITULOS_LAB[a.accion],
        riesgo=_riesgo_lab,
        revertible=True,
    ),
    Herramienta(
        "simular_trafico",
        "accion",
        "PROPONE simular tráfico o un ataque con iperf3 desde el UE (UDP de subida es el ataque de prueba que "
        "deben detectar las reglas). Úsala siempre que el operador pida simular. No lo ejecuta: muestra una "
        "tarjeta para que el operador lo apruebe.",
        ArgsSimulador,
        lambda a: "/api/seguridad_ue/simulador?"
        + urlencode({"direccion": a.direccion, "protocolo": a.protocolo, "mbps": a.mbps, "segundos": a.segundos}),
        titulo=lambda a: f"Simular {a.protocolo.upper()} de {a.direccion} a {a.mbps} Mb/s durante {a.segundos} s",
        riesgo=lambda a: Riesgo.medio,
        revertible=True,
    ),
    Herramienta(
        "parar_simulacion",
        "accion",
        "PROPONE parar la simulación de tráfico en curso. No la ejecuta: muestra una tarjeta para que el operador la apruebe.",
        SinArgs,
        lambda a: "/api/seguridad_ue/simulador/parar",
        titulo=lambda a: "Parar la simulación de tráfico",
        riesgo=lambda a: Riesgo.bajo,
        revertible=False,
    ),
    Herramienta(
        "actuar_sobre_ue",
        "accion",
        "PROPONE limitar, bloquear o liberar un UE. Úsala siempre que el operador lo pida. Antes de crear la "
        "tarjeta se comprueba qué recomiendan las reglas de seguridad; si no recomiendan esa acción, te lo dirá: "
        "pregunta entonces al operador y, solo si lo confirma, vuelve a llamarla con forzar=true. No lo ejecuta: "
        "muestra una tarjeta para que el operador lo apruebe.",
        ArgsAccionUE,
        lambda a: f"/api/seguridad_ue/acciones/{_q(a.accion)}?"
        + urlencode({"ue": a.ue, **({"forzar": "true"} if a.forzar else {})}),
        titulo=lambda a: f"{TITULOS_UE[a.accion]} {a.ue}" + (" (forzado)" if a.forzar else ""),
        riesgo=lambda a: Riesgo.alto if a.forzar else _riesgo_ue(a),
        revertible=True,
        revisar="revisar_accion_ue",
    ),
]

POR_NOMBRE = {h.nombre: h for h in HERRAMIENTAS}


class ErrorHerramienta(Exception):
    """Herramienta desconocida o argumentos no válidos. El mensaje se devuelve al modelo."""


def validar(nombre: str, args: dict | None) -> tuple[Herramienta, _Args]:
    herramienta = POR_NOMBRE.get(nombre)
    if herramienta is None:
        raise ErrorHerramienta(f"La herramienta «{nombre}» no existe. Disponibles: {', '.join(POR_NOMBRE)}.")
    try:
        return herramienta, herramienta.args.model_validate(args or {})
    except ValidationError as error:
        detalle = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'args'}: {e['msg']}" for e in error.errors())
        raise ErrorHerramienta(f"Argumentos no válidos para «{nombre}»: {detalle}") from error


def esquema(herramienta: Herramienta) -> dict:
    """La herramienta en el formato de «function calling» que entienden Ollama y LangChain."""
    parametros = herramienta.args.model_json_schema()
    parametros.pop("title", None)
    for propiedad in parametros.get("properties", {}).values():
        propiedad.pop("title", None)
    return {
        "type": "function",
        "function": {"name": herramienta.nombre, "description": herramienta.descripcion, "parameters": parametros},
    }


def esquemas() -> list[dict]:
    return [esquema(h) for h in HERRAMIENTAS]


# --- Compactar resultados -----------------------------------------------------------------------

MAX_ELEMENTOS = 25


def _es_serie(valor: Any) -> bool:
    """Lista de puntos de una gráfica: [{ts, value}, …]."""
    return (
        isinstance(valor, list)
        and len(valor) > 0
        and all(isinstance(p, dict) and set(p) == {"ts", "value"} for p in valor)
    )


def resumir_serie(puntos: list[dict]) -> dict:
    """Una gráfica resumida en cifras: el modelo no necesita cada punto, pero sí la evolución."""
    valores = [p["value"] for p in puntos if isinstance(p["value"], (int, float))]
    resumen = {"puntos": len(puntos), "desde": puntos[0]["ts"], "hasta": puntos[-1]["ts"]}
    if valores:
        resumen.update(
            inicial=round(valores[0], 2),
            final=round(valores[-1], 2),
            min=round(min(valores), 2),
            max=round(max(valores), 2),
            media=round(sum(valores) / len(valores), 2),
        )
    return resumen


# Los estados, como los nombra la interfaz (frontend/js/core/status.js). Si el modelo los ve en inglés,
# los repite en inglés aunque se le pida lo contrario.
ESTADOS = {
    "ok": "correcto",
    "warning": "aviso",
    "serious": "grave",
    "critical": "crítico",
    "nodata": "sin datos",
    "na": "no aplica",
}
CLAVES_ESTADO = {"state", "estado"}


def compactar(valor: Any, raiz: bool = True) -> Any:
    """Reduce un resultado de la API sin perder información útil para el modelo:
    - las series de las gráficas se resumen (inicial, final, mínimo, máximo, media);
    - en cada métrica se quitan «ts» y «source», que repiten los de la raíz;
    - los números se redondean y las listas largas se recortan.
    Los null se conservan: significan «no se pudo comprobar», no «no»."""
    if _es_serie(valor):
        return resumir_serie(valor)
    if isinstance(valor, dict):
        return _compactar_dict(valor, raiz)
    if isinstance(valor, list):
        return _compactar_lista(valor)
    if isinstance(valor, float):
        return int(valor) if valor.is_integer() else round(valor, 2)  # «8 UEs», no «8.0 UEs»
    return valor


def _compactar_dict(valor: dict, raiz: bool) -> dict:
    metrica = not raiz and "value" in valor and "state" in valor
    return {
        k: _compactar_campo(k, v)
        for k, v in valor.items()
        if not (metrica and k in ("ts", "source"))  # repiten los de la raíz
    }


def _compactar_campo(clave: str, valor: Any) -> Any:
    if clave in CLAVES_ESTADO and valor in ESTADOS:
        return ESTADOS[valor]
    if clave == "counts" and isinstance(valor, dict):  # recuento por estado del aviso global
        return {ESTADOS.get(e, e): n for e, n in valor.items()}
    return compactar(valor, raiz=False)


def _compactar_lista(valor: list) -> list:
    recortada = [compactar(v, raiz=False) for v in valor[:MAX_ELEMENTOS]]
    if len(valor) > MAX_ELEMENTOS:
        recortada.append(f"… y {len(valor) - MAX_ELEMENTOS} más")
    return recortada


# --- Ejecución ----------------------------------------------------------------------------------


def cliente_interno(app) -> httpx.AsyncClient:
    """Cliente que llama a la propia app en proceso, como si fuera la interfaz desde este equipo, con el token de
    acciones: las acciones aprobadas por el operador pasan por las mismas comprobaciones que las de la pantalla."""
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 0)),
        base_url="http://127.0.0.1",
        headers={"X-Nemotel-Token": token_actual()},  # X-Nemotel la añade cada acción aprobada (ejecutar)
        timeout=30,
    )


def _detalle(respuesta: httpx.Response) -> str:
    try:
        detalle = respuesta.json().get("detail")
    except (ValueError, AttributeError):
        detalle = None
    if isinstance(detalle, list):
        detalle = "; ".join(str(d.get("msg", d)) for d in detalle)
    return str(detalle or respuesta.reason_phrase or "sin detalle")


def resumen_salud(datos: Any) -> dict | None:
    """Lo que necesita la tarjeta de estado del chat, del snapshot de Salud (estados sin traducir:
    la interfaz los pinta con sus colores e iconos)."""
    try:
        general = datos["overview"]["global_status"]
        return {
            "estado": general["state"],
            "titular": general["headline"],
            "detalle": general.get("detail"),
            "elementos": [
                {"id": c["id"], "titulo": c["title"], "estado": c["state"]} for c in datos["overview"]["cards"]
            ],
            "fuente": datos.get("source"),
            "ts": datos.get("ts"),
        }
    except (KeyError, TypeError):
        return None


async def consultar(cliente: httpx.AsyncClient, herramienta: Herramienta, args: _Args) -> tuple[str, dict | None]:
    """Ejecuta una herramienta de lectura: el texto para el modelo y, si la herramienta lo tiene, el
    artefacto para la interfaz."""
    assert herramienta.tipo == "lectura"
    try:
        respuesta = await cliente.get(herramienta.ruta(args), headers={"Accept": "application/json"})
    except httpx.HTTPError as error:
        return f"Error: no se pudo consultar ({error}).", None
    if respuesta.status_code >= 400:
        return f"Error {respuesta.status_code}: {_detalle(respuesta)}", None
    crudo = respuesta.json()
    datos = compactar(crudo)
    if herramienta.nulos and isinstance(datos, dict):
        datos = {k: herramienta.nulos if v is None else v for k, v in datos.items()}
    artefacto = herramienta.artefacto(crudo) if herramienta.artefacto else None
    return json.dumps(datos, ensure_ascii=False, separators=(",", ":")), artefacto


async def leer(cliente: httpx.AsyncClient, herramienta: Herramienta, args: _Args) -> str:
    """Ejecuta una herramienta de lectura y devuelve el resultado como texto para el modelo."""
    texto, _artefacto = await consultar(cliente, herramienta, args)
    return texto


async def ejecutar(cliente: httpx.AsyncClient, herramienta: Herramienta, args: _Args) -> tuple[bool, str]:
    """Ejecuta una acción YA APROBADA por el operador. Solo la llama el router tras la aprobación."""
    assert herramienta.tipo == "accion"
    try:
        respuesta = await cliente.post(
            herramienta.ruta(args), headers={"Accept": "application/json", "X-Nemotel": "1"}
        )
    except httpx.HTTPError as error:
        return False, f"No se pudo ejecutar ({error})."
    if respuesta.status_code >= 400:
        return False, f"Error {respuesta.status_code}: {_detalle(respuesta)}"
    cuerpo = respuesta.json()
    return bool(cuerpo.get("ok", True)), str(cuerpo.get("mensaje", "hecho"))


def proponer(
    herramienta: Herramienta, args: _Args, propuesta_id: str, hilo_id: str, aviso: str | None = None
) -> Propuesta:
    assert herramienta.tipo == "accion" and herramienta.titulo and herramienta.riesgo
    return Propuesta(
        aviso=aviso,
        id=propuesta_id,
        hilo_id=hilo_id,
        herramienta=herramienta.nombre,
        titulo=herramienta.titulo(args),
        parametros=args.model_dump(),
        riesgo=herramienta.riesgo(args),
        revertible=herramienta.revertible,
        ts=datetime.now(timezone.utc),
    )


# --- Comprobación previa de las acciones sobre un UE --------------------------------------------


@dataclass(frozen=True)
class Revision:
    procede: bool
    mensaje: str | None = None  # si no procede: lo que se le dice al modelo (no se crea tarjeta)
    aviso: str | None = None  # si procede forzada: lo que se muestra en la tarjeta


def marca_no_recomendada(accion: str, ue: str) -> str:
    """Señal en la respuesta de la herramienta: el agente ya avisó de que la acción no está recomendada."""
    return f"[no-recomendada {accion} {ue}]"


async def revisar(cliente: httpx.AsyncClient, herramienta: Herramienta, args: _Args, anteriores: list[str]) -> Revision:
    """Comprueba si la acción procede antes de crear la tarjeta (si la herramienta lo pide)."""
    if not herramienta.revisar:
        return Revision(True)
    return await globals()[herramienta.revisar](cliente, args, anteriores)


def _impedimento(control: dict, modo: dict, respuesta: httpx.Response, args: ArgsAccionUE) -> str | None:
    """Por qué no se puede ni proponer la acción (control desactivado, «solo avisar», UE inexistente…)."""
    sin_tarjeta = "No se ha creado ninguna tarjeta: explícaselo al operador."
    if not control.get("habilitado"):
        return (f"No se puede {args.accion} {args.ue}: el control del laboratorio está desactivado "
                f"({control.get('motivo')}). {sin_tarjeta}")
    if modo.get("modo") == "avisar":
        return f"No se puede {args.accion} {args.ue}: la política de Seguridad UE es «solo avisar». {sin_tarjeta}"
    if respuesta.status_code == 404:
        return f"El UE «{args.ue}» no existe. Consulta panorama_seguridad para ver los identificadores."
    if respuesta.status_code >= 400:
        return f"No se pudo comprobar el UE: Error {respuesta.status_code}: {_detalle(respuesta)}"
    return None


def _lo_recomendado(ue: dict) -> str:
    """La acción que recomiendan las reglas para el UE, en una frase para el modelo."""
    rec = ue.get("recomendacion")
    if not rec:
        return f"ninguna acción (el UE está «{ue.get('seguridad')}»)"
    motivo = rec.get("motivo", "").rstrip(". ")
    return f"«{rec['accion']}» ({motivo[:1].lower() + motivo[1:]})" if motivo else f"«{rec['accion']}»"


def _revisar_recomendada(rec: dict, args: ArgsAccionUE) -> Revision:
    if not rec.get("ejecutable"):
        return Revision(
            False,
            f"Las reglas recomiendan «{args.accion}» para {args.ue}, pero ahora no se puede ejecutar: "
            f"{rec.get('nota')}. No se ha creado ninguna tarjeta: explícaselo al operador.",
        )
    args.forzar = False  # recomendada: tarjeta normal aunque el modelo pidiera forzar
    return Revision(True)


def _revisar_no_recomendada(ue: dict, args: ArgsAccionUE, anteriores: list[str]) -> Revision:
    """Una acción que las reglas no recomiendan: primero se avisa al operador; solo tras ese aviso se
    acepta forzarla, y la tarjeta lo dice."""
    actual = _lo_recomendado(ue)
    marca = marca_no_recomendada(args.accion, args.ue)
    if not args.forzar:
        return Revision(
            False,
            f"{marca} Las reglas de seguridad NO recomiendan «{args.accion}» para {args.ue}: recomiendan {actual}. "
            "No se ha creado ninguna tarjeta. Díselo al operador y pregúntale si quiere hacerlo de todos modos, "
            "sin mencionarle detalles internos como «forzar». Solo si lo confirma expresamente, vuelve a llamar "
            "a actuar_sobre_ue con forzar=true.",
        )
    if not any(marca in texto for texto in anteriores):
        return Revision(
            False,
            "Antes de forzar una acción hay que comprobar la recomendación y avisar al operador: vuelve a llamar "
            "a actuar_sobre_ue sin forzar.",
        )
    return Revision(True, aviso=f"Las reglas no recomiendan esta acción; recomiendan {actual}. La ha pedido el operador.")


async def revisar_accion_ue(cliente: httpx.AsyncClient, args: ArgsAccionUE, anteriores: list[str]) -> Revision:
    """Antes de proponer limitar, bloquear o liberar un UE:

    1. que se pueda ejecutar (control activado y política distinta de «solo avisar»); si no, no hay tarjeta;
    2. que el UE exista;
    3. que sea lo que recomiendan las reglas. Si no lo es, se avisa al modelo para que pregunte al
       operador. Solo si en esta conversación ya se avisó (`anteriores`) se acepta forzar=true, y la
       tarjeta lleva el aviso.
    """
    try:
        control = (await cliente.get("/api/seguridad_ue/control")).json()
        modo = (await cliente.get("/api/seguridad_ue/modo")).json()
        respuesta = await cliente.get(f"/api/seguridad_ue/ues/{_q(args.ue)}")
    except (httpx.HTTPError, ValueError) as error:
        return Revision(False, f"No se pudo comprobar el UE ({error}). No se ha creado ninguna tarjeta.")
    if (motivo := _impedimento(control, modo, respuesta, args)) is not None:
        return Revision(False, motivo)
    ue = respuesta.json()
    rec = ue.get("recomendacion")
    if rec and rec.get("accion") == args.accion:
        return _revisar_recomendada(rec, args)
    return _revisar_no_recomendada(ue, args, anteriores)
