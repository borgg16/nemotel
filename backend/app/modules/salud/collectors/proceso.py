"""Datos de un proceso que Prometheus no da: su PID, su política de planificación y cuánto lleva en marcha.

Solo funcionan si el backend corre en el mismo equipo que el proceso (por eso el backend se arranca en
el equipo y no en un contenedor). Si no encuentra el proceso, devuelve None.
"""

import os

import psutil

_POLITICAS = {
    getattr(os, "SCHED_OTHER", 0): "SCHED_OTHER",
    getattr(os, "SCHED_FIFO", 1): "SCHED_FIFO",
    getattr(os, "SCHED_RR", 2): "SCHED_RR",
    getattr(os, "SCHED_BATCH", 3): "SCHED_BATCH",
    getattr(os, "SCHED_IDLE", 5): "SCHED_IDLE",
}


def _texto_politica(numero: int, prioridad: int) -> str:
    nombre = _POLITICAS.get(numero, f"política {numero}")
    if nombre in ("SCHED_FIFO", "SCHED_RR"):
        return f"{nombre} (prioridad {prioridad})"
    return nombre


def _leer_fichero(ruta: str) -> str:
    with open(ruta, encoding="utf-8") as fichero:
        return fichero.read()


def uptime_sin_reloj(pid: int, leer=_leer_fichero, ticks_por_segundo: float | None = None) -> float | None:
    """Segundos que lleva en marcha un proceso, sin usar el reloj de pared.

    Se calcula con el uptime del equipo (/proc/uptime, reloj monótono) menos el instante de arranque del
    proceso, en ticks desde el arranque del equipo (campo 22 de /proc/<pid>/stat). La hora de arranque que
    guarda Prometheus depende del reloj de pared: si este salta (p. ej. el equipo arranca con el reloj
    adelantado y NTP lo corrige), «ahora − arranque» sale negativo. None si no se puede leer."""
    try:
        resto = leer(f"/proc/{pid}/stat").rsplit(")", 1)[1].split()
        hz = ticks_por_segundo or os.sysconf("SC_CLK_TCK")
        inicio = int(resto[19]) / hz  # el campo 22 es el 20.º (índice 19) tras el nombre del proceso
        encendido = float(leer("/proc/uptime").split()[0])
    except (OSError, ValueError, IndexError):
        return None
    return max(0.0, encendido - inicio)


def info_proceso(nombre: str, listar=psutil.process_iter, planificador=None, parametros=None, leer=_leer_fichero) -> dict | None:
    """{"pid", "threads", "policy", "uptime_s"} del primer proceso con ese nombre, o None si no está."""
    planificador = planificador or getattr(os, "sched_getscheduler", None)
    parametros = parametros or getattr(os, "sched_getparam", None)
    for proceso in listar(["pid", "name"]):
        if proceso.info.get("name") != nombre:
            continue
        pid = proceso.info["pid"]
        try:
            hilos = proceso.num_threads()
        except psutil.Error:
            hilos = None
        politica = None
        if planificador and parametros:
            try:
                politica = _texto_politica(planificador(pid), parametros(pid).sched_priority)
            except OSError:
                politica = None
        return {"pid": pid, "threads": hilos, "policy": politica, "uptime_s": uptime_sin_reloj(pid, leer)}
    return None
