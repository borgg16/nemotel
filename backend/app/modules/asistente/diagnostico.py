"""Diagnóstico a partir de los logs del laboratorio (módulo Logs: GET /api/logs/fuentes y /eventos).

La herramienta `diagnosticar_logs` reúne lo necesario para explicar un problema: los eventos de aviso
o superiores (o la secuencia completa de un procedimiento, como el registro del UE), el resumen de cada
UE con sus hitos y los registros que no se pueden leer.

Además, en código y no en el modelo, reconoce los problemas conocidos del laboratorio y añade su
posible causa (PISTAS). Un modelo pequeño no tiene por qué saber qué significa «SQN out of range» o un
NGReset; así no lo adivina.
"""

import re
from dataclasses import dataclass
from typing import Any

import httpx

NIVELES = {"critical": "crítico", "serious": "grave", "warning": "aviso", "info": "info", "debug": "depuración"}
MAX_MENSAJE = 200  # caracteres de cada evento que ve el modelo
MAX_EVENTOS = 20  # con aviso o más
MAX_PROCEDIMIENTO = 30  # la secuencia de un procedimiento es más larga, pero de líneas cortas


@dataclass(frozen=True)
class Pista:
    patron: re.Pattern
    problema: str
    causa: str


def _p(patron: str, problema: str, causa: str) -> Pista:
    return Pista(re.compile(patron, re.IGNORECASE), problema, causa)


# Problemas conocidos del laboratorio (informe.md, hallazgos del laboratorio). El orden es el de prioridad.
PISTAS = [
    _p(
        r"NG ?Setup.*(fail|reject)|SCTP.*(refused|fail|lost|shutdown)|Connection refused.*(amf|38412)",
        "el gNB no consigue o pierde el enlace N2 con el AMF",
        "el core no está en marcha o no es alcanzable, o la dirección del AMF en la configuración del gNB no es "
        "la correcta; arranca el core antes que el gNB",
    ),
    _p(
        r"NG ?Reset",
        "se ha reiniciado la interfaz N2 (NGReset)",
        "el core o el gNB se han reiniciado con el otro en marcha; se pierden los contextos de los UEs, que "
        "tienen que volver a registrarse",
    ),
    _p(
        r"\bFATAL\b",
        "un proceso ha terminado con un error fatal",
        "el proceso se ha caído (en el core suele verse al reiniciarlo); comprueba si ha vuelto a arrancar",
    ),
    _p(
        r"no se registró en",
        "el UE no completó el registro a tiempo",
        "el UE arrancó antes de que el gNB tuviera enlace N2, o falla la autenticación; mira la secuencia del "
        "procedimiento de registro",
    ),
    _p(
        r"synch failure|SQN out of range",
        "fallo de sincronización (SQN) en la autenticación",
        "el contador de secuencia de la SIM y el del core no coinciden (p. ej. tras reiniciar el UE); un "
        "reintento es normal y se resuelve solo. Si se repite sin registrarse, revisa los datos del abonado "
        "en el core",
    ),
    _p(
        r"Authentication (failure|reject)|MAC failure|Registration reject",
        "el core rechaza la autenticación o el registro del UE",
        "la clave (K/OPc), el IMSI o el PLMN del UE no coinciden con los del abonado en el core",
    ),
    _p(
        r"Max number of RLC retransmissions",
        "la radio no entrega los datos (RLC agota los reintentos)",
        "mala calidad de radio o el UE ha dejado de responder; suele preceder a la liberación del UE. Mira el "
        "SNR y el BLER en salud",
    ),
    _p(
        r"Invalid packet \[IP version:6",
        "el UPF descarta paquetes IPv6 del UE",
        "la sesión PDU es solo IPv4 y el sistema del UE envía IPv6 por su cuenta; es inofensivo si el tráfico "
        "IPv4 funciona",
    ),
    _p(
        r"scaling governor|DRM KMS polling|may hinder performance",
        "avisos de rendimiento del equipo del gNB",
        "no son errores: el gobernador de CPU no está en «performance» u otro ajuste del equipo; si aparecen "
        "retrasos en tiempo real (late, underflow), conviene aplicar el ajuste de rendimiento del gNB",
    ),
    _p(
        r"\b(late|underflow|overflow)\b",
        "el gNB no llega a tiempo en el procesado en tiempo real",
        "CPU sobrecargada o sin el gobernador en «performance»; con ZeroMQ también si el UE va lento",
    ),
]


def pistas(mensajes: list[str]) -> list[dict]:
    """Los problemas conocidos que aparecen en `mensajes`, una vez cada uno. Cada mensaje cuenta solo
    para su primera pista (la más específica): «Authentication failure (synch failure)» es un SQN
    desincronizado, no una clave incorrecta."""
    halladas = {next((p for p in PISTAS if p.patron.search(m)), None) for m in mensajes} - {None}
    return [{"problema": p.problema, "posible_causa": p.causa} for p in PISTAS if p in halladas]


def _hora(ts: str | None) -> str | None:
    return ts[:19].replace("T", " ") + " UTC" if ts else None


def _evento(e: dict) -> dict:
    mensaje = e.get("mensaje") or ""
    evento = {
        "hora": _hora(e.get("ts")),
        "fuente": e.get("fuente"),
        "nivel": NIVELES.get(e.get("nivel"), e.get("nivel")),
        "capa": e.get("capa"),
        "mensaje": mensaje if len(mensaje) <= MAX_MENSAJE else mensaje[:MAX_MENSAJE] + "…",
    }
    if (e.get("repeticiones") or 1) > 1:
        evento["veces"] = e["repeticiones"]
        evento["primera"] = _hora(e.get("primera"))
    return {k: v for k, v in evento.items() if v is not None}


def _ids(fuentes: dict, elemento: str) -> str | None:
    """Los registros de un elemento (sin las consolas); None: los de todos."""
    if elemento == "todo":
        return None
    ids = [
        r["id"]
        for r in fuentes.get("registros", [])
        if r.get("bloque") == elemento and r.get("tipo") != "consola" and r.get("disponible")
    ]
    return ",".join(ids) if ids else ""


async def _pedir_json(cliente: httpx.AsyncClient, ruta: str, **params) -> dict:
    respuesta = await cliente.get(ruta, params=params, headers={"Accept": "application/json"})
    if respuesta.status_code >= 400:
        try:
            detalle = respuesta.json().get("detail")
        except ValueError:
            detalle = respuesta.text[:200]
        raise LookupError(f"HTTP {respuesta.status_code}: {detalle}")
    return respuesta.json()


async def _consultar_eventos_diagnostico(
    cliente: httpx.AsyncClient, ids: str | None, elemento: str, procedimiento: str | None, resultado: dict[str, Any]
) -> dict:
    if ids == "":
        resultado["aviso"] = f"no hay ningún registro disponible de «{elemento}»"
        return {"eventos": [], "recuento": {}, "coincidencias": 0, "lecturas": []}
    params: dict[str, Any] = {"fuentes": ids} if ids else {}
    if procedimiento:
        params.update(filtro=procedimiento, limite=MAX_PROCEDIMIENTO)
        resultado["procedimiento"] = procedimiento
    else:
        params.update(nivel="warning", limite=MAX_EVENTOS)
    return await _pedir_json(cliente, "/api/logs/eventos", **params)


def _poblar_resumen_eventos(resultado: dict[str, Any], eventos: dict, procedimiento: str | None) -> None:
    lista = eventos.get("eventos", [])
    if procedimiento:
        lista = list(reversed(lista))
    resultado["recuento_por_nivel"] = {NIVELES.get(n, n): c for n, c in eventos.get("recuento", {}).items() if c}
    desde = [l["desde"] for l in eventos.get("lecturas", []) if l.get("desde")]
    if desde:
        resultado["leido_desde"] = _hora(min(desde))
    resultado["eventos"] = [_evento(e) for e in lista]
    if eventos.get("coincidencias", 0) > len(lista):
        resultado["eventos_no_mostrados"] = eventos["coincidencias"] - len(lista)
    if not lista:
        resultado["sin_eventos"] = (
            "no hay eventos de este procedimiento en lo leído" if procedimiento else "no hay avisos ni errores en lo leído"
        )
    resultado["posibles_causas"] = pistas([e.get("mensaje") or "" for e in lista])


def _adjuntar_estado_fuentes(resultado: dict[str, Any], fuentes: dict, elemento: str) -> None:
    if elemento in ("todo", "ue"):
        resultado["ues"] = [
            {
                "ue": u.get("id"),
                "estado": NIVELES.get(u.get("estado"), u.get("estado")),
                "resumen": u.get("resumen"),
                "hitos_con_problemas": [h["texto"] for h in u.get("hitos", []) if h.get("estado") not in ("ok", None)],
            }
            for u in fuentes.get("ues", [])
        ]
    no_disponibles = [
        f"{r.get('nombre') or r['id']}: {r.get('detalle') or 'no disponible'}"
        for r in fuentes.get("registros", [])
        if r.get("estado") == "nodata" and r.get("tipo") != "consola" and elemento in ("todo", r.get("bloque"))
    ]
    if no_disponibles:
        resultado["registros_no_disponibles"] = no_disponibles


async def recopilar(cliente: httpx.AsyncClient, elemento: str, procedimiento: str | None) -> dict[str, Any]:
    try:
        fuentes = await _pedir_json(cliente, "/api/logs/fuentes")
    except LookupError as error:
        return {"error": f"el módulo Logs no responde ({error})"}

    resultado: dict[str, Any] = {"elemento": elemento}
    try:
        eventos = await _consultar_eventos_diagnostico(cliente, _ids(fuentes, elemento), elemento, procedimiento, resultado)
    except LookupError as error:
        return {"error": f"no se pudieron leer los eventos ({error})"}

    _poblar_resumen_eventos(resultado, eventos, procedimiento)
    _adjuntar_estado_fuentes(resultado, fuentes, elemento)
    return resultado
