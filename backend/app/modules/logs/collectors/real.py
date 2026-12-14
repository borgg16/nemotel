"""Fuente real: los ficheros de ~/arm/Logs, `docker logs` del core y tshark para las capturas."""

from datetime import datetime, timezone

from ....core.estado import Estado
from .. import capturas as cap
from .. import fuentes as fu
from .. import incremental, lectura, parsers
from ..filtros import Criterio, capa_en
from ..motor import componer
from ..schemas import DetallePaquete, EstadoLectura, Evento, Eventos, Fuentes, Paquetes

LINEAS_CORE_MAX = 20000
CONSOLA_UE_BYTES = 256 * 1024


def _ahora(ahora: datetime | None) -> datetime:
    return ahora or datetime.now(timezone.utc)


def fuentes(ahora: datetime | None = None, env=None) -> Fuentes:
    registros, capturas, ues = fu.descubrir(env)
    resumenes = []
    for ue in ues:
        consola = next((d for d in registros if d.fuente.id == f"ue.{ue.id}.consola"), None)
        lineas = None
        if consola and consola.fuente.disponible and consola.ruta:
            try:
                lineas = lectura.leer_cola(consola.ruta, CONSOLA_UE_BYTES).lineas
            except OSError:
                lineas = None
        resumenes.append(parsers.resumen_ue(ue.id, ue.imsi, lineas))
    return Fuentes(
        ts=_ahora(ahora),
        source="real",
        registros=[d.fuente for d in registros],
        capturas=[d.fuente for d in capturas],
        ues=resumenes,
        tshark=cap.version(),
    )


def _constructor(d: fu.Definicion, descartar: tuple[str, ...]):
    f = d.fuente
    if d.formato == "srsran":
        filtro = (lambda capa: capa_en(capa, descartar)) if descartar else None
        return lambda lineas, pos: parsers.eventos_srsran(lineas, f.id, f.bloque, posiciones=pos, descartar=filtro)
    if d.formato == "control":
        return lambda lineas, pos: parsers.eventos_control(lineas, f.id, posiciones=pos)
    return lambda lineas, pos: parsers.eventos_consola(lineas, f.id, f.bloque, posiciones=pos)


def _leer(d: fu.Definicion, max_bytes: int, descartar: tuple[str, ...], ahora: datetime) -> tuple[list[Evento], EstadoLectura]:
    f = d.fuente
    if d.formato == "open5gs":
        try:
            lineas = lectura.logs_contenedor(d.contenedor or "open5gs_5gc", min(LINEAS_CORE_MAX, max(200, max_bytes // 150)))
        except RuntimeError as exc:
            return [], EstadoLectura(fuente=f.id, estado=Estado.nodata, detalle=str(exc))
        eventos = parsers.eventos_open5gs(lineas, f.id, ahora=ahora)
        leidos = sum(len(x) + 1 for x in lineas)
    else:
        if not f.disponible or d.ruta is None:
            return [], EstadoLectura(fuente=f.id, estado=f.estado, detalle=f.detalle)
        clave = (d.formato, f.id, descartar if d.formato == "srsran" else ())
        try:
            eventos, leidos, _desde_inicio = incremental.leer(d.ruta, max_bytes, clave, _constructor(d, descartar))
        except OSError as exc:
            return [], EstadoLectura(fuente=f.id, estado=Estado.nodata, detalle=f"No se pudo leer: {exc.strerror or exc}")
    fechas = [e.ts for e in eventos if e.ts]
    return eventos, EstadoLectura(
        fuente=f.id,
        estado=Estado.ok,
        detalle=None if eventos else "Sin líneas en lo leído",
        leidos_bytes=leidos,
        desde=min(fechas) if fechas else None,
    )


def eventos(
    ids: list[str] | None,
    criterio: Criterio,
    *,
    limite: int,
    max_bytes: int,
    agrupar: bool,
    filtro_id: str | None = None,
    ahora: datetime | None = None,
    env=None,
) -> Eventos:
    """Eventos de las fuentes pedidas (por defecto, todos los registros salvo las consolas)."""
    ahora = _ahora(ahora)
    registros, _capturas, _ues = fu.descubrir(env)
    por_id = {d.fuente.id: d for d in registros}
    if ids:
        primer_ue = next((k for k, d in por_id.items() if d.fuente.bloque == "ue" and d.fuente.tipo == "log"), None)
        normalizados = [primer_ue if (i == "ue" and primer_ue) else i for i in ids]
        desconocidas = [i for i in normalizados if i not in por_id]
        if desconocidas:
            raise fu.Desconocida(", ".join(desconocidas))
        elegidas = [por_id[i] for i in dict.fromkeys(normalizados)]
    else:
        elegidas = [d for d in registros if d.fuente.tipo != "consola"]
    # Un filtro rápido de un bloque (p. ej. «Acciones del operador») solo necesita leer ese bloque.
    if criterio.rapido.bloques:
        elegidas = [d for d in elegidas if d.fuente.bloque in criterio.rapido.bloques]
    todos: list[Evento] = []
    lecturas: list[EstadoLectura] = []
    for d in elegidas:
        evs, est = _leer(d, max_bytes, criterio.descartables(), ahora)
        todos += evs
        lecturas.append(est)
    return componer(todos, lecturas, criterio, limite=limite, agrupar=agrupar, source="real", filtro_id=filtro_id, ahora=ahora)


def _captura(captura_id: str, env=None) -> fu.Definicion:
    _registros, capturas, _ues = fu.descubrir(env)
    for d in capturas:
        if d.fuente.id == captura_id:
            return d
    raise fu.Desconocida(captura_id)


def paquetes(captura_id: str, filtro_ws: str | None, *, limite: int, filtro_id: str | None = None, ahora: datetime | None = None, env=None) -> Paquetes:
    d = _captura(captura_id, env)
    f = d.fuente
    base = dict(ts=_ahora(ahora), source="real", captura=f, filtro=filtro_id, filtro_wireshark=filtro_ws)
    if not f.disponible or d.ruta is None:
        return Paquetes(**base, paquetes=[], truncado=False, aviso=f.detalle)
    orden = cap.orden_wireshark(d.ruta, filtro_ws)
    if f.tamano_bytes == 0:
        return Paquetes(**base, paquetes=[], truncado=False, aviso=f.detalle, orden_wireshark=orden)
    lista, truncado, aviso = cap.paquetes(d.ruta, filtro_ws, limite)
    return Paquetes(**base, paquetes=lista, truncado=truncado, aviso=aviso, orden_wireshark=orden)


def detalle(captura_id: str, numero: int, env=None) -> DetallePaquete:
    d = _captura(captura_id, env)
    if not d.fuente.disponible or d.ruta is None:
        raise cap.ErrorCaptura(d.fuente.detalle or "La captura no está disponible")
    return DetallePaquete(captura=captura_id, numero=numero, texto=cap.detalle(d.ruta, numero))
