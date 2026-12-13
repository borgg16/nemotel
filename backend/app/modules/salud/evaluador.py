"""Evaluador de estados: convierte un valor y sus límites en un estado, y agrega estados.

Son funciones puras (sin red ni ficheros), por eso se prueban a fondo en tests/test_evaluador.py.
El estado lo calcula siempre el servidor; la interfaz solo lo pinta.
"""

import operator
from collections import Counter
from collections.abc import Iterable

from ...core.estado import Estado
from .umbrales import Limites

# Gravedad de cada estado, de menor a mayor. «sin datos» pesa más que «correcto»: un sistema
# del que no sabemos nada no se presenta como sano. «no aplica» no cuenta.
ORDEN: dict[Estado, int] = {
    Estado.na: -1,
    Estado.ok: 0,
    Estado.nodata: 1,
    Estado.warning: 2,
    Estado.serious: 3,
    Estado.critical: 4,
}


def evaluar(valor: float | None, limites: Limites | None) -> Estado:
    """Estado de un valor frente a sus límites.

    - Sin valor → «sin datos» (nunca «correcto»).
    - Sin límites → «correcto» si hay valor: no hay nada con lo que compararlo.
    - Sentido «alto»: crítico con valor >= crit; aviso con valor >= warn.
    - Sentido «bajo»: crítico con valor <= crit; aviso con valor <= warn.
    """
    if valor is None:
        return Estado.nodata
    if limites is None:
        return Estado.ok
    supera = operator.le if limites.sentido == "bajo" else operator.ge
    for limite, estado in ((limites.crit, Estado.critical), (limites.warn, Estado.warning)):
        if limite is not None and supera(valor, limite):
            return estado
    return Estado.ok


def peor(estados: Iterable[Estado]) -> Estado:
    """El estado más grave de un conjunto. Un conjunto vacío es «sin datos»."""
    lista = list(estados)
    if not lista:
        return Estado.nodata
    return max(lista, key=lambda e: ORDEN[e])


def recuento(estados: Iterable[Estado]) -> dict[Estado, int]:
    """Cuántos hay de cada estado, sin contar los «no aplica» y sin los que tienen cero."""
    cuenta = Counter(e for e in estados if e is not Estado.na)
    return {e: cuenta[e] for e in ORDEN if cuenta.get(e)}
