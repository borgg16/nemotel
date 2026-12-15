"""Limitar, bloquear y liberar un UE cuando el portal no tiene sudo: scripts/lab.sh en una terminal.

Es el mismo camino que el control del laboratorio (Salud): la terminal pide la contraseña de sudo, que nunca
pasa por la API, y el script escribe su progreso, sus pasos y sus evidencias. Aquí se abre y se espera a que acabe.
"""

import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from ...core.evidencia import Evidencia
from ..laboratorio import progreso, terminal

HUECO_S = 15  # lo que se espera a que el script escriba su estado tras abrir la terminal


class LabTerminal:
    def __init__(self, carpeta: Path | None = None, abrir=terminal.abrir_script,
                 no_disponible=terminal.motivo_no_disponible, vivo=progreso.script_vivo, reloj=time.monotonic):
        self._carpeta = carpeta
        self._abrir = abrir
        self._no_disponible = no_disponible
        self._vivo = vivo
        self._reloj = reloj

    def _ruta(self) -> Path:
        return self._carpeta or progreso.carpeta_control()

    def _leer(self) -> dict | None:
        return progreso.leer(self._ruta(), self._vivo)

    def motivo(self) -> str | None:
        """Por qué no se puede abrir la terminal, o None si se puede."""
        return self._no_disponible(terminal.script_lab())

    def ocupado(self) -> bool:
        """¿Hay una acción del laboratorio en curso (también de las pedidas desde Salud)?"""
        datos = self._leer()
        return datos is not None and progreso.Progreso(datos["estado"]) in progreso.PENDIENTES

    def limitado(self, ue: str, pids: Callable[[], list[str]]) -> bool:
        """¿Tiene ese UE la subida limitada? Sin sudo no se puede mirar su interfaz: lab.sh apunta el PID del
        srsue que limitó, y el límite desaparece con ese proceso."""
        try:
            apuntado = (self._ruta() / f"limite_{ue}").read_text(encoding="utf-8").split()
        except OSError:
            return False
        return bool(apuntado) and set(apuntado) <= set(pids())

    def ejecutar(self, accion: str, ue: str, avisar: Callable[[str], None],
                 dormir: Callable[[float], None]) -> tuple[bool, str, list[Evidencia]]:
        """Abre la terminal y espera a que la acción termine: (bien, mensaje, evidencias de sus pasos)."""
        iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        resultado = self._abrir(terminal.script_lab(), [accion, ue])
        if not resultado.ok:
            return False, resultado.mensaje, []
        limite = self._reloj() + HUECO_S
        while True:
            datos = self._leer()
            if datos and datos.get("accion") == accion and datos.get("ue") == ue and datos.get("inicio", "") >= iso:
                if progreso.Progreso(datos["estado"]) not in progreso.PENDIENTES:
                    secuencia = progreso.secuencia_actual(datos, self._ruta())
                    pruebas = [e for p in secuencia.pasos for e in p.evidencias] if secuencia else []
                    return datos["estado"] == "ok", datos.get("mensaje") or "", pruebas
                avisar(datos.get("mensaje") or "")
            elif self._reloj() >= limite:
                return False, "la terminal no llegó a empezar: no se ha hecho nada", []
            dormir(1)
