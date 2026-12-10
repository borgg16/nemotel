"""Fuente real del módulo Seguridad UE: el laboratorio en marcha.

Junta tres cosas por UE y devuelve los mismos `Observacion` que el mock:
  - tráfico: el WebSocket de métricas del gNB (gnb_ues.py), para todos los UEs de la celda;
  - registros: ue.log de srsue (registros_ue.py, la lógica del portal de Edison). Un srsue
    escribe un solo log, así que esos datos se asignan al UE del laboratorio: el que tiene el
    mismo C-RNTI que el último acceso aleatorio del log. Su IMSI y su DNN salen de ue_zmq.conf;
  - bloqueos: los UEs bloqueados desde el módulo (historial.py), aunque ya no estén en la celda;
  - límite: si el UE del laboratorio tiene la subida limitada (acciones.py, solo con sudo).

Cada dato lleva su evidencia: la última muestra del gNB de cada UE y las líneas de ue.log (fichero y
número de línea) de los intentos y fallos contados.

Solo el UE del laboratorio (y los bloqueados, para liberarlos) es `controlable`: es el único
srsue que lanza el módulo, así que es el único sobre el que puede actuar.

Además guarda en el historial cada intento de registro terminado.
"""

import re
from dataclasses import dataclass
from datetime import datetime, timezone

from ....core.evidencia import Evidencia
from ..ajustes import AjustesSeguridad
from ..historial import Historial
from ..schemas import Observacion, Punto
from . import registros_ue
from .gnb_ues import ColectorUEs

SOURCE = "real"


def dnn_de_config(ruta) -> str | None:
    """El DNN (APN) que pide el UE, de la sección [nas] de ue_zmq.conf (línea `apn = ...`)."""
    try:
        texto = ruta.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    m = re.search(r"^\s*apn\s*=\s*(\S+)\s*$", texto, re.MULTILINE)
    return m.group(1) if m else None


def ultimo_rnti(lineas: list[str]) -> str | None:
    """El C-RNTI del último acceso aleatorio del log: el RNTI actual del UE del laboratorio."""
    for linea in reversed(lineas):
        m = registros_ue.RNTI.search(linea)
        if m:
            return m.group(1).lower()
    return None


@dataclass(frozen=True)
class _UELab:
    """Lo que se sabe del UE del laboratorio (el único srsue que lanza el módulo)."""

    id: str
    imsi: str | None
    dnn: str | None
    rnti: str | None
    ip: str | None
    bloqueado: bool
    recuento: registros_ue.Recuento


class FuenteReal:
    def __init__(
        self,
        ajustes: AjustesSeguridad,
        colector: ColectorUEs,
        historial: Historial,
        leer_log=None,
        limitado=lambda: False,
    ):
        self._ajustes = ajustes
        self._colector = colector
        self._historial = historial
        self._leer_log = leer_log or registros_ue.leer
        self._limitado = limitado  # ¿tiene el UE del laboratorio la subida limitada?
        self.avisos: list[str] = []  # por qué faltan datos, para mostrarlo en la pantalla

    def observaciones(self, ahora: datetime | None = None) -> list[Observacion]:
        ahora = ahora or datetime.now(timezone.utc)
        lineas = self._leer_log(self._ajustes.ue_log)
        avisos = self._avisos(lineas)
        lab = self._ue_laboratorio(lineas, ahora)

        observaciones = [self._observacion_en_celda(t, lab) for t in self._colector.ues()]
        fuera_de_celda = self._laboratorio_fuera_de_celda(lab, observaciones)
        if fuera_de_celda is not None:
            observaciones.append(fuera_de_celda)
        observaciones.extend(self._bloqueados_ausentes({o.id for o in observaciones}))

        self.avisos = avisos
        return observaciones

    def _avisos(self, lineas: list[str]) -> list[str]:
        """Por qué faltan datos, para mostrarlo en la pantalla."""
        avisos = []
        if not lineas:
            ruta = self._ajustes.ue_log
            avisos.append(f"No hay registros del UE: no se puede leer {ruta} (NEMOTEL_LAB_DIR o NEMOTEL_LAB_LOGS).")
        if not self._colector.conectado() and self._colector.edad() is None:
            avisos.append("Sin conexión con el WebSocket de métricas del gNB: no hay datos de tráfico por UE.")
        return avisos

    def _ue_laboratorio(self, lineas: list[str], ahora: datetime) -> _UELab:
        """Lo que se sabe del UE del laboratorio; guarda en el historial sus intentos de registro."""
        a = self._ajustes
        imsi = registros_ue.imsi_de_config(a.ue_config)
        intentos = registros_ue.intentos(lineas, ahora)
        self._historial.guardar_intentos(intentos, imsi)
        return _UELab(
            id=f"imsi-{imsi}" if imsi else "ue-laboratorio",
            imsi=imsi,
            dnn=dnn_de_config(a.ue_config),
            rnti=ultimo_rnti(lineas),
            ip=next((i.ip for i in reversed(intentos) if i.ok and i.ip), None),
            bloqueado=self._historial.esta_bloqueado(imsi),
            recuento=registros_ue.contar(lineas, ahora),
        )

    @staticmethod
    def _evidencia_trafico(t) -> list[Evidencia]:
        """La última muestra del gNB para ese UE: de ahí salen ul_brate y dl_brate (bit/s)."""
        if not t.muestra:
            return []
        ts = datetime.fromtimestamp(t.muestra_ts, timezone.utc) if t.muestra_ts else None
        return [Evidencia.de_metrica(t.muestra, ts=ts, nota=(
            f"Última muestra del WebSocket de métricas del gNB para {t.rnti}: ul_brate y dl_brate en bit/s "
            f"(la subida actual, {t.ul_mbps} Mb/s, es la media de los últimos segundos)"))]

    def _observacion_en_celda(self, t, lab: _UELab) -> Observacion:
        """Un UE de la celda. Solo el del laboratorio (mismo C-RNTI) lleva registros, bloqueo y control."""
        es_lab = lab.rnti is not None and t.rnti == lab.rnti
        comunes = dict(
            rnti=t.rnti,
            ul_mbps=t.ul_mbps,
            dl_mbps=t.dl_mbps,
            serie_ul=[Punto(ts=datetime.fromtimestamp(ts, timezone.utc), value=v) for ts, v in t.serie_ul],
            evidencias_ul=self._evidencia_trafico(t),
        )
        if not es_lab:
            return Observacion(id=f"rnti-{t.rnti}", **comunes)
        return Observacion(
            id=lab.id,
            imsi=lab.imsi,
            ip=lab.ip,
            dnn=lab.dnn if lab.ip else None,
            registros_ultimo_min=lab.recuento.intentos,
            fallos_registro_ultimo_min=lab.recuento.fallos,
            bloqueado=lab.bloqueado,
            limitado=self._limitado(),
            controlable=lab.imsi is not None,
            evidencias_registros=lab.recuento.evidencias_intentos,
            evidencias_fallos=lab.recuento.evidencias_fallos,
            **comunes,
        )

    @staticmethod
    def _laboratorio_fuera_de_celda(lab: _UELab, observaciones: list[Observacion]) -> Observacion | None:
        """El UE del laboratorio fuera de la celda: bloqueado, o intentando registrarse sin conseguirlo."""
        if any(o.id == lab.id for o in observaciones):
            return None
        if not (lab.bloqueado or lab.recuento.intentos or lab.recuento.fallos):
            return None
        return Observacion(
            id=lab.id,
            rnti=lab.rnti,
            imsi=lab.imsi,
            registros_ultimo_min=lab.recuento.intentos,
            fallos_registro_ultimo_min=lab.recuento.fallos,
            bloqueado=lab.bloqueado,
            controlable=lab.imsi is not None,
            evidencias_registros=lab.recuento.evidencias_intentos,
            evidencias_fallos=lab.recuento.evidencias_fallos,
        )

    def _bloqueados_ausentes(self, presentes: set[str]) -> list[Observacion]:
        """Otros UEs bloqueados (por IMSI) que ya no están en la celda, para poder liberarlos."""
        return [
            Observacion(id=f"imsi-{b['imsi']}", rnti=b["rnti"], imsi=b["imsi"], bloqueado=True, controlable=True)
            for b in self._historial.bloqueados()
            if f"imsi-{b['imsi']}" not in presentes
        ]
