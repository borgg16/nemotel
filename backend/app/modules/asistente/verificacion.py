"""Verificación del efecto de una acción aprobada.

Las acciones se ejecutan en segundo plano y la ruta responde enseguida; el resultado llega después:

  - arrancar y parar el laboratorio (módulo Laboratorio, scripts/lab.sh en una terminal que pide la
    contraseña de sudo): GET /api/laboratorio/estado (`ocupado`, `progreso`, core, gNB, N2, UE);
  - el simulador y las acciones sobre un UE (Seguridad UE): GET /api/seguridad_ue/control y la ficha del UE.

Por eso, tras aprobar una acción, el asistente no se fía de esa primera respuesta:

  1. espera a que termine (`ocupado` vuelve a false), con un tiempo máximo por acción (con el tiempo
     de escribir la contraseña);
  2. mira si terminó con error;
  3. comprueba que se ve el efecto esperado: gNB en marcha y con enlace N2, UE limitado o bloqueado,
     simulador activo…

Lo decide el código, no el modelo, así que vale igual en cualquier nivel del continuo. El resultado se
muestra en la tarjeta de la acción, queda en la auditoría y el modelo lo explica.
"""

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass

import httpx

INTERVALO = 2.0  # segundos entre comprobaciones
MARGEN = 15.0  # segundos para que se vea el efecto una vez terminada la acción


@dataclass(frozen=True)
class Verificacion:
    estado: str  # verificada | no_verificada | error | sin_verificar
    detalle: str


@dataclass(frozen=True)
class Comprobacion:
    """Qué hay que ver para dar una acción por hecha."""

    fuente: str  # laboratorio, control, ue o config: de dónde se lee el efecto (RUTAS)
    condicion: Callable[[dict], bool]
    hecho: str  # cómo se describe si se cumple
    pendiente: str  # y si no
    espera_laboratorio: float  # segundos máximos esperando a que la acción termine (0: no espera)
    pendiente_si: Callable[[dict], bool] = lambda e: bool(e.get("ocupado"))  # ¿sigue en curso?
    error_si: Callable[[dict], str | None] | None = None  # el error con el que terminó (None: el general)


CLAVE = 180  # segundos de más para escribir la contraseña de sudo en la terminal del laboratorio


def _control(accion: str) -> Comprobacion | None:
    """Acciones del módulo Laboratorio: el efecto se ve en GET /api/laboratorio/estado."""

    def c(condicion, hecho, pendiente, espera):
        return Comprobacion("laboratorio", condicion, hecho, pendiente, espera + CLAVE)

    def todo_en_marcha(e):
        return e.get("core") is True and e.get("gnb") is True and e.get("n2") is True and e.get("ue") is True

    def todo_parado(e):
        return e.get("core") is False and e.get("gnb") is False and e.get("ue") is False

    def gnb_con_n2(e):
        return e.get("gnb") is True and e.get("n2") is True

    return {
        "iniciar_core": c(lambda e: e.get("core") is True, "el core está en marcha", "el core no aparece en marcha", 300),
        "parar_core": c(lambda e: e.get("core") is False, "el core está parado", "el core sigue en marcha", 120),
        "reiniciar_core": c(lambda e: e.get("core") is True, "el core ha vuelto a arrancar",
                            "el core no ha vuelto a arrancar", 420),
        "iniciar_gnb": c(gnb_con_n2, "el gNB está en marcha y con enlace N2 con el AMF",
                         "el gNB no está en marcha con enlace N2", 150),
        "reiniciar_gnb": c(gnb_con_n2, "el gNB ha vuelto a arrancar con enlace N2 con el AMF",
                           "el gNB no ha vuelto con enlace N2", 240),
        "parar_gnb": c(lambda e: e.get("gnb") is False, "el gNB está parado", "el gNB sigue en marcha", 60),
        "iniciar_ue": c(lambda e: e.get("ue") is True, "el UE está en marcha", "el UE no aparece en marcha", 240),
        "reiniciar_ue": c(lambda e: e.get("ue") is True, "el UE ha vuelto a arrancar", "el UE no ha vuelto a arrancar", 240),
        "parar_ue": c(lambda e: e.get("ue") is False, "el UE está parado", "el UE sigue en marcha", 60),
        "iniciar_ues": c(lambda e: e.get("ue") is True, "los UEs están en marcha", "ningún UE aparece en marcha", 300),
        "parar_ues": c(lambda e: e.get("ue") is False, "los UEs están parados", "algún UE sigue en marcha", 120),
        "iniciar_todo": c(todo_en_marcha, "el core, el gNB (con enlace N2) y los UEs están en marcha",
                          "el laboratorio no está entero en marcha", 600),
        "reiniciar_todo": c(todo_en_marcha, "el laboratorio ha vuelto a arrancar entero",
                            "el laboratorio no ha vuelto a arrancar entero", 720),
        "parar_todo": c(todo_parado, "el core, el gNB y los UEs están parados", "algo del laboratorio sigue en marcha", 240),
    }.get(accion)


def _config_aplicada(args: dict) -> Callable[[dict], bool]:
    from .configuracion import ErrorConfiguracion, parametro

    def condicion(datos: dict) -> bool:
        try:
            p = parametro(args.get("elemento", ""), args.get("parametro", ""))
            actual = datos["elementos"][args["elemento"]]["valores"][args["parametro"]]
            return p.igual(actual, p.validar(args.get("valor", "")))
        except (ErrorConfiguracion, KeyError, TypeError, ValueError):
            return False

    return condicion


def comprobacion_para(herramienta: str, args: dict) -> Comprobacion | None:
    """Qué comprobar tras una acción (None: no tiene un efecto que se pueda observar)."""
    if herramienta == "cambiar_configuracion":
        return Comprobacion(
            "config", _config_aplicada(args),
            f"el fichero de {args.get('elemento')} tiene {args.get('parametro')} = {args.get('valor')}",
            f"el fichero de {args.get('elemento')} no tiene el valor nuevo", 0,
        )
    if herramienta == "controlar_laboratorio":
        return _control(args.get("accion", ""))
    if herramienta == "simular_trafico":
        return Comprobacion(
            "control",
            lambda e: e.get("simulador_activo") is True and e.get("simulador_fase") != "esperando_clave",
            "la simulación está en marcha", "el simulador no aparece activo", CLAVE,
            # Sin sudo en el portal, antes hay que escribir la contraseña en la terminal que se abre
            pendiente_si=lambda e: e.get("simulador_fase") == "esperando_clave",
            error_si=lambda e: (e.get("simulador_mensaje") or "error") if e.get("simulador_fase") == "error" else None,
        )
    if herramienta == "parar_simulacion":
        return Comprobacion(
            "control", lambda e: e.get("simulador_activo") is False, "la simulación está parada",
            "el simulador sigue activo", 0,
        )
    if herramienta == "actuar_sobre_ue":
        ue, accion = args.get("ue"), args.get("accion")
        if accion == "limitar":
            return Comprobacion("ue", lambda u: u.get("limitado") is True, f"{ue} tiene la subida limitada",
                                f"{ue} no aparece limitado", 60 + CLAVE)
        if accion == "bloquear":
            return Comprobacion("ue", lambda u: u.get("seguridad") == "bloqueado", f"{ue} está bloqueado",
                                f"{ue} no aparece bloqueado", 60 + CLAVE)
        if accion == "liberar":
            return Comprobacion(
                "ue",
                lambda u: u.get("seguridad") != "bloqueado" and u.get("limitado") is not True,
                f"{ue} ya no está bloqueado ni limitado",
                f"{ue} sigue bloqueado o limitado",
                240 + CLAVE,
            )
    return None


RUTAS = {
    "laboratorio": "/api/laboratorio/estado",
    "control": "/api/seguridad_ue/control",
    "config": "/api/asistente/configuracion",
}


def _ruta(comprobacion: Comprobacion, args: dict) -> str:
    return RUTAS.get(comprobacion.fuente) or f"/api/seguridad_ue/ues/{args.get('ue')}"


def _error(fuente: str, estado: dict) -> str | None:
    """El error con el que terminó la última acción, o None."""
    if fuente == "laboratorio":
        return (estado.get("mensaje") or "error") if estado.get("progreso") == "error" else None
    mensaje = estado.get("mensaje") or ""
    return mensaje if ": error:" in mensaje or mensaje.startswith("error:") else None


async def _leer(cliente: httpx.AsyncClient, ruta: str) -> dict | None:
    try:
        respuesta = await cliente.get(ruta, headers={"Accept": "application/json"})
    except httpx.HTTPError:
        return None
    return respuesta.json() if respuesta.status_code < 400 else None


async def verificar(
    cliente: httpx.AsyncClient,
    herramienta: str,
    args: dict,
    esperar: Callable = asyncio.sleep,
    reloj: Callable[[], float] = time.monotonic,
) -> Verificacion:
    """Espera a que termine la acción y comprueba su efecto."""
    comprobacion = comprobacion_para(herramienta, args)
    if comprobacion is None:
        return Verificacion("sin_verificar", "esta acción no tiene un efecto que se pueda comprobar desde aquí")

    # 1. Esperar a que termine la acción (se ejecuta en segundo plano)
    ruta_espera = RUTAS["laboratorio" if comprobacion.fuente == "laboratorio" else "control"]
    if comprobacion.espera_laboratorio:
        control = await _leer(cliente, ruta_espera)
        limite = reloj() + comprobacion.espera_laboratorio
        while control and comprobacion.pendiente_si(control) and reloj() < limite:
            await esperar(INTERVALO)
            control = await _leer(cliente, ruta_espera)
        if control and comprobacion.pendiente_si(control):
            return Verificacion(
                "no_verificada",
                f"la acción sigue en curso tras {comprobacion.espera_laboratorio:.0f} s ({control.get('mensaje') or control.get('simulador_mensaje') or 'sin mensaje'})",
            )
        error_de = comprobacion.error_si or (lambda e: _error(comprobacion.fuente, e))
        if control and (error := error_de(control)):
            return Verificacion("error", f"el laboratorio informa de un error: {error}")

    # 2. Comprobar el efecto (puede tardar un poco en verse)
    ruta = _ruta(comprobacion, args)
    limite = reloj() + MARGEN
    while True:
        datos = await _leer(cliente, ruta)
        if datos is not None and comprobacion.condicion(datos):
            return Verificacion("verificada", comprobacion.hecho)
        if reloj() >= limite:
            break
        await esperar(INTERVALO)
    if datos is None:
        return Verificacion("sin_verificar", "no se ha podido consultar el estado para comprobarlo")
    return Verificacion("no_verificada", comprobacion.pendiente)
