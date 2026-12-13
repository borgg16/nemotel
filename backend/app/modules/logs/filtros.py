"""Filtros rápidos: un clic y la vista queda filtrada, tanto en los registros como en las capturas.

Cada filtro lleva las dos caras del mismo procedimiento:
  - `logs`: qué líneas de los registros del gNB, del core y de los UEs lo cuentan.
  - `wireshark`: el filtro de visualización de Wireshark equivalente para las capturas PCAP. Son los
    protocolos que se configuraron al instalar el laboratorio (DLT_USER: 148 → nas-5gs, 149 → udp con
    MAC-NR heurístico, 152 → ngap, 157 → mac-nr-framed) y el filtro `nr-rrc` que se usó entonces.

Los tipos de mensaje NAS (TS 24.501, tabla 9.7.1): 0x41-0x44 registro, 0x56-0x5a autenticación,
0x5d-0x5f modo de seguridad; 0xc1-0xd4 sesión PDU. Las pruebas comprueban que tshark acepta cada filtro.
"""

import re
from datetime import datetime

from .schemas import ORDEN_NIVEL, Evento, FiltroLogs, FiltroRapido

# Capas que repiten una línea por slot o por TTI: inundan el registro y casi nunca explican un fallo.
CAPAS_RUIDO = ["PHY*", "SCHED", "MAC", "MAC-NR", "STCK", "FAPI", "OFH"]

# Capas de señalización (lo que se mira para seguir un procedimiento)
CAPAS_SENALIZACION = [
    "NGAP", "RRC", "RRC-NR", "NAS5G", "NAS", "CU-CP", "CU-UEMNG", "DU-F1", "CU-CP-F1", "SEC", "USIM", "GNB",
]

FILTROS: list[FiltroRapido] = [
    FiltroRapido(
        id="errores",
        nombre="Errores y avisos",
        descripcion="Solo lo que el gNB, el core o el UE marcaron como aviso, error o fallo. En las capturas, los paquetes malformados o con aviso experto de Wireshark.",
        grupo="diagnostico",
        logs=FiltroLogs(nivel_min="warning"),
        wireshark="_ws.malformed || _ws.expert.severity >= warning",
    ),
    FiltroRapido(
        id="senalizacion",
        nombre="Solo señalización",
        descripcion="Quita el ruido de radio (PHY, planificador, MAC) y deja RRC, NGAP, NAS y el core.",
        grupo="diagnostico",
        logs=FiltroLogs(excluir_capas=CAPAS_RUIDO),
        wireshark="nr-rrc || nas-5gs || ngap",
    ),
    FiltroRapido(
        id="registro",
        nombre="Registro del UE",
        descripcion="Del «Registration request» al «Registration complete» (o el rechazo): si el UE no llega a la red, empieza aquí.",
        grupo="procedimiento",
        logs=FiltroLogs(
            patron=(
                r"registration (request|accept|complete|reject)|IMSI attach|Attaching UE|attach (request|accept|complete|reject|fail)"
                r"|InitialUEMessage|RRC Connected|\bGUTI\b"
            ),  # no «registration with NRF» (son las funciones del core) ni «Attaching dl_teid» (túnel)
            excluir_capas=CAPAS_RUIDO,
        ),
        wireshark="nas-5gs.mm.message_type in {0x41, 0x42, 0x43, 0x44}",
        capturas=["mac", "nas", "ngap"],
    ),
    FiltroRapido(
        id="seguridad",
        nombre="Autenticación y seguridad",
        descripcion="Autenticación 5G-AKA y modo de seguridad NAS y RRC. Un fallo aquí suele ser una clave o un OPc que no coincide con la base de suscriptores.",
        grupo="procedimiento",
        logs=FiltroLogs(
            patron=r"authenticat|security ?mode|securityModeCommand|securityModeComplete|\bAKA\b|integrity|cipher",
            excluir_capas=CAPAS_RUIDO,
        ),
        wireshark=(
            "nas-5gs.mm.message_type in {0x56, 0x57, 0x58, 0x59, 0x5a, 0x5d, 0x5e, 0x5f}"
            " || nr-rrc.securityModeCommand_element || nr-rrc.securityModeComplete_element"
        ),
        capturas=["mac", "nas"],
    ),
    FiltroRapido(
        id="pdu",
        nombre="Sesión PDU",
        descripcion="Establecimiento y liberación de la sesión de datos: la IP que recibe el UE y la sesión en el UPF.",
        grupo="procedimiento",
        logs=FiltroLogs(
            patron=r"pdu ?session|PDUSession|UPF-Sessions|F-SEID|DNN\[|IPv4\[|IP: \d",
            excluir_capas=CAPAS_RUIDO,
        ),
        wireshark="nas-5gs.sm.message_type || ngap.procedureCode == 29 || ngap.procedureCode == 28",
        capturas=["mac", "nas", "ngap"],
    ),
    FiltroRapido(
        id="rrc",
        nombre="Señalización RRC",
        descripcion="Todos los mensajes RRC entre el gNB y el UE. Es el filtro «nr-rrc» que se usó al instalar el laboratorio.",
        grupo="procedimiento",
        logs=FiltroLogs(capas=["RRC", "RRC-NR"]),
        wireshark="nr-rrc",
        capturas=["mac"],
    ),
    FiltroRapido(
        id="ngap",
        nombre="NGAP · interfaz N2",
        descripcion="La conversación del gNB con el AMF: NG Setup, InitialUEMessage, contexto del UE. Si el gNB no ve al core, mira aquí.",
        grupo="procedimiento",
        logs=FiltroLogs(capas=["NGAP", "CU-CP", "amf", "ngap"], patron=r"ngap|n2|amf|ng setup|gNB-N2|sctp"),
        wireshark="ngap",
        capturas=["ngap"],
    ),
    FiltroRapido(
        id="acceso",
        nombre="Acceso aleatorio",
        descripcion="PRACH, respuesta RAR y RRC Setup Request: el primer contacto del UE con la celda.",
        grupo="radio",
        logs=FiltroLogs(patron=r"prach|random access|\bRAR\b|ra-rnti|RA completed|rrcSetupRequest|Msg3"),
        wireshark="mac-nr.rar || nr-rrc.rrcSetupRequest_element",
        capturas=["mac"],
    ),
    FiltroRapido(
        id="capacidades",
        nombre="Capacidades y reconfiguración",
        descripcion="Capacidades que declara el UE, reconfiguración RRC e informes de medida.",
        grupo="radio",
        logs=FiltroLogs(patron=r"capabilit|reconfiguration|measurement ?report"),
        wireshark=(
            "nr-rrc.ueCapabilityEnquiry_element || nr-rrc.ueCapabilityInformation_element"
            " || nr-rrc.rrcReconfiguration_element || nr-rrc.rrcReconfigurationComplete_element"
            " || nr-rrc.measurementReport_element"
        ),
        capturas=["mac"],
    ),
    FiltroRapido(
        id="subida",
        nombre="Solo subida (UL)",
        descripcion="Lo que envía el UE al gNB.",
        grupo="radio",
        wireshark="mac-nr.direction == 0",
        capturas=["mac"],
    ),
    FiltroRapido(
        id="bajada",
        nombre="Solo bajada (DL)",
        descripcion="Lo que envía el gNB al UE.",
        grupo="radio",
        wireshark="mac-nr.direction == 1",
        capturas=["mac"],
    ),
    FiltroRapido(
        id="control",
        nombre="Acciones del operador",
        descripcion="Arranques, paradas y reinicios hechos desde NEMOTEL, con el usuario y el resultado.",
        grupo="diagnostico",
        logs=FiltroLogs(bloques=["control"]),
    ),
]

POR_ID = {f.id: f for f in FILTROS}


def filtro(filtro_id: str) -> FiltroRapido:
    """El filtro rápido con ese id. KeyError si no existe."""
    return POR_ID[filtro_id]


def _capa_coincide(capa: str | None, lista: list[str] | tuple[str, ...]) -> bool:
    if not capa:
        return False
    c = capa.lower()
    for patron in lista:
        p = patron.lower()
        if (p.endswith("*") and c.startswith(p[:-1])) or c == p:
            return True
    return False


def capa_en(capa: str | None, lista: list[str] | tuple[str, ...]) -> bool:
    """Si la capa está en la lista (sin distinguir mayúsculas; «PHY*» vale para PHY, PHY1-NR…)."""
    return _capa_coincide(capa, lista)


class Criterio:
    """Todos los filtros de la vista de registros juntos: el rápido y los que el operador elige a mano."""

    def __init__(
        self,
        *,
        rapido: FiltroLogs | None = None,
        nivel_min: str | None = None,
        capas: list[str] | None = None,
        texto: str | None = None,
        ocultar_ruido: bool = False,
        desde: datetime | None = None,
    ):
        self.rapido = rapido or FiltroLogs()
        self.desde = desde  # solo lo escrito desde ese momento (Resumen: desde que arrancó el laboratorio)
        self.nivel_min = nivel_min
        self.capas = capas or None
        self.texto = (texto or "").strip().lower() or None
        self.ocultar_ruido = ocultar_ruido
        self.patron = re.compile(self.rapido.patron, re.IGNORECASE) if self.rapido.patron else None
        excluir = list(self.rapido.excluir_capas or [])
        if ocultar_ruido:
            excluir += CAPAS_RUIDO
        self._descartables = tuple(sorted(set(excluir)))

    def descartables(self) -> tuple[str, ...]:
        """Capas que esta vista nunca enseña: se pueden apartar al leer, sin interpretarlas."""
        return self._descartables

    def admite(self, e: Evento, *, con_nivel: bool = True) -> bool:
        """Si el evento pasa todos los filtros. Con `con_nivel=False` se ignora el nivel: es lo que cuentan
        los botones de nivel (cuántos avisos, graves… hay con el resto de filtros)."""
        pruebas = [self._por_fecha, self._por_bloque, self._no_descartada, self._por_rapido, self._por_capas, self._por_texto]
        if con_nivel:
            pruebas.insert(2, self._por_nivel)
        return all(prueba(e) for prueba in pruebas)

    def _por_fecha(self, e: Evento) -> bool:
        """Con `desde`, una línea sin fecha no se puede situar: se descarta antes que contarla como nueva."""
        return self.desde is None or (e.ts is not None and e.ts >= self.desde)

    def _por_bloque(self, e: Evento) -> bool:
        return not self.rapido.bloques or e.bloque in self.rapido.bloques

    def _no_descartada(self, e: Evento) -> bool:
        return not self._descartables or not _capa_coincide(e.capa, self._descartables)

    def _por_nivel(self, e: Evento) -> bool:
        minimos = (m for m in (self.rapido.nivel_min, self.nivel_min) if m)
        return all(ORDEN_NIVEL[e.nivel] >= ORDEN_NIVEL[m] for m in minimos)

    def _por_rapido(self, e: Evento) -> bool:
        """Un filtro rápido con capas y patrón acepta lo que cumpla cualquiera de los dos (NGAP: la capa en el
        gNB, el texto en el core, que no tiene capas con ese nombre)."""
        capas = self.rapido.capas
        if not capas and not self.patron:
            return True
        return bool(capas and _capa_coincide(e.capa, capas)) or bool(self.patron and self.patron.search(e.crudo))

    def _por_capas(self, e: Evento) -> bool:
        return not self.capas or _capa_coincide(e.capa, self.capas)

    def _por_texto(self, e: Evento) -> bool:
        return not self.texto or self.texto in e.crudo.lower()
