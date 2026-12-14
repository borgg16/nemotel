"""Ejecución de un plan de varias acciones (herramienta plan_de_acciones), ya aprobado por el operador.

Los pasos se ejecutan en orden y cada uno se verifica (verificacion.py) antes de pasar al siguiente:
iniciar el gNB no tiene sentido si el core no ha llegado a arrancar. Si un paso falla, termina con error
o no se ve su efecto, el plan se detiene y los pasos que quedan se marcan como omitidos.
"""

from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass

import httpx

from .herramientas import ArgsPlan, pasos_de
from .schemas import PasoPlan
from .verificacion import Verificacion

# Cómo acaba un paso que se da por bueno (se sigue con el siguiente)
BUENOS = ("verificada", "sin_verificar")


@dataclass
class ResultadoPlan:
    ok: bool  # se ejecutaron todos los pasos y ninguno falló
    resultado: str  # resumen para la auditoría y el modelo
    verificacion: str  # verificada | sin_verificar | no_verificada | error
    detalle: str


async def ejecutar_plan(
    cliente: httpx.AsyncClient,
    args: ArgsPlan,
    pasos: list[PasoPlan],
    ejecutar: Callable[..., Awaitable[tuple[bool, str]]],
    verificar: Callable[..., Awaitable[Verificacion]],
) -> AsyncIterator[list[PasoPlan]]:
    """Ejecuta los pasos y devuelve su estado tras cada cambio (para la tarjeta)."""
    for i, (herramienta, paso_args) in enumerate(pasos_de(args)):
        pasos[i].estado = "en_curso"
        yield pasos
        ok, resultado = await ejecutar(cliente, herramienta, paso_args)
        if ok:
            v = await verificar(cliente, herramienta.nombre, paso_args.model_dump())
            pasos[i].estado, pasos[i].detalle = v.estado, v.detalle
        else:
            pasos[i].estado, pasos[i].detalle = "fallida", resultado
        if pasos[i].estado not in BUENOS:
            for resto in pasos[i + 1:]:
                resto.estado = "omitido"
            yield pasos
            return
        yield pasos


def resumir(pasos: list[PasoPlan]) -> ResultadoPlan:
    lineas = [f"{i}. {p.titulo}: {p.estado.replace('_', ' ')}" + (f" ({p.detalle})" if p.detalle else "")
              for i, p in enumerate(pasos, 1)]
    malo = next((p for p in pasos if p.estado not in BUENOS + ("omitido",)), None)
    completados = sum(p.estado in BUENOS for p in pasos)
    if malo is None:
        sin = [p for p in pasos if p.estado == "sin_verificar"]
        estado = "sin_verificar" if sin else "verificada"
        detalle = f"los {len(pasos)} pasos se han completado" + (
            f" ({len(sin)} sin poder comprobar su efecto)" if sin else " y se ha comprobado su efecto"
        )
        return ResultadoPlan(True, f"{detalle[0].upper()}{detalle[1:]}.\n" + "\n".join(lineas), estado, detalle)
    estado = "error" if malo.estado in ("error", "fallida") else "no_verificada"
    detalle = (
        f"el plan se ha detenido en el paso {pasos.index(malo) + 1} ({malo.titulo}): {malo.detalle or malo.estado}; "
        f"{completados} de {len(pasos)} pasos completados"
    )
    return ResultadoPlan(False, f"{detalle[0].upper()}{detalle[1:]}.\n" + "\n".join(lineas), estado, detalle)
