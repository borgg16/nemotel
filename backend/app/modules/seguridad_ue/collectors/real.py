"""Fuente real del módulo Seguridad UE: el laboratorio en marcha.

Junta cuatro fuentes por UE y devuelve los mismos `Observacion` que el mock:
  - tráfico: el WebSocket de métricas del gNB (gnb_ues.py), para todos los UEs de la celda;
  - registros e identidad: ue.log (cola + cabecera inicial) e historial SQLite (identidad.py);
  - bloqueos: los UEs bloqueados desde el módulo (historial.py), aunque ya no estén en la celda;
  - límite: si el UE del laboratorio tiene la subida limitada (acciones.py, solo con sudo).
"""

from dataclasses import dataclass
from datetime import datetime, timezone

from ....core.config_lab import leer_ue_conf
from ....core.evidencia import Evidencia
from ..ajustes import AjustesSeguridad
from ..historial import Historial
from ..identidad import resolver_identidad
from ..schemas import Observacion, Punto
from . import registros_ue
from .gnb_ues import ColectorUEs

SOURCE = "real"
ultimo_rnti = registros_ue.ultimo_rnti


def dnn_de_config(ruta) -> str | None:
    """El DNN (APN) que pide el UE, de ue_zmq.conf."""
    datos = leer_ue_conf(ruta)
    return datos.dnn if datos else None


@dataclass(frozen=True)
class _UELab:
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
        self._lector_propio = leer_log is not None
        self._leer_log = leer_log or registros_ue.leer
        self._limitado = limitado
        self.avisos: list[str] = []

    def observaciones(self, ahora: datetime | None = None) -> list[Observacion]:
        ahora = ahora or datetime.now(timezone.utc)
        lineas = self._leer_log(self._ajustes.ue_log)
        avisos = self._avisos(lineas)
        lab = self._ue_laboratorio(lineas, ahora)

        en_celda = self._colector.ues()
        observaciones = [self._observacion_en_celda(t, lab, len(en_celda)) for t in en_celda]
        fuera_de_celda = self._laboratorio_fuera_de_celda(lab, observaciones)
        if fuera_de_celda is not None:
            observaciones.append(fuera_de_celda)
        observaciones.extend(self._bloqueados_ausentes({o.id for o in observaciones}))

        self.avisos = avisos
        return observaciones

    def _avisos(self, lineas: list[str]) -> list[str]:
        avisos = []
        if not lineas:
            ruta = self._ajustes.ue_log
            avisos.append(f"No hay registros del UE: no se puede leer {ruta} (NEMOTEL_LAB_DIR o NEMOTEL_LAB_LOGS).")
        if not self._colector.conectado() and self._colector.edad() is None:
            avisos.append("Sin conexión con el WebSocket de métricas del gNB: no hay datos de tráfico por UE.")
        return avisos

    def _ue_laboratorio(self, lineas: list[str], ahora: datetime) -> _UELab:
        a = self._ajustes
        fuente_inicial = f"ue.{a.netns or 'ue1'}"
        intentos = registros_ue.intentos(lineas, ahora, fuente=fuente_inicial)
        imsi_conf = registros_ue.imsi_de_config(a.ue_config)
        self._historial.guardar_intentos(intentos, imsi_conf)

        ident = resolver_identidad(
            ue_config=a.ue_config,
            ue_log=a.ue_log,
            netns_defecto=a.netns,
            lineas_cola=lineas,
            intentos_cola=intentos,
            historial=self._historial,
            ahora=ahora,
            usar_cabecera_disco=not self._lector_propio,
        )
        return _UELab(
            id=ident.id,
            imsi=ident.imsi,
            dnn=ident.dnn,
            rnti=ident.rnti,
            ip=ident.ip,
            bloqueado=self._historial.esta_bloqueado(ident.imsi),
            recuento=registros_ue.contar(lineas, ahora, fuente=ident.fuente_logs),
        )

    @staticmethod
    def _evidencia_trafico(t) -> list[Evidencia]:
        if not t.muestra:
            return []
        ts = datetime.fromtimestamp(t.muestra_ts, timezone.utc) if t.muestra_ts else None
        return [Evidencia.de_metrica(t.muestra, ts=ts, nota=(
            f"Última muestra del WebSocket de métricas del gNB para {t.rnti}: ul_brate y dl_brate en bit/s "
            f"(la subida actual, {t.ul_mbps} Mb/s, es la media de los últimos segundos)"))]

    def _observacion_en_celda(self, t, lab: _UELab, total_en_celda: int = 1) -> Observacion:
        """Un UE de la celda. Coincide por C-RNTI o, si el RNTI aún no consta pero solo hay un UE y existe sesión, se asocia."""
        es_lab = (lab.rnti is not None and t.rnti == lab.rnti) or (
            lab.rnti is None and total_en_celda == 1 and lab.imsi is not None and lab.ip is not None
        )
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
        return [
            Observacion(id=f"imsi-{b['imsi']}", rnti=b["rnti"], imsi=b["imsi"], bloqueado=True, controlable=True)
            for b in self._historial.bloqueados()
            if f"imsi-{b['imsi']}" not in presentes
        ]
