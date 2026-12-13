"""Interpretación de las líneas de cada registro y agrupación de repeticiones.

Formatos del laboratorio:
  - gNB (OCUDU) y UE (srsue), los dos de la familia srsRAN:
        2026-12-09T17:06:14.684439 [GNB     ] [W] CPU0 scaling governor is not set…
        2026-12-09T17:21:21.612184 [PHY     ] [I] [   906.6] PUCCH: rnti=0x4601 …
    Fecha en UTC, capa entre corchetes, nivel D/I/W/E y, a veces, el slot. Las líneas que no empiezan así
    (la configuración volcada al arrancar, los volcados hexadecimales) continúan el evento anterior.
  - Core (Open5GS, `docker logs`), con colores ANSI que se quitan:
        12/09 18:06:18.718: [upf] ERROR: Invalid packet [IP version:6…] (../src/upf/gtp-path.c:622)
    Fecha en hora local y sin año. Niveles FATAL, ERROR, WARNING, INFO, DEBUG, TRACE.
  - Consolas (lo que imprimen el gNB y el UE en su terminal): sin fecha ni nivel; se deduce del texto.
  - Control de NEMOTEL (`Logs/nemotel_control.log`):
        2026-12-09T17:05:26Z usuario=borgg16 accion=parar_ue resultado=ok UE ue1 detenido
"""

import hashlib
import re
from collections.abc import Iterable
from datetime import datetime, timezone

from ...core.estado import Estado
from .schemas import Evento, Hito, ResumenUE

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

SRSRAN = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?)\s+\[\s*(?P<capa>[^\]]+?)\s*\]\s+\[(?P<nivel>[DIWE])\]\s+"
    r"(?:\[\s*[\d.]+\]\s+)?(?P<msg>.*)$"
)
NIVEL_SRSRAN = {"D": "debug", "I": "info", "W": "warning", "E": "serious"}

OPEN5GS = re.compile(
    r"^(?P<ts>\d{2}/\d{2} \d{2}:\d{2}:\d{2}\.\d+):\s+\[(?P<capa>[^\]]+)\]\s+(?P<nivel>FATAL|ERROR|WARNING|INFO|DEBUG|TRACE):\s+(?P<msg>.*)$"
)
NIVEL_OPEN5GS = {
    "FATAL": "critical", "ERROR": "serious", "WARNING": "warning", "INFO": "info", "DEBUG": "debug", "TRACE": "debug",
}
# El fichero y la línea del código fuente que Open5GS añade al final: se dejan en el crudo, no en el mensaje
FUENTE_C = re.compile(r"\s*\([^()]*\.c:\d+\)\s*$")

CONTROL = re.compile(r"^(?P<ts>\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)\s+(?P<resto>.*)$")
CAMPO = re.compile(r"(\w+)=(\S+)")

GRAVE_TEXTO = re.compile(r"\b(error|fail(ed|ure)?|fatal|abort|segmentation|exception|reject(ed)?)\b", re.IGNORECASE)
AVISO_TEXTO = re.compile(r"\b(warn(ing)?|timeout|timed out|lost|disconnect(ed)?|retry|retrying|late|underflow|overflow)\b", re.IGNORECASE)

# Para agrupar: lo que cambia de una repetición a otra (UUID de las funciones del core, números, rnti, tiempos)
VARIABLE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|0x[0-9a-fA-F]+|[-+]?\d+(?:\.\d+)?(?:e[-+]?\d+)?|-?nan|-?inf", re.IGNORECASE)


def _ts_srsran(texto: str) -> datetime | None:
    try:
        return datetime.fromisoformat(texto).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _ts_open5gs(texto: str, ahora: datetime) -> datetime | None:
    """«12/09 18:06:18.645» en hora local. Sin año: el actual, o el anterior si la fecha quedaría en el futuro."""
    local = ahora.astimezone()
    try:
        ts = datetime.strptime(f"{local.year}/{texto}", "%Y/%m/%d %H:%M:%S.%f").replace(tzinfo=local.tzinfo)
    except ValueError:
        return None
    if (ts - local).days > 1:
        ts = ts.replace(year=local.year - 1)
    return ts.astimezone(timezone.utc)


def _nivel_por_texto(texto: str) -> str:
    if GRAVE_TEXTO.search(texto):
        return "serious"
    if AVISO_TEXTO.search(texto):
        return "warning"
    return "info"


def _con_continuacion(cabeceras_y_cuerpo: Iterable[tuple[dict, list[str]]], fuente: str, bloque: str) -> list[Evento]:
    eventos: list[Evento] = []
    for cab, extra in cabeceras_y_cuerpo:
        crudo = "\n".join([cab["linea"], *extra])
        eventos.append(
            Evento(
                id=f"{fuente}:{cab['pos']}",
                ts=cab["ts"],
                fuente=fuente,
                bloque=bloque,
                nivel=cab["nivel"],
                capa=cab["capa"],
                mensaje=cab["msg"] if not extra or cab["msg"] else extra[0].strip(),
                crudo=crudo,
            )
        )
    return eventos


def capa_rapida_srsran(linea: str) -> str | None:
    """La capa de una cabecera de srsRAN sin usar la expresión regular («2026-…T…  [PHY     ] …» → «PHY»).
    Sirve para descartar deprisa el ruido de PHY, que son casi todas las líneas. None si no es una cabecera."""
    if len(linea) < 30 or linea[4] != "-" or linea[10] != "T":
        return None
    i = linea.find("[", 19, 34)
    j = linea.find("]", i + 1, i + 24) if i >= 0 else -1
    return linea[i + 1 : j].strip() if j > i >= 0 else None


def _agrupar_cabeceras(
    lineas: list[str], interpretar, base: int, posiciones: list[int] | None = None, descartar=None, capa_rapida=None
) -> list[tuple[dict, list[str]]]:
    """Une cada cabecera con sus líneas de continuación. Lo que hay antes de la primera cabecera se descarta
    (es la cola de un evento que empezó fuera de lo leído).

    `posiciones` da la posición en bytes de cada línea (si no, se usa base + número de línea): es el id estable
    del evento. `descartar(capa)` aparta una cabecera, y sus continuaciones, sin interpretarla."""
    bloques: list[tuple[dict, list[str]]] = []
    saltando = False
    for i, linea in enumerate(lineas):
        if not linea.strip():
            continue
        if descartar is not None and capa_rapida is not None:
            capa = capa_rapida(linea)
            if capa is not None:
                saltando = descartar(capa)
                if saltando:
                    continue
            elif saltando:
                continue
        cab = interpretar(linea)
        if cab is not None:
            saltando = False
            cab["pos"] = posiciones[i] if posiciones is not None else base + i
            cab["linea"] = linea
            bloques.append((cab, []))
        elif bloques and len(bloques[-1][1]) < 200:
            bloques[-1][1].append(linea)
    return bloques


def eventos_srsran(
    lineas: list[str], fuente: str, bloque: str, base: int = 0, posiciones: list[int] | None = None, descartar=None
) -> list[Evento]:
    def interpretar(linea: str):
        m = SRSRAN.match(linea)
        if not m:
            return None
        return {
            "ts": _ts_srsran(m["ts"]),
            "capa": m["capa"].strip(),
            "nivel": NIVEL_SRSRAN[m["nivel"]],
            "msg": m["msg"].strip(),
        }

    bloques = _agrupar_cabeceras(lineas, interpretar, base, posiciones, descartar, capa_rapida_srsran)
    return _con_continuacion(bloques, fuente, bloque)


def eventos_open5gs(lineas: list[str], fuente: str = "core", ahora: datetime | None = None, base: int = 0) -> list[Evento]:
    ahora = ahora or datetime.now(timezone.utc)

    def interpretar(linea: str):
        m = OPEN5GS.match(linea)
        if not m:
            return None
        return {
            "ts": _ts_open5gs(m["ts"], ahora),
            "capa": m["capa"].strip(),
            "nivel": NIVEL_OPEN5GS[m["nivel"]],
            "msg": FUENTE_C.sub("", m["msg"]).strip(),
        }

    limpias = [ANSI.sub("", linea) for linea in lineas]
    eventos = _con_continuacion(_agrupar_cabeceras(limpias, interpretar, base), fuente, "core")
    # `docker logs --tail` no da posiciones estables: el id sale del contenido (fecha incluida) y, si dos
    # líneas son idénticas, de cuántas iguales van antes.
    vistos: dict[str, int] = {}
    for i, e in enumerate(eventos):
        h = hashlib.blake2b(e.crudo.encode("utf-8", "replace"), digest_size=6).hexdigest()
        n = vistos.get(h, 0)
        vistos[h] = n + 1
        eventos[i] = e.model_copy(update={"id": f"{fuente}:{h}{'-' + str(n) if n else ''}"})
    return eventos


def eventos_consola(lineas: list[str], fuente: str, bloque: str, base: int = 0, posiciones: list[int] | None = None) -> list[Evento]:
    """Cada línea con texto es un evento; el nivel sale de palabras como «error» o «timeout».

    Las tablas de métricas que imprime el gNB cada segundo (empiezan por espacios y números o por «|») se
    marcan como depuración, para que la agrupación y el filtro de nivel las aparten."""
    eventos = []
    for i, bruta in enumerate(lineas):
        linea = ANSI.sub("", bruta).rstrip()
        if not linea.strip():
            continue
        metrica = bool(re.match(r"^\s*(\d+\s+[0-9a-f]{4}\s+\||[|\s-]*\|[-\s|]*$|\s*pci\s+rnti)", linea))
        eventos.append(
            Evento(
                id=f"{fuente}:{posiciones[i] if posiciones is not None else base + i}",
                ts=None,
                fuente=fuente,
                bloque=bloque,
                nivel="debug" if metrica else _nivel_por_texto(linea),
                capa="métricas" if metrica else None,
                mensaje=linea.strip(),
                crudo=linea,
            )
        )
    return eventos


def eventos_control(lineas: list[str], fuente: str = "control", base: int = 0, posiciones: list[int] | None = None) -> list[Evento]:
    eventos = []
    for i, linea in enumerate(lineas):
        m = CONTROL.match(linea.strip())
        if not m:
            continue
        campos = dict(CAMPO.findall(m["resto"]))
        resultado = campos.get("resultado", "")
        texto = CAMPO.sub("", m["resto"]).strip()
        accion = campos.get("accion", "acción")
        eventos.append(
            Evento(
                id=f"{fuente}:{posiciones[i] if posiciones is not None else base + i}",
                ts=datetime.fromisoformat(m["ts"].replace("Z", "+00:00")),
                fuente=fuente,
                bloque="control",
                nivel="info" if resultado == "ok" else "serious",
                capa=accion,
                mensaje=f"{accion} ({campos.get('usuario', '?')}): {texto or resultado}",
                crudo=linea.strip(),
            )
        )
    return eventos


def plantilla(e: Evento) -> str:
    """El mensaje sin lo que cambia entre repeticiones: dos eventos con la misma plantilla son «el mismo»."""
    return VARIABLE.sub("#", e.mensaje)


def agrupar(eventos: list[Evento]) -> list[Evento]:
    """Une los eventos repetidos (misma fuente, nivel, capa y plantilla). Se queda con la aparición más
    reciente, cuenta las repeticiones y guarda la fecha de la primera. Respeta el orden de llegada de la
    última aparición de cada grupo."""
    grupos: dict[tuple, Evento] = {}
    for e in eventos:  # del más antiguo al más reciente
        clave = (e.fuente, e.nivel, e.capa, plantilla(e))
        previo = grupos.pop(clave, None)
        if previo is None:
            grupos[clave] = e
        else:
            grupos[clave] = e.model_copy(
                update={"repeticiones": previo.repeticiones + 1, "primera": previo.primera or previo.ts}
            )
    return list(grupos.values())


# --- Resumen de un UE a partir de su consola ---------------------------------------------------------------
# Lo que imprime srsue en su terminal cuando se conecta (o no). Cada patrón es un paso; el último que aparece
# dice en qué punto está el UE.
HITOS = [
    (re.compile(r"Attaching UE", re.I), "ok", "Arranca y busca la celda"),
    (re.compile(r"Random Access Complete", re.I), "ok", "Acceso aleatorio completado"),
    (re.compile(r"RRC Connected", re.I), "ok", "Conexión RRC establecida"),
    (re.compile(r"PDU Session Establishment successful\.?\s*IP:\s*(?P<ip>[\d.]+)", re.I), "ok", "Sesión PDU establecida"),
    (re.compile(r"RRC NR reconfiguration successful", re.I), "ok", "Reconfiguración RRC completada"),
    (re.compile(r"completed with failure|attach failed|registration (reject|failed)|failed to|error", re.I), "serious", None),
    (re.compile(r"RRC (connection )?release|detach|Stopping|Radio Link Failure|RLF", re.I), "warning", None),
]


_ARRANQUE = "Arranca y busca la celda"


def _hito_de(linea: str):
    """(patrón que encaja, estado, texto, match) del primer hito que aparece en la línea, o None."""
    for patron, estado, texto in HITOS:
        if m := patron.search(linea):
            return patron, estado, texto, m
    return None


def _hitos(lineas: list[str]) -> tuple[list[Hito], str | None]:
    """Los hitos de la última ejecución del UE y la IP que recibió."""
    hitos: list[Hito] = []
    ip = None
    for bruta in lineas:
        linea = ANSI.sub("", bruta).strip()
        encontrado = _hito_de(linea)
        if encontrado is None:
            continue
        patron, estado, texto, m = encontrado
        if "ip" in patron.groupindex and m["ip"]:
            ip = m["ip"]
        if estado == "ok" and texto == _ARRANQUE:
            hitos.clear()  # un arranque nuevo: lo anterior era de otra ejecución
            ip = None
        con_ip = texto and "PDU" in texto and ip
        hitos.append(Hito(texto=f"{texto} · IP {ip}" if con_ip else texto or linea[:160], estado=Estado(estado)))
    return hitos, ip


def _resumen(ultimo: Hito, ip: str | None) -> tuple[str, Estado]:
    if ultimo.estado != Estado.ok:
        return ultimo.texto, ultimo.estado
    if ip:
        return f"Conectado con IP {ip}", Estado.ok
    return f"En curso: {ultimo.texto.lower()}", Estado.warning


def resumen_ue(ue_id: str, imsi: str | None, lineas: list[str] | None) -> ResumenUE:
    """Los pasos de conexión que aparecen en la consola de un UE y un resumen de una línea."""
    if lineas is None:
        return ResumenUE(id=ue_id, imsi=imsi, estado=Estado.nodata, resumen="Sin consola: el UE no se arrancó desde NEMOTEL", hitos=[])
    hitos, ip = _hitos(lineas)
    if not hitos:
        return ResumenUE(id=ue_id, imsi=imsi, estado=Estado.warning, resumen="La consola no muestra ningún paso de conexión", hitos=[])
    resumen, estado = _resumen(hitos[-1], ip)
    return ResumenUE(id=ue_id, imsi=imsi, ip=ip, estado=estado, resumen=resumen, hitos=hitos[-12:])
