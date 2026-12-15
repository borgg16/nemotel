"""Lee el progreso que escribe scripts/lab.sh en $NEMOTEL_CONTROL_DIR/estado.json.

El script lo actualiza en cada paso (esperando la contraseña, en curso, ok o error). Aquí solo se lee, y se
detecta una acción que quedó a medias porque la terminal se cerró (el proceso del script ya no existe).
"""

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from ...core.evidencia import Evidencia
from .schemas import Paso, Progreso, Secuencia

PENDIENTES = {Progreso.esperando_clave, Progreso.en_curso}


def carpeta_control(env: dict[str, str] | None = None) -> Path:
    """La misma carpeta que usa el script (privada del usuario)."""
    env = os.environ if env is None else env
    if env.get("NEMOTEL_CONTROL_DIR"):
        return Path(env["NEMOTEL_CONTROL_DIR"])
    base = env.get("XDG_RUNTIME_DIR") or "/tmp"
    return Path(base) / f"nemotel-control-{os.getuid()}"


def script_vivo(pid: int, proc: Path = Path("/proc"), nombre: bytes = b"lab.sh") -> bool:
    """¿Sigue en marcha ese proceso y es el script de control? (el PID podría haberse reutilizado)"""
    try:
        return nombre in (proc / str(pid) / "cmdline").read_bytes()
    except OSError:
        return False


def leer(carpeta: Path | None = None, vivo=script_vivo) -> dict | None:
    """El estado de la última acción, o None si no hay ninguno. Una acción que quedó a medias sin
    proceso se devuelve como error (la terminal se cerró)."""
    ruta = (carpeta or carpeta_control()) / "estado.json"
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        progreso = Progreso(datos["estado"])
    except (OSError, ValueError, KeyError):
        return None
    if progreso in PENDIENTES and not vivo(int(datos.get("pid", 0))):
        cancelada = progreso is Progreso.esperando_clave
        datos["estado"] = Progreso.error.value
        datos["mensaje"] = (
            "Se cerró la terminal sin introducir la contraseña: no se ha hecho nada"
            if cancelada
            else "Se cerró la terminal antes de terminar: revisa cómo ha quedado el laboratorio"
        )
    return datos


# --- Secuencia paso a paso (T24) ---------------------------------------------------------------------------
# scripts/lab.sh apunta en pasos.jsonl un evento por línea: «inicio» (n, ts, texto), «evidencia» (n, tipo, …) y
# «fin» (n, ts, estado). Al terminar, añade la acción entera a <logs>/nemotel_secuencias.jsonl.

MAX_SECUENCIAS = 50


def _fecha(texto: str | None) -> datetime | None:
    if not texto:
        return None
    try:
        return datetime.fromisoformat(texto.replace("Z", "+00:00"))
    except ValueError:
        return None


def _evidencia(e: dict) -> Evidencia | None:
    try:
        return Evidencia(
            tipo=e["tipo"], ruta=e.get("ruta") or None, linea=e.get("linea"), texto=e.get("texto") or None,
            orden=e.get("orden") or None, ts=_fecha(e.get("ts")), nota=e.get("nota") or None,
            fuente="gnb.consola" if str(e.get("ruta", "")).endswith("gnb_consola.log") else None,
        )
    except (KeyError, ValueError):
        return None


TERMINADOS = ("ok", "error")


def _al_iniciar(pasos: dict[int, Paso], n: int, e: dict) -> None:
    inicio = _fecha(e.get("ts"))
    if inicio:
        pasos[n] = Paso(n=n, texto=e.get("texto", ""), inicio=inicio, estado="en_curso")


def _al_terminar(pasos: dict[int, Paso], n: int, e: dict) -> None:
    if n in pasos:
        pasos[n].fin = _fecha(e.get("ts"))
        pasos[n].estado = e.get("estado", "ok")


def _al_anotar_evidencia(pasos: dict[int, Paso], n: int, e: dict) -> None:
    if n in pasos and (ev := _evidencia(e)):
        pasos[n].evidencias.append(ev)


# Qué hace cada tipo de evento de pasos.jsonl (uno nuevo se añade aquí, sin tocar componer)
_EVENTOS = {"inicio": _al_iniciar, "fin": _al_terminar, "evidencia": _al_anotar_evidencia}


def _pasos(eventos: list[dict]) -> list[Paso]:
    pasos: dict[int, Paso] = {}
    for e in eventos:
        n, manejar = e.get("n"), _EVENTOS.get(e.get("evento"))
        if isinstance(n, int) and manejar:
            manejar(pasos, n, e)
    return sorted(pasos.values(), key=lambda p: p.n)


def _medir(p: Paso, *, inicio: datetime, ahora: datetime, estado: str, fin: datetime | None) -> None:
    """Duración del paso y momento en que acabó, contado desde el inicio de la acción."""
    terminada = estado in TERMINADOS
    if p.estado == "en_curso" and terminada:
        p.estado = "error"  # la acción terminó sin cerrarlo: se cortó
    hasta = p.fin or (fin if terminada else ahora)
    if hasta:
        p.duracion_s = round(max(0.0, (hasta - p.inicio).total_seconds()), 2)
        p.desde_inicio_s = round(max(0.0, (hasta - inicio).total_seconds()), 2)


def componer(eventos: list[dict], *, accion: str, inicio: datetime, ahora: datetime, estado: str,
             fin: datetime | None = None, **extra) -> Secuencia:
    """Junta los eventos de pasos.jsonl en pasos con su duración. Un paso sin «fin» sigue en curso (o quedó a
    medias si la acción ya terminó)."""
    lista = _pasos(eventos)
    for p in lista:
        _medir(p, inicio=inicio, ahora=ahora, estado=estado, fin=fin)
    final = fin or (lista[-1].fin if lista and estado in TERMINADOS else None)
    total = ((final or ahora) - inicio).total_seconds()
    return Secuencia(accion=accion, inicio=inicio, fin=final, estado=estado, total_s=round(max(0.0, total), 2), pasos=lista, **extra)


def _jsonl(ruta: Path) -> list[dict]:
    try:
        texto = ruta.read_text(encoding="utf-8")
    except OSError:
        return []
    datos = []
    for linea in texto.splitlines():
        try:
            datos.append(json.loads(linea))
        except ValueError:
            continue  # una línea a medio escribir o estropeada no tumba las demás
    return datos


def secuencia_actual(estado: dict | None, carpeta: Path | None = None, ahora: datetime | None = None) -> Secuencia | None:
    """La acción en curso o la última, a partir de estado.json y pasos.jsonl. None si no tiene pasos."""
    if not estado:
        return None
    eventos = _jsonl((carpeta or carpeta_control()) / "pasos.jsonl")
    inicio = _fecha(estado.get("inicio"))
    if not eventos or inicio is None:
        return None
    progreso = estado.get("estado")
    resumen = "en_curso" if progreso in ("esperando_clave", "en_curso") else progreso
    return componer(eventos, accion=estado.get("accion", ""), inicio=inicio, ahora=ahora or datetime.now(timezone.utc),
                    estado=resumen, fin=_fecha(estado.get("fin")), ue=estado.get("ue") or None,
                    usuario=estado.get("usuario"), mensaje=estado.get("mensaje"))


def historial(carpeta_logs: Path, limite: int = MAX_SECUENCIAS) -> list[Secuencia]:
    """Las últimas acciones terminadas, de la más reciente a la más antigua (nemotel_secuencias.jsonl)."""
    resultado = []
    for d in reversed(_jsonl(carpeta_logs / "nemotel_secuencias.jsonl")[-limite:]):
        inicio = _fecha(d.get("inicio"))
        if inicio is None:
            continue
        resultado.append(componer(d.get("eventos") or [], accion=d.get("accion", ""), inicio=inicio, ahora=inicio,
                                  estado=d.get("estado", "error"), fin=_fecha(d.get("fin")), ue=d.get("ue") or None,
                                  usuario=d.get("usuario"), mensaje=d.get("mensaje")))
    return resultado
