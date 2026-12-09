"""Ensamblado de la fuente real: cómo los datos de Prometheus, del gNB y del core se convierten en
estados. Se prueba con fuentes simuladas (tests/fakes_salud.py), sin laboratorio."""

import textwrap

import pytest

from app.core.estado import Estado
from app.modules.salud.collectors import real
from app.modules.salud.umbrales import ConfigUmbrales, Limites, cargar_umbrales, umbrales_por_defecto
from tests.fakes_salud import (
    AHORA, CoreFalso, GnbFalso, PrometheusFalso, RAM_TOTAL, construir, fila, fuentes, indicador,
    serie, tarjeta, ue, ue_con_trafico,
)


def umbrales_diseno() -> ConfigUmbrales:
    """Umbrales del laboratorio con el SNR del diseño (radio real: aviso 15 dB, crítico 8 dB)."""
    base = umbrales_por_defecto()
    return ConfigUmbrales(limites={**base.limites, "ue.snr_db": Limites(warn=15, crit=8, sentido="bajo")},
                          sondas=base.sondas)


# --- un sistema sano ---

def test_un_sistema_sano_sale_correcto_y_nominal():
    r = construir()
    g = r.overview.global_status
    assert g.state is Estado.ok
    assert g.headline == "Sistema nominal"
    assert all(t.state is Estado.ok for t in r.overview.cards)


def test_las_cuatro_tarjetas_salen_en_orden():
    assert [t.id for t in construir().overview.cards] == ["gnb", "core", "ues", "host"]


def test_las_cifras_del_gnb_salen_de_prometheus_en_porcentaje_del_equipo():
    t = tarjeta(construir(), "gnb")
    assert indicador(t, "ram").value == 17.0
    assert indicador(t, "ram_gb").value == round(0.17 * RAM_TOTAL / 1024**3, 2)
    assert indicador(t, "cpu").value == 10.0  # 1,6 núcleos de 16
    assert indicador(t, "cpu").note == "≈1,6 núcleos"


def test_nada_se_presenta_como_dato_de_ejemplo():
    r = construir()
    fuentes_usadas = {i.source for t in r.overview.cards for i in t.indicators}
    assert "mock" not in fuentes_usadas
    assert fila(r, "ram_gnb").source != "mock"


# --- los umbrales deciden el estado ---

@pytest.mark.parametrize(
    "porcentaje, estado",
    [(79.0, Estado.ok), (80.0, Estado.warning), (89.9, Estado.warning), (90.0, Estado.critical)],
)
def test_la_ram_del_gnb_cambia_de_estado_en_los_limites(porcentaje, estado):
    r = construir(fuentes(prom=PrometheusFalso(Q_GNB_RAM_BYTES=porcentaje / 100 * RAM_TOTAL)))
    assert indicador(tarjeta(r, "gnb"), "ram").state is estado
    assert fila(r, "ram_gnb").state is estado
    assert tarjeta(r, "gnb").state is estado
    assert r.overview.global_status.state is estado


def test_el_titular_nombra_lo_que_esta_mal_y_el_detalle_el_umbral():
    r = construir(fuentes(prom=PrometheusFalso(Q_GNB_RAM_BYTES=0.92 * RAM_TOTAL)))
    g = r.overview.global_status
    assert g.state is Estado.critical
    assert g.headline == "Uso de memoria gNB al 92,0 %"
    assert "crítico" in g.detail and "90" in g.detail


def test_un_aviso_dice_aviso_en_el_detalle():
    r = construir(fuentes(prom=PrometheusFalso(Q_GNB_RAM_BYTES=0.85 * RAM_TOTAL)))
    assert r.overview.global_status.state is Estado.warning
    assert "aviso" in r.overview.global_status.detail


def test_el_estado_global_es_el_peor_de_todos():
    prom = PrometheusFalso(Q_GNB_RAM_BYTES=0.85 * RAM_TOTAL, Q_HOST_CPU=97.0)  # aviso del gNB y crítico del equipo
    r = construir(fuentes(prom=prom))
    assert r.overview.global_status.state is Estado.critical


def test_los_umbrales_salen_del_fichero_no_del_codigo(tmp_path):
    ruta = tmp_path / "u.yaml"
    ruta.write_text(textwrap.dedent("""
        gnb:
          ram_pct: {warn: 10, crit: 15}
    """), encoding="utf-8")
    r = construir(fuentes(umbrales=cargar_umbrales(ruta)))  # el gNB usa 17 %
    assert indicador(tarjeta(r, "gnb"), "ram").state is Estado.critical
    assert indicador(tarjeta(r, "gnb"), "ram").thresholds.crit == 15


def test_los_indicadores_con_umbral_los_llevan_en_la_respuesta():
    ind = indicador(tarjeta(construir(), "host"), "cpu")
    assert (ind.thresholds.warn, ind.thresholds.crit) == (80.0, 95.0)


# --- el proceso del gNB ---

def test_un_gnb_detenido_es_critico():
    r = construir(fuentes(prom=PrometheusFalso(Q_GNB_PROCS=0.0, Q_GNB_RAM_BYTES=None, Q_GNB_CPU_NUCLEOS=None)))
    assert fila(r, "proceso_gnb").state is Estado.critical
    assert fila(r, "proceso_gnb").value == "Detenido"
    assert tarjeta(r, "gnb").state is Estado.critical
    assert r.overview.global_status.state is Estado.critical
    assert r.overview.global_status.headline == "Proceso gnb: Detenido"


def test_un_gnb_detenido_no_muestra_ram_ni_cpu_como_correctas():
    # Prometheus puede seguir devolviendo 0 para un grupo sin procesos: ese 0 no es una medida
    r = construir(fuentes(prom=PrometheusFalso(Q_GNB_PROCS=0.0, Q_GNB_RAM_BYTES=0.0, Q_GNB_CPU_NUCLEOS=0.0)))
    indicadores = {i.id: i for i in tarjeta(r, "gnb").indicators}
    assert indicadores["ram"].state is Estado.nodata and indicadores["cpu"].state is Estado.nodata
    assert fila(r, "ram_gnb").state is Estado.nodata and fila(r, "cpu_gnb").state is Estado.nodata
    assert tarjeta(r, "gnb").state is Estado.critical  # sigue crítico por el proceso detenido


def test_un_gnb_en_marcha_muestra_su_uptime():
    assert fila(construir(), "proceso_gnb").value == "Activo (1 min 36 s)"


def test_si_el_exportador_de_procesos_cae_no_se_dice_que_el_gnb_este_parado():
    r = construir(fuentes(prom=PrometheusFalso(Q_PROCESOS_UP=0.0)))
    assert fila(r, "proceso_gnb").state is Estado.nodata
    assert fila(r, "proceso_gnb").value is None
    assert fila(r, "funciones_core").state is Estado.nodata
    assert r.overview.global_status.state is Estado.nodata  # sin datos, pero no «crítico» ni «correcto»


# --- Prometheus caído ---

def test_con_prometheus_caido_nada_sale_correcto():
    r = construir(fuentes(prom=PrometheusFalso(caido=True)))
    assert r.overview.global_status.state is Estado.nodata
    for t in r.overview.cards:
        if t.id != "ues":  # los UEs no dependen de Prometheus
            assert t.state is Estado.nodata, t.id
    assert fila(r, "ram_gnb").state is Estado.nodata
    assert fila(r, "ram_gnb").value is None


def test_con_prometheus_caido_el_titular_lo_dice():
    r = construir(fuentes(prom=PrometheusFalso(caido=True)))
    assert "sin datos" in r.overview.global_status.headline


def test_con_prometheus_caido_los_ues_siguen_llegando_por_el_gnb():
    r = construir(fuentes(prom=PrometheusFalso(caido=True)))
    assert len(r.ues.ues) == 1
    assert tarjeta(r, "ues").state is Estado.ok


# --- el WebSocket del gNB ---

def test_sin_mensajes_del_gnb_los_ues_salen_sin_datos():
    r = construir(fuentes(gnb=GnbFalso(edad_s=None)))
    assert r.ues.ues == []
    assert fila(r, "metricas_gnb").state is Estado.nodata
    assert fila(r, "metricas_gnb").detail == "El gNB no ha enviado métricas"
    t = tarjeta(r, "ues")
    assert t.state is Estado.nodata
    assert all(i.state is Estado.nodata for i in t.indicators)
    assert r.overview.global_status.state is Estado.nodata


def test_un_gnb_callado_deja_sus_datos_obsoletos_y_se_ven_como_sin_datos():
    r = construir(fuentes(gnb=GnbFalso(ues=[ue_con_trafico()], edad_s=30.0)))
    assert r.ues.ues == []  # no se enseñan UEs de hace 30 s como si fueran actuales
    assert fila(r, "metricas_gnb").state is Estado.nodata
    assert "30" in fila(r, "metricas_gnb").detail


def test_con_el_gnb_al_dia_la_fila_de_metricas_esta_correcta():
    assert fila(construir(), "metricas_gnb").state is Estado.ok


def test_la_frescura_se_configura():
    f = fuentes(gnb=GnbFalso(ues=[ue_con_trafico()], edad_s=8.0), frescura_gnb_s=10.0)
    assert fila(construir(f), "metricas_gnb").state is Estado.ok


# --- la tabla de UEs ---

def test_el_rnti_se_muestra_en_hexadecimal_y_el_imsi_queda_vacio():
    fila_ue = construir().ues.ues[0]
    assert fila_ue.rnti == "0x4601"
    assert fila_ue.ue_id == 1
    assert fila_ue.imsi is None


def test_un_ue_en_reposo_no_es_un_fallo_ni_inventa_un_snr():
    r = construir(fuentes(gnb=GnbFalso(ues=[ue()])))  # muestra real: SNR -99.9 y sin transmisiones
    fila_ue = r.ues.ues[0]
    assert fila_ue.snr_db is None  # -99.9 es «sin medida», no un SNR
    assert fila_ue.bler_pct is None
    assert fila_ue.state is Estado.ok
    assert fila_ue.reason == "Sin tráfico"
    assert r.overview.global_status.state is Estado.ok


def test_el_bler_medio_sin_trafico_es_no_aplica_y_no_cuenta():
    r = construir(fuentes(gnb=GnbFalso(ues=[ue()])))
    bler = indicador(tarjeta(r, "ues"), "bler_medio")
    assert bler.state is Estado.na and bler.value is None


def test_el_snr_sin_medida_nunca_se_convierte_en_un_valor():
    for centinela in (-99.9, -100.0, -95.0):
        r = construir(fuentes(gnb=GnbFalso(ues=[ue(pucch_snr_db=centinela)])))
        assert r.ues.ues[0].snr_db is None


@pytest.mark.parametrize(
    "snr, estado",
    [(26.4, Estado.ok), (16.0, Estado.ok), (15.0, Estado.warning), (9.0, Estado.warning), (8.0, Estado.critical)],
)
def test_el_snr_bajo_es_peor_cuanto_menor(snr, estado):
    # Lógica con los límites del diseño (radio real), independiente de la calibración del laboratorio
    r = construir(fuentes(gnb=GnbFalso(ues=[ue_con_trafico(snr=snr)]), umbrales=umbrales_diseno()))
    assert r.ues.ues[0].state is estado


def test_un_snr_bajo_pone_el_motivo_y_lo_lleva_al_titular_global():
    r = construir(fuentes(gnb=GnbFalso(ues=[ue_con_trafico(snr=12.0)]), umbrales=umbrales_diseno()))
    assert r.ues.ues[0].reason == "SNR bajo"
    assert r.overview.global_status.state is Estado.warning
    assert r.overview.global_status.headline == "UE 4601: SNR bajo"


def test_el_bler_se_calcula_con_los_bloques_erroneos_y_los_totales():
    r = construir(fuentes(gnb=GnbFalso(ues=[ue_con_trafico(ok=90, nok=10)])))
    fila_ue = r.ues.ues[0]
    assert fila_ue.bler_pct == 10.0
    assert fila_ue.state is Estado.critical  # 10 % alcanza el límite crítico
    assert fila_ue.reason == "BLER alto"


def test_un_ue_con_snr_y_bler_malos_dice_los_dos_motivos():
    r = construir(fuentes(gnb=GnbFalso(ues=[ue_con_trafico(snr=5.0, ok=90, nok=10)]), umbrales=umbrales_diseno()))
    assert r.ues.ues[0].reason == "SNR bajo, BLER alto"


def test_los_totales_de_trafico_suman_todos_los_ues():
    ues = [ue_con_trafico(rnti=17921, dl_mbps=28.9, ul_mbps=4.2, indice=0),
           ue_con_trafico(rnti=17922, dl_mbps=14.1, ul_mbps=2.1, indice=1)]
    r = construir(fuentes(gnb=GnbFalso(ues=ues)))
    assert r.ues.total_dl_mbps == 43.0
    assert r.ues.total_ul_mbps == 6.3
    assert [u.ue_id for u in r.ues.ues] == [1, 2]
    assert indicador(tarjeta(r, "ues"), "ues_en_celda").value == 2.0
    assert indicador(tarjeta(r, "ues"), "bitrate_bajada").value == 43.0


def test_el_bler_medio_de_la_tarjeta_pondera_por_bloques():
    ues = [ue_con_trafico(ok=90, nok=10, indice=0, rnti=1), ue_con_trafico(ok=300, nok=0, indice=1, rnti=2)]
    bler = indicador(tarjeta(construir(fuentes(gnb=GnbFalso(ues=ues))), "ues"), "bler_medio")
    assert bler.value == 2.5  # 10 erróneos de 400, no la media de 10 % y 0 %


def test_la_banda_sale_de_la_configuracion():
    assert construir(fuentes(band="n3")).ues.band == "n3"


# --- el core ---

def test_las_cifras_del_core_salen_del_smf():
    t = tarjeta(construir(), "core")
    assert indicador(t, "ues_registrados").value == 1.0
    assert indicador(t, "sesiones_pdu").value == 1.0
    assert indicador(t, "ues_registrados").source == "docker-exec"


def test_si_el_core_no_responde_sus_cifras_salen_sin_datos():
    r = construir(fuentes(core=CoreFalso(valor=None)))
    t = tarjeta(r, "core")
    assert indicador(t, "ues_registrados").state is Estado.nodata
    assert indicador(t, "ues_registrados").value is None
    assert fila(r, "metricas_core").state is Estado.nodata
    assert r.overview.global_status.state is Estado.nodata


def test_si_faltan_funciones_del_core_es_critico():
    r = construir(fuentes(prom=PrometheusFalso(Q_CORE_FUNCIONES=10.0)))
    assert fila(r, "funciones_core").value == "10/11"
    assert fila(r, "funciones_core").state is Estado.critical
    assert tarjeta(r, "core").state is Estado.critical


def test_con_todas_las_funciones_del_core_esta_correcto():
    assert fila(construir(), "funciones_core").value == "11/11"


# --- lo que no existe en este laboratorio ---

def test_las_sondas_inexistentes_salen_como_no_aplica_con_su_motivo():
    r = construir()
    for id_ in ("gps_1pps", "rru", "n3_upf"):
        assert fila(r, id_).state is Estado.na
        assert fila(r, id_).value == "No aplica"
        assert fila(r, id_).detail


def test_no_aplica_no_cuenta_ni_cambia_el_estado_global():
    r = construir()
    g = r.overview.global_status
    assert g.total - g.evaluated == 3  # solo las tres sondas
    assert Estado.na not in g.counts
    assert r.comprobaciones.probes == len(r.comprobaciones.rows) - 3


def test_sin_sensor_la_temperatura_y_el_enlace_son_no_aplica():
    t = tarjeta(construir(), "host")
    assert indicador(t, "temp_soc").state is Estado.na
    assert indicador(t, "enlace").state is Estado.na
    assert t.state is Estado.ok


def test_con_sensor_la_temperatura_se_evalua():
    t = tarjeta(construir(fuentes(prom=PrometheusFalso(Q_TEMP=80.0))), "host")
    assert indicador(t, "temp_soc").state is Estado.warning
    assert t.state is Estado.warning


def test_una_sonda_activada_en_el_fichero_sin_implementar_sale_sin_datos(tmp_path):
    ruta = tmp_path / "u.yaml"
    ruta.write_text("sondas:\n  gps_1pps: {aplica: true}\n", encoding="utf-8")
    r = construir(fuentes(umbrales=cargar_umbrales(ruta)))
    assert fila(r, "gps_1pps").state is Estado.nodata


# --- la inspección del proceso ---

def test_la_inspeccion_trae_pid_politica_y_uptime():
    p = construir().proceso
    assert (p.name, p.pid, p.threads) == ("gnb", 1849, 24)
    assert p.policy == "SCHED_FIFO (prioridad 98)"
    uptime = next(i for i in p.indicators if i.id == "uptime")
    assert uptime.value == "1 min 36 s"
    assert uptime.note == "0 reinicios en 24 h"


def test_sin_acceso_a_proc_los_hilos_salen_de_prometheus():
    p = construir(fuentes(proceso=None)).proceso
    assert p.pid is None and p.policy is None
    assert p.threads == 13


def test_lo_que_no_aplica_al_radio_virtual_se_marca_en_la_inspeccion():
    ids = {i.id: i for i in construir().proceso.indicators}
    assert ids["io_lectura"].state is Estado.na
    assert ids["io_escritura"].state is Estado.na


def test_la_memoria_del_proceso_hereda_el_estado_de_la_ram():
    p = construir(fuentes(prom=PrometheusFalso(Q_GNB_RAM_BYTES=0.85 * RAM_TOTAL))).proceso
    memoria = next(i for i in p.indicators if i.id == "mem_residente")
    assert memoria.state is Estado.warning
    assert memoria.note == "85,0 % de la RAM del equipo"


# --- tendencias y ventanas ---

def test_la_tendencia_de_ram_resume_la_variacion_en_puntos():
    t = tarjeta(construir(), "gnb")
    assert t.trend.title == "Tendencia RAM (15 min)"
    assert t.trend.summary == "+1,0 pp"
    assert len(t.trend.points) == 5


@pytest.mark.parametrize(
    "ventana, minutos, texto",
    [("live", 15, "15 min"), ("15m", 15, "15 min"), ("1h", 60, "1 h"), ("24h", 1440, "24 h")],
)
def test_la_ventana_cambia_las_tendencias(ventana, minutos, texto):
    prom = PrometheusFalso()
    r = construir(fuentes(prom=prom), ventana=ventana)
    assert set(prom.minutos_pedidos) == {minutos}
    assert tarjeta(r, "gnb").trend.title == f"Tendencia RAM ({texto})"


def test_sin_historia_no_se_inventa_una_tendencia():
    prom = PrometheusFalso()
    prom.series[real.S_GNB_RAM] = []
    assert tarjeta(construir(fuentes(prom=prom)), "gnb").trend is None


def test_la_tendencia_de_ues_sale_del_historial_del_gnb():
    base = 1_000_000.0
    historial = [(base + i, float(i)) for i in range(10)]
    t = tarjeta(construir(fuentes(gnb=GnbFalso(ues=[ue_con_trafico()], historial=historial))), "ues")
    assert t.trend is not None and len(t.trend.points) == 10
    assert t.trend.summary == "Pico 9,0 Mb/s"  # el pico de la ventana (valores de 0 a 9 Mb/s)
    assert t.trend.unit == "Mb/s"
    assert "desde el arranque" in t.trend.title


def test_un_historial_largo_se_reduce_a_unos_treinta_puntos():
    historial = [(1_000_000.0 + i, 1.0) for i in range(900)]
    t = tarjeta(construir(fuentes(gnb=GnbFalso(ues=[ue_con_trafico()], historial=historial))), "ues")
    assert len(t.trend.points) <= 32


# --- ayudas de formato ---

@pytest.mark.parametrize(
    "segundos, texto",
    [(5, "5 s"), (96, "1 min 36 s"), (3600, "1h 0m 0s"), (51738, "14h 22m 18s")],
)
def test_la_duracion_se_escribe_en_espanol(segundos, texto):
    assert real._duracion(segundos) == texto


def test_los_numeros_llevan_coma_decimal():
    assert real._es(87.0) == "87,0"
    assert real._es(1.234, 2) == "1,23"
    assert real._es(14.0, 1, signo=True) == "+14,0"
    assert real._es(-3.0, 1, signo=True) == "-3,0"


# --- la información viaja entera hasta los modelos ---

def test_el_resultado_es_serializable_a_json():
    r = construir()
    for modelo in (r.overview, r.ues, r.comprobaciones, r.proceso):
        assert modelo.model_dump(mode="json")


def test_todas_las_marcas_de_tiempo_son_la_misma_lectura():
    r = construir()
    marcas = {i.ts for t in r.overview.cards for i in t.indicators} | {f.ts for f in r.comprobaciones.rows}
    assert marcas == {AHORA}


# --- Prometheus sin muestras recientes (salto atrás del reloj) ---

def _sin_muestras_recientes():
    """Prometheus responde, pero no devuelve ninguna serie: está descartando las muestras nuevas."""
    prom = PrometheusFalso()
    prom.valores = {}
    prom.series = {}
    return prom


def test_con_prometheus_sano_su_fila_esta_en_orden():
    assert fila(construir(), "metricas_prometheus").state is Estado.ok


def test_si_prometheus_no_tiene_muestras_recientes_el_titular_lo_dice():
    r = construir(fuentes(prom=_sin_muestras_recientes()))
    f = fila(r, "metricas_prometheus")
    assert f.state is Estado.nodata and "reloj" in f.detail
    assert r.overview.global_status.headline == "Métricas del sistema (Prometheus): sin datos"


def test_sin_muestras_recientes_la_temperatura_no_se_da_por_inexistente():
    r = construir(fuentes(prom=_sin_muestras_recientes()))
    temp = next(i for i in tarjeta(r, "host").indicators if i.id == "temp_soc")
    assert temp.state is Estado.nodata  # no «No aplica: sin sensor»


def test_si_prometheus_no_responde_su_fila_lo_explica():
    f = fila(construir(fuentes(prom=PrometheusFalso(caido=True))), "metricas_prometheus")
    assert f.state is Estado.nodata and "no responde" in f.detail


def test_si_el_problema_esta_en_una_tarjeta_el_titular_nombra_el_indicador():
    r = construir(fuentes(prom=PrometheusFalso(Q_TEMP=94.9)))
    g = r.overview.global_status
    assert g.state is Estado.critical
    assert "Temp. SoC a 94,9 °C" in g.headline
    assert g.detail == "Umbral de crítico rebasado (aviso 75, crítico 85)"


# --- SNR: canal de datos (PUSCH) antes que el de control (PUCCH) ---
# Mensaje real con tráfico (ping, radio ZeroMQ, 2026-12-03): pucch_snr_db -99.9 y pusch_snr_db 2.81.

def test_con_trafico_el_snr_sale_del_canal_de_datos():
    r = construir(fuentes(gnb=GnbFalso(ues=[ue(pucch_snr_db=-99.9, pusch_snr_db=2.81)])))
    assert r.ues.ues[0].snr_db == 2.8


def test_si_falta_el_snr_del_canal_de_datos_se_usa_el_de_control():
    r = construir(fuentes(gnb=GnbFalso(ues=[ue(pucch_snr_db=21.0, pusch_snr_db=-99.9)])))
    assert r.ues.ues[0].snr_db == 21.0


def test_sin_ninguna_medida_de_snr_sigue_vacio():
    r = construir(fuentes(gnb=GnbFalso(ues=[ue(pucch_snr_db=-99.9, pusch_snr_db=-99.9)])))
    assert r.ues.ues[0].snr_db is None


# --- calibración del SNR para la radio ZeroMQ del laboratorio ---

@pytest.mark.parametrize(
    "snr, estado",
    [(3.0, Estado.ok), (2.9, Estado.ok), (1.5, Estado.ok), (1.0, Estado.warning), (-2.0, Estado.critical)],
)
def test_el_snr_habitual_del_laboratorio_es_correcto(snr, estado):
    # Medido el 2026-12-03 con tráfico: 2,9–3,4 dB y BLER 0 %. Ese valor no debe salir como problema.
    r = construir(fuentes(gnb=GnbFalso(ues=[ue_con_trafico(snr=snr)])))
    assert r.ues.ues[0].state is estado


def test_el_trafico_pequeno_no_se_redondea_a_cero():
    # Ping real (2026-12-03): dl_brate 2576 bit/s y ul_brate 5112 bit/s. Con 2 decimales en Mb/s salía 0.
    u = ue(dl_brate=2576.0, ul_brate=5112.0, dl_nof_ok=2, ul_nof_ok=2, pusch_snr_db=2.8)
    r = construir(fuentes(gnb=GnbFalso(ues=[u])))
    assert r.ues.ues[0].dl_mbps == 0.0026 and r.ues.ues[0].ul_mbps == 0.0051
    assert r.ues.total_dl_mbps > 0


# --- gráfica de bajada total de la tarjeta UEs ---

def test_una_rafaga_corta_no_desaparece_al_reducir_los_puntos():
    # 15 min a 1 muestra/s sin tráfico, salvo un ping de 5 s (14 kb/s) a mitad de la ventana
    base = 1_000_000.0
    historial = [(base + i, 0.014 if 450 <= i < 455 else 0.0) for i in range(900)]
    t = tarjeta(construir(fuentes(gnb=GnbFalso(ues=[ue_con_trafico()], historial=historial))), "ues")
    valores = [p.value for p in t.trend.points]
    assert len(valores) <= 30
    assert max(valores) == 0.014  # la ráfaga se ve como pico, con precisión de kb/s
    assert t.trend.summary == "Pico 14 kb/s"


def test_sin_trafico_en_la_ventana_el_resumen_lo_dice():
    historial = [(1_000_000.0 + i, 0.0) for i in range(60)]
    t = tarjeta(construir(fuentes(gnb=GnbFalso(ues=[ue_con_trafico()], historial=historial))), "ues")
    assert t.trend.summary == "Sin tráfico"


@pytest.mark.parametrize("mbps, texto", [(28.9, "28,9 Mb/s"), (1.0, "1,0 Mb/s"), (0.0137, "14 kb/s"),
                                         (0.0004, "<1 kb/s"), (0.0, "0 kb/s")])
def test_las_tasas_se_escriben_en_kbps_o_mbps(mbps, texto):
    assert real._tasa(mbps) == texto


# --- proceso del gNB: uptime, reinicios y disco ---

def test_un_gnb_detenido_no_tiene_uptime():
    # Con el grupo vacío, process-exporter da la hora de arranque del año 1: no debe salir un uptime absurdo
    r = construir(fuentes(prom=PrometheusFalso(Q_GNB_PROCS=0.0, Q_GNB_UPTIME=63_000_000_000.0)))
    uptime = next(i for i in r.proceso.indicators if i.id == "uptime")
    assert uptime.value is None and uptime.state is Estado.nodata


def test_un_reinicio_se_escribe_en_singular_y_se_aclara_que_incluye_paradas_manuales():
    r = construir(fuentes(prom=PrometheusFalso(Q_GNB_REINICIOS=1.0)))
    ind = {i.id: i for i in r.proceso.indicators}
    assert ind["uptime"].note == "1 reinicio en 24 h"
    assert ind["reinicios"].label == "Reinicios (24 h)" and ind["reinicios"].note == "Incluye paradas manuales"


def test_las_consultas_ignoran_la_hora_de_arranque_vacia_y_el_disco_se_calcula_como_df():
    assert "> 0" in real.Q_GNB_UPTIME and "> 0)[24h:" in real.Q_GNB_REINICIOS
    assert "node_filesystem_free_bytes" in real.Q_DISCO  # usado / (usado + disponible), como df


# --- uptime del gNB tras un salto del reloj ---

def test_un_uptime_negativo_de_prometheus_no_se_muestra():
    # El equipo arrancó con el reloj adelantado y NTP lo corrigió: «ahora − arranque» sale negativo
    r = construir(fuentes(prom=PrometheusFalso(Q_GNB_UPTIME=-3747.0)))
    uptime = next(i for i in r.proceso.indicators if i.id == "uptime")
    assert uptime.value is None and uptime.state is Estado.nodata
    assert fila(r, "proceso_gnb").value == "Activo"  # sin cifra, pero sin inventar un tiempo negativo


def test_si_se_puede_leer_de_proc_se_usa_el_uptime_que_no_depende_del_reloj():
    proceso = {"pid": 1849, "threads": 24, "policy": "SCHED_OTHER", "uptime_s": 125.0}
    r = construir(fuentes(prom=PrometheusFalso(Q_GNB_UPTIME=-3747.0), proceso=proceso))
    uptime = next(i for i in r.proceso.indicators if i.id == "uptime")
    assert uptime.value == "2 min 5 s"
    assert fila(r, "proceso_gnb").value == "Activo (2 min 5 s)"
