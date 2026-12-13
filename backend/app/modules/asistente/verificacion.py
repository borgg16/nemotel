"""Verificación del efecto de una acción aprobada.

Las acciones del laboratorio se ejecutan en segundo plano: la ruta de Seguridad UE responde enseguida
(«parar_gnb: en curso») y el resultado llega después a GET /api/seguridad_ue/control. Por eso, tras
aprobar una acción, el asistente no se fía de esa primera respuesta:

  1. espera a que el laboratorio termine (`ocupado` vuelve a false), con un tiempo máximo por acción;
  2. mira si terminó con error (el `mensaje` del laboratorio);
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

    fuente: str  # «control» (GET /control), «ue» (GET /ues/{id}) o «config» (GET /api/asistente/configuracion)
    condicion: Callable[[dict], bool]
    hecho: str  # cómo se describe si se cumple
    pendiente: str  # y si no
    espera_laboratorio: float  # segundos máximos esperando a que el laboratorio termine (0: no espera)


def _control(accion: str) -> Comprobacion | None:
    def c(condicion, hecho, pendiente, espera):
        return Comprobacion("control", condicion, hecho, pendiente, espera)

    return {
        "iniciar_core": c(lambda e: e.get("core") is True, "el core está en marcha", "el core no aparece en marcha", 300),
        "parar_core": c(lambda e: e.get("core") is False, "el core está parado", "el core sigue en marcha", 120),
        "iniciar_gnb": c(
            lambda e: e.get("gnb") is True and e.get("n2") is True,
            "el gNB está en marcha y con enlace N2 con el AMF",
            "el gNB no está en marcha con enlace N2",
            150,
        ),
        "reiniciar_gnb": c(
            lambda e: e.get("gnb") is True and e.get("n2") is True,
            "el gNB ha vuelto a arrancar con enlace N2 con el AMF",
            "el gNB no ha vuelto con enlace N2",
            240,
        ),
        "parar_gnb": c(lambda e: e.get("gnb") is False, "el gNB está parado", "el gNB sigue en marcha", 60),
        "iniciar_ue": c(
            lambda e: e.get("ue") is True and bool(e.get("ue_ip")),
            "el UE está registrado y tiene IP",
            "el UE no está registrado con IP",
            240,
        ),
        "reiniciar_ue": c(
            lambda e: e.get("ue") is True and bool(e.get("ue_ip")),
            "el UE se ha vuelto a registrar y tiene IP",
            "el UE no se ha vuelto a registrar con IP",
            240,
        ),
        "parar_ue": c(lambda e: e.get("ue") is False, "el UE está parado", "el UE sigue en marcha", 60),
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
            "control", lambda e: e.get("simulador_activo") is True, "la simulación está en marcha",
            "el simulador no aparece activo", 0,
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
                                f"{ue} no aparece limitado", 60)
        if accion == "bloquear":
            return Comprobacion("ue", lambda u: u.get("seguridad") == "bloqueado", f"{ue} está bloqueado",
                                f"{ue} no aparece bloqueado", 60)
        if accion == "liberar":
            return Comprobacion(
                "ue",
                lambda u: u.get("seguridad") != "bloqueado" and u.get("limitado") is not True,
                f"{ue} ya no está bloqueado ni limitado",
                f"{ue} sigue bloqueado o limitado",
                240,
            )
    return None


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

    # 1. Esperar a que el laboratorio termine la acción (se ejecuta en segundo plano)
    control = await _leer(cliente, "/api/seguridad_ue/control")
    if comprobacion.espera_laboratorio:
        limite = reloj() + comprobacion.espera_laboratorio
        while control and control.get("ocupado") and reloj() < limite:
            await esperar(INTERVALO)
            control = await _leer(cliente, "/api/seguridad_ue/control")
        if control and control.get("ocupado"):
            return Verificacion(
                "no_verificada",
                f"la acción sigue en curso tras {comprobacion.espera_laboratorio:.0f} s ({control.get('mensaje') or 'sin mensaje'})",
            )
        mensaje = (control or {}).get("mensaje") or ""
        if ": error:" in mensaje or mensaje.startswith("error:"):
            return Verificacion("error", f"el laboratorio informa de un error: {mensaje}")

    # 2. Comprobar el efecto (puede tardar un poco en verse)
    ruta = {
        "control": "/api/seguridad_ue/control",
        "ue": f"/api/seguridad_ue/ues/{args.get('ue')}",
        "config": "/api/asistente/configuracion",
    }[comprobacion.fuente]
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
