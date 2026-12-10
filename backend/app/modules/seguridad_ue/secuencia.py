"""Secuencia de arranque (T24): cada paso con su marca de tiempo, su duración y el total.

El control del laboratorio (laboratorio.py) abre una secuencia al iniciar el gNB o el UE (o al
levantarlo todo) y marca cada paso: gNB lanzado → «gNB started» → N2 con el AMF → UE lanzado →
IP del UE → túnel (ruta por defecto) → ping al core. La pantalla la pinta como una lista con el
tiempo de cada paso y el total, y la última se conserva hasta el siguiente intento (también entre
reinicios del backend: se guarda en el historial).

Los pasos que se esperan se apuntan al empezar como «pendiente», para que la lista se vea entera
desde el primer momento; los que no hacen falta (p. ej. no había nada que parar) quedan «omitido».
"""

import logging
import threading
from datetime import datetime, timezone

log = logging.getLogger("nemotel.seguridad_ue")

# id → nombre que se ve en la pantalla
PASOS = {
    "core": "Core en marcha",
    "monitorizacion": "Red de métricas (Grafana)",
    "parar": "Parar el UE y el gNB anteriores",
    "gnb": "Lanzar el gNB",
    "gnb_started": "gNB started",
    "n2": "N2 con el AMF (SCTP 38412)",
    "telegraf": "Reiniciar Telegraf",
    "red": "Ruta a los UEs y espacio de nombres",
    "ue": "Lanzar el UE",
    "ip": "IP del UE",
    "tunel": "Túnel: ruta por defecto del UE",
    "nat": "Salida a Internet (NAT)",
    "ping": "Ping del UE al core",
}

PLAN_GNB = ["gnb", "gnb_started", "n2"]
PLAN_UE = ["parar", *PLAN_GNB, "red", "ue", "ip", "tunel", "ping"]
PLAN_TODO = ["core", "monitorizacion", *PLAN_UE, "telegraf", "nat"]


def _iso(momento: datetime | None) -> str | None:
    return momento.astimezone(timezone.utc).isoformat().replace("+00:00", "Z") if momento else None


class Secuencia:
    """Una secuencia en curso o terminada. Segura entre hilos (la acción corre en segundo plano
    y la pantalla la lee cada 2 s)."""

    def __init__(self, accion: str, plan: list[str], reloj=lambda: datetime.now(timezone.utc)):
        self._reloj = reloj
        self._cerrojo = threading.Lock()
        self.accion = accion
        self.inicio = reloj()
        self.fin: datetime | None = None
        self.estado = "en_curso"
        self.mensaje: str | None = None
        self._pasos: dict[str, dict] = {}
        for id_ in plan:
            self._nuevo(id_)
        log.info("Secuencia «%s»: inicio", accion)

    def _nuevo(self, id_: str) -> dict:
        paso = {"id": id_, "nombre": PASOS.get(id_, id_), "estado": "pendiente", "inicio": None, "fin": None, "detalle": None}
        self._pasos[id_] = paso
        return paso

    def empezar(self, id_: str) -> None:
        with self._cerrojo:
            paso = self._pasos.get(id_) or self._nuevo(id_)
            paso.update(estado="en_curso", inicio=self._reloj(), fin=None, detalle=None)

    def terminar(self, id_: str, estado: str = "ok", detalle: str | None = None) -> None:
        """Cierra un paso: ok, aviso (falló pero no impide seguir), error u omitido."""
        with self._cerrojo:
            paso = self._pasos.get(id_) or self._nuevo(id_)
            ahora = self._reloj()
            paso.update(estado=estado, fin=ahora, detalle=detalle)
            if paso["inicio"] is None:
                paso["inicio"] = ahora
        nivel = logging.WARNING if estado in ("aviso", "error") else logging.INFO
        log.log(nivel, "Secuencia «%s»: %s → %s%s", self.accion, PASOS.get(id_, id_), estado, f" ({detalle})" if detalle else "")

    def omitir(self, id_: str, detalle: str | None = None) -> None:
        """Marca como no necesario un paso que aún no se ha hecho (uno ya hecho no se toca)."""
        with self._cerrojo:
            paso = self._pasos.get(id_) or self._nuevo(id_)
            if paso["estado"] == "pendiente":
                paso.update(estado="omitido", detalle=detalle)

    def cerrar(self, ok: bool, mensaje: str) -> None:
        """Termina la secuencia. Si salió bien, lo que quedó pendiente no hizo falta (omitido); si
        falló, el paso en curso es el que falló y los pendientes no llegaron a ejecutarse."""
        with self._cerrojo:
            self.fin = self._reloj()
            self.estado = "ok" if ok else "error"
            self.mensaje = mensaje
            for paso in self._pasos.values():
                if paso["estado"] == "en_curso":
                    paso.update(estado="error", fin=self.fin, detalle=paso["detalle"] or mensaje)
                elif paso["estado"] == "pendiente" and ok:
                    paso["estado"] = "omitido"
        log.log(logging.INFO if ok else logging.WARNING, "Secuencia «%s»: %s en %.1f s (%s)",
                self.accion, "terminada" if ok else "fallida", (self.fin - self.inicio).total_seconds(), mensaje)

    def como_dict(self) -> dict:
        """Lo que devuelve la API (schemas.Secuencia) y lo que se guarda en el historial."""
        with self._cerrojo:
            ahora = self.fin or self._reloj()
            pasos = []
            for p in self._pasos.values():
                inicio, fin = p["inicio"], p["fin"]
                pasos.append(
                    {
                        "id": p["id"],
                        "nombre": p["nombre"],
                        "estado": p["estado"],
                        "inicio": _iso(inicio),
                        "fin": _iso(fin),
                        "duracion_s": round(((fin or ahora) - inicio).total_seconds(), 2) if inicio else None,
                        "desde_inicio_s": round((fin - self.inicio).total_seconds(), 2) if fin else None,
                        "detalle": p["detalle"],
                    }
                )
            return {
                "accion": self.accion,
                "inicio": _iso(self.inicio),
                "fin": _iso(self.fin),
                "estado": self.estado,
                "total_s": round((ahora - self.inicio).total_seconds(), 2),
                "mensaje": self.mensaje,
                "pasos": pasos,
            }
