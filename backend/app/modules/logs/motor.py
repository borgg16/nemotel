"""Lo que hacen igual las dos fuentes de datos (real y de ejemplo): juntar, filtrar, contar y agrupar."""

from datetime import datetime, timezone

from .filtros import Criterio
from .parsers import agrupar as unir
from .schemas import ORDEN_NIVEL, EstadoLectura, Evento, Eventos

_MIN = datetime.min.replace(tzinfo=timezone.utc)
CAPAS_MAX = 60


def componer(
    eventos: list[Evento],
    lecturas: list[EstadoLectura],
    criterio: Criterio,
    *,
    limite: int,
    agrupar: bool,
    source: str,
    filtro_id: str | None,
    ahora: datetime,
) -> Eventos:
    """Eventos de varias fuentes → la respuesta de /eventos, del más reciente al más antiguo."""
    # Orden cronológico estable: dentro de una fuente se respeta el orden del fichero.
    eventos = sorted(eventos, key=lambda e: e.ts or _MIN)

    recuento = {nivel: 0 for nivel in ORDEN_NIVEL}
    capas: dict[str, int] = {}
    elegidos: list[Evento] = []
    for e in eventos:
        if e.capa:
            capas[e.capa] = capas.get(e.capa, 0) + 1
        if not criterio.admite(e, con_nivel=False):
            continue
        recuento[e.nivel] += 1
        if criterio.admite(e):
            elegidos.append(e)

    if agrupar:
        elegidos = unir(elegidos)
    coincidencias = len(elegidos)
    elegidos.reverse()
    return Eventos(
        ts=ahora,
        source=source,
        filtro=filtro_id,
        eventos=elegidos[:limite],
        recuento=recuento,
        capas=[c for c, _ in sorted(capas.items(), key=lambda x: -x[1])[:CAPAS_MAX]],
        coincidencias=coincidencias,
        truncado=coincidencias > limite,
        lecturas=lecturas,
    )
