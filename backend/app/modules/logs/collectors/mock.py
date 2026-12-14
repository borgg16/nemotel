"""Fuente de ejemplo: registros y capturas inventados pero con la forma exacta de los del laboratorio.

Los registros son líneas de texto con el formato real de cada programa (OCUDU, srsue, Open5GS, el control de
NEMOTEL) y pasan por los mismos intérpretes que los reales. Cuentan una historia coherente: el core arranca,
el gNB se conecta al AMF, el UE se registra (con un primer intento fallido por un SQN desincronizado) y
recibe la IP 10.45.1.2.

Los paquetes son los del registro de un UE en una captura MAC real del laboratorio (`gnb_mac.pcap`, 37
paquetes). Para cada filtro rápido se guardan los paquetes que tshark devolvió con ese filtro.
"""

from datetime import datetime, timedelta, timezone

from ....core.estado import Estado
from .. import lectura, parsers, portal
from ..fuentes import Desconocida
from ..filtros import Criterio
from ..motor import componer
from ..schemas import DetallePaquete, EstadoLectura, Fuente, Fuentes, Paquete, Paquetes

RUTA = "/home/lab/arm/Logs"

# (segundos desde el arranque, línea sin fecha). Se fechan relativas a «ahora» para que parezcan recientes.
_GNB = [
    (0.0, "[GNB     ] [I] Built in Release mode using commit 0b806b928a on branch dev"),
    (0.4, "[GNB     ] [W] CPU0 scaling governor is not set to performance, which may hinder performance. You can set it to performance using the \"ocudu_performance\" script"),
    (0.4, "[GNB     ] [W] CPU1 scaling governor is not set to performance, which may hinder performance. You can set it to performance using the \"ocudu_performance\" script"),
    (0.4, "[GNB     ] [W] DRM KMS polling is enabled, which may hinder performance. You can disable it using the \"ocudu_performance\" script"),
    (0.9, "[CU-CP   ] [I] N2: Connection to AMF on 10.53.1.2:38412 was established"),
    (0.9, "[NGAP    ] [I] \"NG Setup Procedure\" started..."),
    (0.9, "[NGAP    ] [I] Tx PDU: NGSetupRequest"),
    (1.0, "[NGAP    ] [I] Rx PDU: NGSetupResponse"),
    (1.0, "[NGAP    ] [I] \"NG Setup Procedure\" finished successfully"),
    (1.0, "[CU-CP   ] [I] Connected to AMF. Supported PLMNs: 00101"),
    (1.1, "[DU-F1   ] [I] F1 Setup: Procedure completed successfully."),
    (1.2, "[MAC     ] [I] [     0.0] cell=0: Cell was activated"),
    (4.0, "[SCHED   ] [I] [    33.7] Processed slot events pci=1: prach(ra-rnti=0x39 preamble=0 ssb=0 tc-rnti=0x4601)"),
    (4.0, "[SCHED   ] [I] [    33.7] Slot decisions pci=1 t=42us (1 PDSCH, 0 PUSCHs, 0 PUCCHs): RAR: ra-rnti=0x39 rb=[0..3) tbs=10"),
    (4.1, "[DU-F1   ] [I] ue=0 c-rnti=0x4601 du_ue=0: F1 UE context created successfully."),
    (4.1, "[RRC     ] [I] ue=0 c-rnti=0x4601: CCCH UL rrcSetupRequest"),
    (4.1, "[RRC     ] [I] ue=0 c-rnti=0x4601: \"RRC Setup Procedure\" started..."),
    (4.2, "[RRC     ] [I] ue=0 c-rnti=0x4601: DCCH UL rrcSetupComplete"),
    (4.2, "[NGAP    ] [I] Tx PDU ue=0 ran_ue=0: InitialUEMessage"),
    (4.2, "[RRC     ] [I] ue=0 c-rnti=0x4601: \"RRC Setup Procedure\" finished successfully"),
    (4.3, "[NGAP    ] [I] Rx PDU ue=0 ran_ue=0 amf_ue=3: DownlinkNASTransport"),
    (4.6, "[NGAP    ] [W] ue=0 ran_ue=0 amf_ue=3: Authentication failure (synch failure) reported by the UE, retrying"),
    (4.8, "[RRC     ] [I] ue=0 c-rnti=0x4601: DCCH DL securityModeCommand"),
    (4.9, "[RRC     ] [I] ue=0 c-rnti=0x4601: DCCH UL securityModeComplete"),
    (5.0, "[RRC     ] [I] ue=0 c-rnti=0x4601: DCCH DL ueCapabilityEnquiry"),
    (5.0, "[RRC     ] [I] ue=0 c-rnti=0x4601: DCCH UL ueCapabilityInformation"),
    (5.2, "[NGAP    ] [I] Rx PDU ue=0 ran_ue=0 amf_ue=3: PDUSessionResourceSetupRequest"),
    (5.2, "[RRC     ] [I] ue=0 c-rnti=0x4601: DCCH DL rrcReconfiguration"),
    (5.3, "[RRC     ] [I] ue=0 c-rnti=0x4601: DCCH UL rrcReconfigurationComplete"),
    (5.3, "[NGAP    ] [I] Tx PDU ue=0 ran_ue=0 amf_ue=3: PDUSessionResourceSetupResponse"),
    (5.4, "[GTPU    ] [I] Tunnel added. teid=0x000001"),
    (61.0, "[RLC     ] [E] ue=0 DRB1 UL: Max number of RLC retransmissions reached (8)"),
]
# Ruido de PHY: una línea por slot (en el laboratorio son más de 100.000 en un cuarto de hora)
_GNB += [(6.0 + i * 0.5, f"[PHY     ] [I] [ {900 + i * 2}.6] PUCCH: rnti=0x4601 format=2 prb=[11, 12) symb=[4, 6) csi1=1111 sinr={7 + (i % 3) * 0.1:.1f}dB t=30.{i % 9}us") for i in range(80)]

_UE = [
    (3.5, "[NAS5G  ] [I] Switching on"),
    (3.5, "[NAS5G  ] [I] Requesting IMSI attach (IMSI=001010123456780)"),
    (3.5, "[NAS5G  ] [I] Sending Registration Request"),
    (3.6, "[RRC-NR ] [I] Proc \"Cell Selection\" - Completed with success."),
    (3.9, "[PHY-SA ] [I] [  330] PRACH: Transmitted preamble=0, tti_tx=334, CFO=-0.00 KHz, nof_sf=1, target_power=-1.0 dBm"),
    (4.0, "[RRC-NR ] [I] RA completed."),
    (4.1, "[RRC-NR ] [I] SRB0 - Rx rrcSetup (301 B)"),
    (4.5, "[NAS5G  ] [W] Authentication failure: SQN out of range (synch failure), sending AUTS"),
    (4.7, "[NAS5G  ] [I] Received Authentication Request"),
    (4.8, "[NAS5G  ] [I] Received Security Mode Command"),
    (5.1, "[NAS5G  ] [I] Received Registration Accept"),
    (5.3, "[NAS5G  ] [I] PDU Session Establishment successful. IP: 10.45.1.2"),
]
_UE += [(6.0 + i * 0.5, f"[PHY1-NR] [I] [ {9100 + i * 20}] PUCCH: cc=0, f=2 prb=11:1 symb=4:2 rnti=0x4601 cqi=15 , tti_tx={9104 + i * 20}") for i in range(60)]

_CORE = [
    (-2.0, "[amf] INFO: NF registered [Heartbeat:10s] (../lib/sbi/nf-sm.c:221)"),
    (-1.5, "[smf] INFO: PFCP associated [127.0.0.7]:8805 (../src/smf/pfcp-sm.c:184)"),
    (0.9, "[amf] INFO: gNB-N2 accepted[10.53.1.1]:38412 in ng-path module (../src/amf/ngap-sctp.c:113)"),
    (0.9, "[amf] INFO: [Added] Number of gNBs is now 1 (../src/amf/context.c:1273)"),
    (4.2, "[amf] INFO: InitialUEMessage (../src/amf/ngap-handler.c:437)"),
    (4.2, "[gmm] INFO: Registration request (../src/amf/gmm-sm.c:1323)"),
    (4.2, "[gmm] INFO: [suci-0-001-01-0000-0-0-0123456780]    SUCI (../src/amf/gmm-handler.c:172)"),
    (4.5, "[amf] WARNING: [imsi-001010123456780] Authentication failure(SYNCH failure) (../src/amf/gmm-sm.c:1915)"),
    (4.9, "[gmm] INFO: [imsi-001010123456780] Registration complete (../src/amf/gmm-sm.c:2716)"),
    (5.1, "[smf] INFO: UE SUPI[imsi-001010123456780] DNN[internet] IPv4[10.45.1.2] IPv6[] (../src/smf/npcf-handler.c:586)"),
    (5.1, "[upf] INFO: [Added] Number of UPF-Sessions is now 1 (../src/upf/context.c:212)"),
    (5.2, "[upf] INFO: UE F-SEID[UP:0xb21 CP:0x1b3] APN[internet] PDN-Type[1] IPv4[10.45.1.2] IPv6[] (../src/upf/context.c:498)"),
    (5.4, "[upf] ERROR: Invalid packet [IP version:6, Packet Length:48] (../src/upf/gtp-path.c:622)"),
    (5.4, "0000: 60000000 00083aff fe800000 00000000   `.....:........."),
    (5.4, "0010: 7f793ff7 88c3d70b ff020000 00000000   .y?............."),
    (9.0, "[upf] ERROR: Invalid packet [IP version:6, Packet Length:48] (../src/upf/gtp-path.c:622)"),
    (20.0, "[upf] ERROR: Invalid packet [IP version:6, Packet Length:48] (../src/upf/gtp-path.c:622)"),
]

_CONSOLA_UE = [
    "Reading configuration file /home/lab/arm/Config/ue_zmq.conf...",
    "Opening 1 channels in RF device=zmq with args=tx_port=tcp://127.0.0.1:2001,rx_port=tcp://127.0.0.1:2000",
    "Waiting PHY to initialize ... done!",
    "Attaching UE...",
    "Random Access Transmission: prach_occasion=0, preamble_index=0, ra-rnti=0x39, tti=334",
    "Random Access Complete.     c-rnti=0x4601, ta=0",
    "RRC Connected",
    "PDU Session Establishment successful. IP: 10.45.1.2",
    "RRC NR reconfiguration successful.",
]

_DURACION = 62.0  # segundos que cubre la historia: el último evento es «ahora»


def _fecha(ahora: datetime, t: float) -> datetime:
    return ahora - timedelta(seconds=_DURACION - t)


def _srsran(lineas, ahora):
    return [f"{_fecha(ahora, t).strftime('%Y-%m-%dT%H:%M:%S.%f')} {texto}" for t, texto in lineas]


def _open5gs(lineas, ahora):
    salida = []
    for t, texto in lineas:
        if texto[:4].isdigit():  # volcado hexadecimal: línea de continuación, sin fecha
            salida.append(texto)
        else:
            local = _fecha(ahora, t).astimezone()
            salida.append(f"{local.strftime('%m/%d %H:%M:%S.%f')[:-3]}: {texto}")
    return salida


def _control(ahora):
    z = lambda t: _fecha(ahora, t).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
    return [
        f"{z(-30)} usuario=lab accion=iniciar_todo resultado=ok laboratorio en marcha (core, gNB y UEs)",
        f"{z(-12)} usuario=lab accion=reiniciar_ue resultado=error el UE ue1 no se registró en 90 s",
        f"{z(3)} usuario=lab accion=reiniciar_ue resultado=ok UE ue1 registrado con IP 10.45.1.2 y ruta por defecto creada",
    ]


def _fuente(id_, nombre, bloque, tipo, fichero=None, ue=None, tamano=None, protocolos=None, detalle=None, ahora=None):
    return Fuente(
        id=id_, nombre=nombre, bloque=bloque, tipo=tipo, ue=ue, ruta=f"{RUTA}/{fichero}" if fichero else None,
        disponible=True, estado=Estado.ok, detalle=detalle, tamano_bytes=tamano, modificado=ahora, protocolos=protocolos,
    )


def _registros(ahora):
    return [
        _fuente("gnb", "gNB · registro", "gnb", "log", "gnb.log", tamano=13_008_896, ahora=ahora),
        _fuente("gnb.consola", "gNB · consola", "gnb", "consola", "gnb_consola.log", tamano=480_774, ahora=ahora),
        _fuente("core", "Core · open5gs_5gc", "core", "contenedor", detalle="docker logs del contenedor (AMF, SMF, UPF, NRF…)"),
        _fuente("ue.ue1", "UE ue1 · registro", "ue", "log", "ue.log", ue="ue1", tamano=5_226_496, ahora=ahora),
        _fuente("ue.ue1.consola", "UE ue1 · consola", "ue", "consola", "ue_ue1_consola.log", ue="ue1", tamano=4_353, ahora=ahora),
        _fuente("control", "Control de NEMOTEL", "control", "log", "nemotel_control.log", tamano=904, ahora=ahora),
        _fuente("portal", "Portal NEMOTEL", "control", "log", "nemotel_portal.log", tamano=512,
                detalle="Registro simulado del portal web", ahora=ahora),
    ]


def _capturas(ahora):
    vacia_ngap = Fuente(
        id="gnb.ngap", nombre="gNB · NGAP", bloque="gnb", tipo="captura", ruta=f"{RUTA}/gnb_ngap.pcap", disponible=True,
        estado=Estado.ok, detalle="Vacía: el gNB escribe la captura NGAP al pararse", tamano_bytes=0, modificado=ahora,
        protocolos="NGAP (N2, gNB ↔ AMF)",
    )
    return [
        _fuente("gnb.mac", "gNB · MAC", "gnb", "captura", "gnb_mac.pcap", tamano=8_295, protocolos="MAC-NR · RLC · PDCP · RRC · NAS-5GS", ahora=ahora),
        vacia_ngap,
        _fuente("ue.ue1.mac", "UE ue1 · MAC", "ue", "captura", "ue_mac_nr.pcap", ue="ue1", tamano=8_192, protocolos="MAC-NR · RLC · PDCP · RRC · NAS-5GS", ahora=ahora),
        vacia_ngap.model_copy(update={"id": "ue.ue1.nas", "nombre": "UE ue1 · NAS", "bloque": "ue", "ue": "ue1", "ruta": f"{RUTA}/ue_nas.pcap",
                                      "detalle": "Vacía: el UE escribe la captura NAS al pararse", "protocolos": "NAS-5GS (UE ↔ AMF)"}),
    ]


def fuentes(ahora: datetime | None = None) -> Fuentes:
    ahora = ahora or datetime.now(timezone.utc)
    return Fuentes(
        ts=ahora,
        source="mock",
        registros=_registros(ahora),
        capturas=_capturas(ahora),
        ues=[parsers.resumen_ue("ue1", "001010123456780", _CONSOLA_UE)],
        tshark="TShark (Wireshark) 4.6.9 (datos de ejemplo)",
    )


def _eventos_portal(ahora: datetime):
    lineas = _srsran([
        (120, "[PORTAL ] [I] Portal NEMOTEL iniciado con fuente de ejemplo (mock)"),
        (45, "[PORTAL ] [I] Colectores simulados activos: Salud, Seguridad UE, Mapa y Logs"),
    ], ahora)
    return parsers.eventos_srsran(lineas, "portal", "control")


_CONSOLA_GNB = ["--== OCUDU gNB ==--", "Connecting to AMF on 10.53.1.2:38412", "==== gNB started ==="]

# Cómo se generan los eventos de ejemplo de cada fuente (una fuente nueva se añade aquí)
_GENERADORES = {
    "gnb": lambda ahora: parsers.eventos_srsran(_srsran(_GNB, ahora), "gnb", "gnb"),
    "ue.ue1": lambda ahora: parsers.eventos_srsran(_srsran(_UE, ahora), "ue.ue1", "ue"),
    "core": lambda ahora: parsers.eventos_open5gs(_open5gs(_CORE, ahora), "core", ahora=ahora),
    "control": lambda ahora: parsers.eventos_control(_control(ahora)),
    "ue.ue1.consola": lambda _ahora: parsers.eventos_consola(_CONSOLA_UE, "ue.ue1.consola", "ue"),
    "portal": _eventos_portal,
    "gnb.consola": lambda _ahora: parsers.eventos_consola(_CONSOLA_GNB, "gnb.consola", "gnb"),
}


def _eventos_de(fuente_id: str, ahora: datetime):
    generar = _GENERADORES.get(fuente_id)
    if generar is None:
        raise Desconocida(fuente_id)
    return generar(ahora)


def _elegidas(ids, registros: dict, bloques) -> list[str]:
    """Las fuentes pedidas (todas menos las consolas si no se pide ninguna), del bloque del filtro rápido."""
    if ids:
        primer_ue = next((k for k, f in registros.items() if f.bloque == "ue" and f.tipo == "log"), None)
        normalizados = [primer_ue if (i == "ue" and primer_ue) else i for i in ids]
        if desconocidas := [i for i in normalizados if i not in registros]:
            raise Desconocida(", ".join(desconocidas))
        elegidas = list(dict.fromkeys(normalizados))
    else:
        elegidas = [i for i, f in registros.items() if f.tipo != "consola"]
    return [i for i in elegidas if registros[i].bloque in bloques] if bloques else elegidas


def _lectura(fuente: str, evs: list) -> EstadoLectura:
    fechas = [e.ts for e in evs if e.ts]
    return EstadoLectura(fuente=fuente, estado=Estado.ok, leidos_bytes=sum(len(e.crudo) + 1 for e in evs),
                         desde=min(fechas, default=None))


def eventos(ids, criterio: Criterio, *, limite: int, max_bytes: int, agrupar: bool, filtro_id=None, ahora: datetime | None = None):
    ahora = ahora or datetime.now(timezone.utc)
    registros = {f.id: f for f in _registros(ahora)}
    todos, lecturas = [], []
    for i in _elegidas(ids, registros, criterio.rapido.bloques):
        evs = _eventos_de(i, ahora)
        todos += evs
        lecturas.append(_lectura(i, evs))
    return componer(todos, lecturas, criterio, limite=limite, agrupar=agrupar, source="mock", filtro_id=filtro_id, ahora=ahora)


# (número, segundos desde el primero, longitud, protocolo, info, dirección, rnti, aviso)
_PAQUETES = [   (1, 0.0, 123, 'NR RRC', 'SIB1', 'DL', '0xffff', None),
    (2, 0.198663, 53, 'MAC-NR', 'RAR (RA-RNTI=57) (RAPID=0 TA=0 Temp C-RNTI=17921)', 'DL', '0x0039', None),
    (   3,
        0.208182,
        54,
        'NR RRC',
        'RRC Setup Request (Short BSR LCG ID=0 BS=1) (Padding 1 bytes)',
        'UL',
        '0x4601',
        None),
    (4, 0.209525, 50, 'MAC-NR', 'DL-SCH (Contention Resolution)', 'DL', '0x4601', None),
    (5, 0.217934, 352, 'NR RRC', 'RRC Setup (Padding 4 bytes)', 'DL', '0x4601', None),
    (   6,
        0.266034,
        571,
        'NR RRC/NAS-5GS',
        'RRC Setup Complete, Registration request [33-bytes] (Short BSR LCG ID=0 BS=5) (Padding 488 bytes)',
        'UL',
        '0x4601',
        None),
    (   7,
        0.266614,
        196,
        'RLC-NR',
        'UEId=1 [DL] [AM] SRB:1 [CONTROL] ACK_SN=1 (Padding 147 bytes)',
        'DL',
        '0x4601',
        None),
    (8, 0.274595, 94, 'MAC-NR', 'UL-SCH (Short BSR LCG ID=0 BS=0) (Padding 48 bytes)', 'UL', '0x4601', None),
    (   9,
        0.279072,
        212,
        'NR RRC/NAS-5GS',
        'DL Information Transfer, Authentication request [51-bytes] (Padding 113 bytes)',
        'DL',
        '0x4601',
        None),
    (10, 0.326183, 212, 'MAC-NR', 'DL-SCH (TAG=0 TA=30) (Padding 166 bytes)', 'DL', '0x4601', None),
    (   11,
        0.32729,
        212,
        'NR RRC/NAS-5GS',
        'DL Information Transfer, Authentication request [51-bytes] (Padding 113 bytes)',
        'DL',
        '0x4601',
        'warning'),
    (   12,
        0.341909,
        571,
        'NR RRC/NAS-5GS',
        'UEId=1 [UL] [AM] SRB:1 [CONTROL] ACK_SN=1 || , UL Information Transfer, Authentication response [30-bytes] '
        '(Short BSR LCG ID=0 BS=5) (Padding 486 bytes)',
        'UL',
        '0x4601',
        None),
    (   13,
        0.343024,
        212,
        'RLC-NR',
        'UEId=1 [DL] [AM] SRB:1 [CONTROL] ACK_SN=2 (Padding 163 bytes)',
        'DL',
        '0x4601',
        None),
    (   14,
        0.34949,
        212,
        'NR RRC/NAS-5GS',
        'DL Information Transfer, Security mode command [28-bytes] (Padding 136 bytes)',
        'DL',
        '0x4601',
        None),
    (   15,
        0.351121,
        103,
        'RLC-NR',
        'UEId=1 [UL] [AM] SRB:1 [CONTROL] ACK_SN=1 (Short BSR LCG ID=0 BS=1) (Padding 52 bytes)',
        'UL',
        '0x4601',
        None),
    (   16,
        0.359151,
        62,
        'RLC-NR',
        'UEId=1 [UL] [AM] SRB:1 [CONTROL] ACK_SN=2 || UEId=1 [UL] [AM] SRB:1 [DATA] SN=2 [8-bytes.. (Short BSR LCG '
        'ID=0 BS=7)',
        'UL',
        '0x4601',
        None),
    (   17,
        0.369039,
        131,
        'NR RRC/NAS-5GS/NAS-5GS',
        'UL Information Transfer, Security mode complete, Registration request (Short BSR LCG ID=0 BS=7) (Padding 22 '
        'bytes)',
        'UL',
        '0x4601',
        None),
    (   18,
        0.369462,
        212,
        'RLC-NR',
        'UEId=1 [DL] [AM] SRB:1 [CONTROL] ACK_SN=3 (Padding 163 bytes)',
        'DL',
        '0x4601',
        None),
    (19, 0.378392, 127, 'MAC-NR', 'UL-SCH (Short BSR LCG ID=0 BS=0) (Padding 81 bytes)', 'UL', '0x4601', None),
    (20, 0.387142, 59, 'NR RRC', 'Security Mode Command [9-bytes] (Padding 2 bytes)', 'DL', '0x4601', 'serious'),
    (   21,
        0.41325,
        571,
        'NR RRC',
        'UEId=1 [UL] [AM] SRB:1 [CONTROL] ACK_SN=3 || , Security Mode Complete [8-bytes] (Short BSR LCG ID=0 BS=2) '
        '(Padding 508 bytes)',
        'UL',
        '0x4601',
        None),
    (   22,
        0.41527,
        65,
        'RLC-NR',
        'UEId=1 [DL] [AM] SRB:1 [CONTROL] ACK_SN=4 || UEId=1 [DL] [AM] SRB:1 [DATA] SN=3 [13-bytes..',
        'DL',
        '0x4601',
        None),
    (23, 0.416558, 54, 'NR RRC', 'UE Capability Enquiry (Padding 3 bytes)', 'DL', '0x4601', None),
    (24, 0.422139, 71, 'MAC-NR', 'UL-SCH (Short BSR LCG ID=0 BS=0) (Padding 25 bytes)', 'UL', '0x4601', None),
    (   25,
        0.455007,
        571,
        'NR RRC',
        'UEId=1 [UL] [AM] SRB:1 [CONTROL] ACK_SN=4 || , UE Capability Information [36-bytes] (Short BSR LCG ID=0 '
        'BS=6) (Padding 480 bytes)',
        'UL',
        '0x4601',
        None),
    (   26,
        0.457459,
        106,
        'RLC-NR',
        'UEId=1 [DL] [AM] SRB:1 [CONTROL] ACK_SN=5 || UEId=1 [DL] [AM] SRB:1 [DATA] SN=4 [54-bytes..',
        'DL',
        '0x4601',
        None),
    (   27,
        0.458615,
        54,
        'NR RRC/NAS-5GS',
        'DL Information Transfer, Registration accept (Padding 3 bytes)',
        'DL',
        '0x4601',
        None),
    (28, 0.463068, 100, 'MAC-NR', 'UL-SCH (Short BSR LCG ID=0 BS=0) (Padding 54 bytes)', 'UL', '0x4601', None),
    (   29,
        0.497288,
        571,
        'NR RRC/NAS-5GS',
        'UEId=1 [UL] [AM] SRB:1 [CONTROL] ACK_SN=5 || , UL Information Transfer, Registration complete [19-bytes] || '
        ', UL Information Transfer, UL NAS transport, PDU session establishment request [44-bytes] (Short BSR LCG '
        'ID=0 BS=7) (Padding 449 bytes)',
        'UL',
        '0x4601',
        None),
    (30, 0.499293, 54, 'RLC-NR', 'UEId=1 [DL] [AM] SRB:1 [CONTROL] ACK_SN=7 (Padding 5 bytes)', 'DL', '0x4601', None),
    (31, 0.505091, 131, 'MAC-NR', 'UL-SCH (Short BSR LCG ID=0 BS=0) (Padding 85 bytes)', 'UL', '0x4601', None),
    (   32,
        0.580073,
        106,
        'NR RRC/NAS-5GS',
        'DL Information Transfer, Configuration update command [58-bytes] (Padding 0 bytes)',
        'DL',
        '0x4601',
        None),
    (   33,
        0.602078,
        555,
        'NR RRC/NAS-5GS',
        'UEId=1 [UL] [AM] SRB:1 [CONTROL] ACK_SN=6 || , UL Information Transfer, Configuration update complete '
        '[19-bytes] (Short BSR LCG ID=0 BS=4) (Padding 481 bytes)',
        'UL',
        '0x4601',
        None),
    (34, 0.604355, 54, 'RLC-NR', 'UEId=1 [DL] [AM] SRB:1 [CONTROL] ACK_SN=8 (Padding 5 bytes)', 'DL', '0x4601', None),
    (   35,
        0.606284,
        166,
        'NR RRC/NAS-5GS',
        'RRC Reconfiguration, DL NAS transport, PDU session establishment accept [116-bytes] (Padding 2 bytes)',
        'DL',
        '0x4601',
        None),
    (36, 0.609709, 77, 'MAC-NR', 'UL-SCH (Short BSR LCG ID=0 BS=0) (Padding 31 bytes)', 'UL', '0x4601', None),
    (   37,
        0.657107,
        555,
        'NR RRC',
        'UEId=1 [UL] [AM] SRB:1 [CONTROL] ACK_SN=7 || , RRC Reconfiguration Complete [8-bytes] || , Measurement '
        'Report[UNKNOWN PER: 10.9 Unconstrained] [52-bytes] (Short BSR LCG ID=2 BS=7) (Padding 436 bytes)',
        'UL',
        '0x4601',
        'warning')]

# Paquetes que devolvió tshark para cada filtro rápido sobre esa captura
_POR_FILTRO = {   'acceso': [2, 3],
    'bajada': [1, 2, 4, 5, 7, 9, 10, 11, 13, 14, 18, 20, 22, 23, 26, 27, 30, 32, 34, 35],
    'capacidades': [23, 25, 35, 37],
    'errores': [11, 20, 37],
    'ngap': [],
    'pdu': [29, 35],
    'registro': [6, 17, 27, 29],
    'rrc': [1, 3, 5, 6, 9, 11, 12, 14, 17, 20, 21, 23, 25, 27, 29, 32, 33, 35, 37],
    'seguridad': [9, 11, 12, 14, 17, 20, 21],
    'senalizacion': [1, 3, 5, 6, 9, 11, 12, 14, 17, 20, 21, 23, 25, 27, 29, 32, 33, 35, 37],
    'subida': [3, 6, 8, 12, 15, 16, 17, 19, 21, 24, 25, 28, 29, 31, 33, 36, 37]}

_INICIO_CAPTURA = 50.0  # la captura empieza cuando el UE se conecta (segundo 50 de 62)


def _lista(ahora: datetime) -> list[Paquete]:
    t0 = _fecha(ahora, _INICIO_CAPTURA)
    return [
        Paquete(numero=n, ts=t0 + timedelta(seconds=dt), longitud=lon, protocolo=proto, info=info, direccion=dir_, rnti=rnti,
                aviso=Estado(aviso) if aviso else None)
        for n, dt, lon, proto, info, dir_, rnti, aviso in _PAQUETES
    ]


def paquetes(captura_id: str, filtro_ws: str | None, *, limite: int, filtro_id: str | None = None, ahora: datetime | None = None) -> Paquetes:
    ahora = ahora or datetime.now(timezone.utc)
    captura = next((c for c in _capturas(ahora) if c.id == captura_id), None)
    if captura is None:
        raise Desconocida(captura_id)
    base = dict(ts=ahora, source="mock", captura=captura, filtro=filtro_id, filtro_wireshark=filtro_ws)
    if captura.tamano_bytes == 0:
        return Paquetes(**base, paquetes=[], truncado=False, aviso=captura.detalle)
    lista = _lista(ahora)
    aviso = None
    if filtro_id in _POR_FILTRO:
        numeros = set(_POR_FILTRO[filtro_id])
        lista = [p for p in lista if p.numero in numeros]
    elif filtro_ws:
        aviso = "Con datos de ejemplo solo se aplican los filtros rápidos; con el laboratorio, tshark aplica cualquier filtro"
    orden = f"wireshark -r {captura.ruta}" + (f" -Y '{filtro_ws}'" if filtro_ws else "")
    return Paquetes(**base, paquetes=lista[:limite], truncado=len(lista) > limite, aviso=aviso, orden_wireshark=orden)


def detalle(captura_id: str, numero: int) -> DetallePaquete:
    if captura_id not in {c.id for c in _capturas(datetime.now(timezone.utc))}:
        raise Desconocida(captura_id)
    p = next((x for x in _PAQUETES if x[0] == numero), None)
    if p is None:
        raise Desconocida(numero)
    n, _dt, lon, proto, info, dir_, rnti, _aviso = p
    texto = (
        f"Frame {n}: Packet, {lon} bytes on wire, {lon} bytes captured\n"
        f"    [Protocols in frame: {proto}]\n"
        f"MAC-NR {'DL' if dir_ == 'DL' else 'UL'}\n"
        f"    [Context (RNTI={int(rnti, 16) if rnti else '?'})]\n"
        f"        [Direction: {'Downlink (1)' if dir_ == 'DL' else 'Uplink (0)'}]\n"
        f"        [RNTI: {rnti}]\n"
        f"{proto}\n"
        f"    {info}\n\n"
        "(Datos de ejemplo: con el laboratorio aquí aparece el árbol completo que da tshark -V)"
    )
    return DetallePaquete(captura=captura_id, numero=numero, texto=texto)
