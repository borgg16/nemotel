"""Pruebas del módulo Seguridad UE: reglas de detección, datos de ejemplo, recuento de
registros, contrato, rutas de la API y comprobaciones estáticas de su pantalla.

La fuente real, el historial y el control del laboratorio están en test_seguridad_ue_real.py."""

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.core.estado import Estado
from app.modules.seguridad_ue import reglas
from app.modules.seguridad_ue.collectors import mock
from app.modules.seguridad_ue.collectors.registros_ue import contar
from app.modules.seguridad_ue.schemas import (
    Accion,
    EstadoSeguridad,
    Modo,
    Observacion,
    Panorama,
    Punto,
    Tramite,
)

from tests.conftest import PANTALLA

AHORA = datetime(2026, 12, 2, 10, 0, 0, tzinfo=timezone.utc)
RAIZ = Path(__file__).resolve().parents[2]


def serie(valores: list[float]) -> list[Punto]:
    return [Punto(ts=AHORA - timedelta(seconds=30 * (len(valores) - 1 - i)), value=v) for i, v in enumerate(valores)]


def obs(**campos) -> Observacion:
    return Observacion(id=campos.pop("id", "ue-prueba"), **campos)


def evaluar(o: Observacion, modo: Modo = Modo.semiautomatico):
    return reglas.evaluar(o, modo, "mock")


# --- Línea base y percentil ----------------------------------------------------------------

def test_el_percentil_95_usa_el_rango_mas_cercano():
    assert reglas.percentil(list(range(1, 21)), 95) == 19
    assert reglas.percentil([5.0], 95) == 5.0


def test_la_linea_base_excluye_los_puntos_recientes():
    # 12 puntos de historial a 1 Mb/s y 3 recientes a 30: la base sigue siendo 1
    assert reglas.linea_base_ul(serie([1.0] * 12 + [30.0] * 3)) == 1.0


def test_sin_historial_suficiente_no_hay_linea_base():
    assert reglas.linea_base_ul(serie([1.0] * (reglas.MIN_HISTORIAL + reglas.VENTANA_RECIENTE - 1))) is None
    assert reglas.linea_base_ul([]) is None


# --- Regla: exceso de subida ---------------------------------------------------------------

def test_una_subida_muy_por_encima_de_lo_habitual_es_grave():
    ue = evaluar(obs(ul_mbps=12.0, serie_ul=serie([1.0] * 20 + [12.0] * 3)))
    factor = next(f for f in ue.factores if f.id == "exceso_ul")
    assert factor.estado is Estado.serious
    assert factor.puntos == reglas.PUNTOS_UL_ALTO
    assert ue.ratio_ul == 12.0
    assert "12,0 Mb/s" in factor.detalle and "12,0 veces" in factor.detalle


def test_una_subida_moderadamente_alta_es_aviso():
    ue = evaluar(obs(ul_mbps=4.0, serie_ul=serie([1.0] * 20 + [4.0] * 3)))
    factor = next(f for f in ue.factores if f.id == "exceso_ul")
    assert factor.estado is Estado.warning
    assert factor.puntos == reglas.PUNTOS_UL_AVISO


def test_poco_trafico_no_dispara_aunque_la_proporcion_sea_alta():
    # 1,5 Mb/s es 15 veces 0,1, pero está por debajo del mínimo absoluto
    ue = evaluar(obs(ul_mbps=1.5, serie_ul=serie([0.1] * 20 + [1.5] * 3)))
    assert ue.factores == []
    assert ue.seguridad is EstadoSeguridad.normal


def test_la_linea_base_tiene_un_piso_para_ues_casi_inactivos():
    # Base real 0,01 → se usa el piso de 0,5: 2,5 / 0,5 = 5 (aviso), no 250
    ue = evaluar(obs(ul_mbps=2.5, serie_ul=serie([0.01] * 20 + [2.5] * 3)))
    assert ue.ratio_ul == 5.0
    assert ue.factores[0].estado is Estado.warning


def test_sin_linea_base_no_se_evalua_el_exceso():
    ue = evaluar(obs(ul_mbps=50.0, serie_ul=serie([1.0] * 5)))
    assert ue.linea_base_ul_mbps is None and ue.ratio_ul is None
    assert all(f.id != "exceso_ul" for f in ue.factores)


# --- Reglas: registros -----------------------------------------------------------------------

@pytest.mark.parametrize(
    ("registros", "puntos", "estado"),
    [(4, None, None), (5, 25, Estado.warning), (9, 25, Estado.warning), (10, 40, Estado.warning)],
)
def test_tormenta_de_registros_por_umbrales(registros, puntos, estado):
    ue = evaluar(obs(registros_ultimo_min=registros))
    factor = next((f for f in ue.factores if f.id == "tormenta_registros"), None)
    if puntos is None:
        assert factor is None
    else:
        assert (factor.puntos, factor.estado) == (puntos, estado)


@pytest.mark.parametrize(
    ("fallos", "puntos", "estado"),
    [(2, None, None), (3, 30, Estado.warning), (6, 50, Estado.serious)],
)
def test_fallos_de_registro_por_umbrales(fallos, puntos, estado):
    ue = evaluar(obs(fallos_registro_ultimo_min=fallos))
    factor = next((f for f in ue.factores if f.id == "fallos_registro"), None)
    if puntos is None:
        assert factor is None
    else:
        assert (factor.puntos, factor.estado) == (puntos, estado)


# --- Del riesgo al estado, la clasificación y la recomendación -----------------------------

def test_el_riesgo_suma_los_factores_y_no_pasa_de_100():
    ue = evaluar(
        obs(
            ul_mbps=30.0,
            serie_ul=serie([1.0] * 20 + [30.0] * 3),
            registros_ultimo_min=20,
            fallos_registro_ultimo_min=10,
        )
    )
    assert sum(f.puntos for f in ue.factores) == 150
    assert ue.riesgo == 100
    assert ue.estado is Estado.critical
    assert [f.puntos for f in ue.factores] == sorted((f.puntos for f in ue.factores), reverse=True)


@pytest.mark.parametrize(
    ("registros", "fallos", "riesgo", "estado", "seguridad", "accion"),
    [
        (0, 0, 0, Estado.ok, EstadoSeguridad.normal, None),
        (5, 0, 25, Estado.warning, EstadoSeguridad.observacion, Accion.vigilar),
        (10, 3, 70, Estado.serious, EstadoSeguridad.sospechoso, Accion.limitar),
        (10, 6, 90, Estado.critical, EstadoSeguridad.sospechoso, Accion.bloquear),
    ],
)
def test_clasificacion_y_recomendacion_segun_el_riesgo(registros, fallos, riesgo, estado, seguridad, accion):
    ue = evaluar(obs(registros_ultimo_min=registros, fallos_registro_ultimo_min=fallos))
    assert (ue.riesgo, ue.estado, ue.seguridad) == (riesgo, estado, seguridad)
    assert (ue.recomendacion.accion if ue.recomendacion else None) == accion


def test_un_ue_sin_ninguna_medida_es_sin_datos_nunca_correcto():
    ue = evaluar(obs(rnti="0x4606"))
    assert ue.riesgo is None
    assert ue.estado is Estado.nodata
    assert ue.seguridad is EstadoSeguridad.sin_datos
    assert ue.recomendacion is None


def test_un_ue_bloqueado_se_pinta_grave_y_se_recomienda_liberar():
    ue = evaluar(obs(ul_mbps=0.0, registros_ultimo_min=0, bloqueado=True))
    assert ue.riesgo == 0
    assert ue.seguridad is EstadoSeguridad.bloqueado
    assert ue.estado is Estado.serious
    assert ue.recomendacion.accion is Accion.liberar


def test_un_ue_bloqueado_con_riesgo_critico_sigue_critico():
    ue = evaluar(obs(registros_ultimo_min=10, fallos_registro_ultimo_min=6, bloqueado=True))
    assert ue.estado is Estado.critical
    assert ue.seguridad is EstadoSeguridad.bloqueado


@pytest.mark.parametrize(
    ("modo", "tramite"),
    [
        (Modo.avisar, Tramite.solo_aviso),
        (Modo.semiautomatico, Tramite.requiere_aprobacion),
        (Modo.automatico, Tramite.automatica),
    ],
)
def test_el_tramite_depende_del_modo(modo, tramite):
    ue = evaluar(obs(registros_ultimo_min=10, fallos_registro_ultimo_min=6), modo)
    assert ue.recomendacion.tramite is tramite


def test_vigilar_es_solo_un_aviso_en_cualquier_modo():
    ue = evaluar(obs(registros_ultimo_min=5), Modo.automatico)
    assert ue.recomendacion.accion is Accion.vigilar
    assert ue.recomendacion.tramite is Tramite.solo_aviso
    assert ue.recomendacion.nota is None


def test_la_gravedad_de_un_factor_usa_la_misma_escala_que_el_riesgo():
    # Un factor nunca se pinta más grave que el UE que solo tiene ese factor
    for o in mock.observaciones(AHORA):
        ue = evaluar(o)
        if len(ue.factores) == 1 and not o.bloqueado:
            assert ue.factores[0].estado is ue.estado


def test_sin_control_del_laboratorio_ninguna_accion_es_ejecutable():
    for o in mock.observaciones(AHORA):
        ue = evaluar(o, Modo.automatico)
        if ue.recomendacion:
            assert ue.recomendacion.ejecutable is False
            if ue.recomendacion.accion is not Accion.vigilar:
                assert ue.recomendacion.nota == reglas.NOTA_ACCIONES


TODAS = frozenset({Accion.limitar, Accion.bloquear, Accion.liberar})
INUNDACION = dict(ul_mbps=12.0, serie_ul=serie([1.0] * 10 + [12.0] * 3), controlable=True)


@pytest.mark.parametrize(
    "modo, nota",
    [(Modo.semiautomatico, reglas.NOTA_APROBACION), (Modo.automatico, reglas.NOTA_AUTOMATICO)],
)
def test_con_el_control_activado_la_recomendacion_se_puede_ejecutar(modo, nota):
    rec = reglas.evaluar(obs(**INUNDACION), modo, "real", TODAS).recomendacion
    assert (rec.accion, rec.ejecutable, rec.nota) == (Accion.limitar, True, nota)


def test_en_modo_solo_avisar_nada_es_ejecutable_ni_esta_disponible():
    rec = reglas.evaluar(obs(**INUNDACION), Modo.avisar, "real", TODAS).recomendacion
    assert (rec.ejecutable, rec.nota) == (False, reglas.NOTA_MODO_AVISAR)
    p = reglas.panorama([obs(**INUNDACION)], Modo.avisar, "real", AHORA, TODAS)
    assert p.acciones_disponibles == []


def test_solo_se_actua_sobre_el_ue_del_laboratorio():
    rec = reglas.evaluar(obs(**{**INUNDACION, "controlable": False}), Modo.semiautomatico, "real", TODAS).recomendacion
    assert (rec.ejecutable, rec.nota) == (False, reglas.NOTA_NO_CONTROLABLE)


def test_una_accion_que_el_laboratorio_no_ofrece_no_es_ejecutable():
    rec = reglas.evaluar(obs(**INUNDACION), Modo.semiautomatico, "real", frozenset({Accion.bloquear})).recomendacion
    assert (rec.ejecutable, rec.nota) == (False, reglas.NOTA_NO_DISPONIBLE)


def test_el_motivo_de_que_no_haya_acciones_llega_a_la_nota():
    rec = reglas.evaluar(obs(**INUNDACION), Modo.semiautomatico, "real", frozenset(), "Falta sudo").recomendacion
    assert (rec.ejecutable, rec.nota) == (False, "Falta sudo")


def test_un_ue_limitado_recomienda_quitar_el_limite_salvo_si_sigue_siendo_sospechoso():
    limitado = reglas.evaluar(obs(ul_mbps=0.9, serie_ul=serie([0.9] * 13), limitado=True), Modo.semiautomatico, "real")
    assert limitado.limitado is True and limitado.seguridad is EstadoSeguridad.normal
    assert limitado.recomendacion.accion is Accion.liberar
    critico = reglas.evaluar(obs(registros_ultimo_min=12, fallos_registro_ultimo_min=8, limitado=True), Modo.semiautomatico, "real")
    assert critico.recomendacion.accion is Accion.bloquear
    # Limitado y aún sospechoso (aquí por fallos de registro, riesgo 50): limitar ya no basta
    sigue = reglas.evaluar(obs(registros_ultimo_min=1, fallos_registro_ultimo_min=8, limitado=True), Modo.semiautomatico, "real")
    assert (sigue.seguridad, sigue.riesgo, sigue.recomendacion.accion) == (EstadoSeguridad.sospechoso, 50, Accion.bloquear)


# --- Panorama y datos de ejemplo ------------------------------------------------------------

def test_los_datos_de_ejemplo_cubren_todos_los_casos():
    p = reglas.panorama(mock.observaciones(AHORA), Modo.semiautomatico, mock.SOURCE, AHORA)
    por_id = {u.id: u for u in p.ues}
    assert por_id["ue-4601"].seguridad is EstadoSeguridad.sospechoso
    assert por_id["ue-4601"].recomendacion.accion is Accion.limitar
    assert por_id["ue-4603"].seguridad is EstadoSeguridad.sospechoso
    assert por_id["ue-4603"].recomendacion.accion is Accion.bloquear
    assert por_id["ue-4604"].seguridad is EstadoSeguridad.observacion
    assert por_id["ue-4602"].seguridad is EstadoSeguridad.normal
    assert por_id["ue-4599"].seguridad is EstadoSeguridad.bloqueado
    assert por_id["ue-4606"].seguridad is EstadoSeguridad.sin_datos
    r = p.resumen
    assert (r.total, r.sospechosos, r.observacion, r.normales, r.bloqueados, r.sin_datos) == (6, 2, 1, 1, 1, 1)


def test_el_panorama_ordena_por_riesgo_y_deja_los_sin_datos_al_final():
    p = reglas.panorama(mock.observaciones(AHORA), Modo.semiautomatico, mock.SOURCE, AHORA)
    riesgos = [u.riesgo for u in p.ues]
    assert riesgos[-1] is None
    conocidos = [r for r in riesgos if r is not None]
    assert conocidos == sorted(conocidos, reverse=True)
    assert p.ues[0].id == "ue-4603"


def test_los_datos_de_ejemplo_son_coherentes():
    for o in mock.observaciones(AHORA):
        if o.serie_ul:
            assert len(o.serie_ul) == mock.PUNTOS
            assert o.serie_ul[-1].ts == AHORA
            assert [p.ts for p in o.serie_ul] == sorted(p.ts for p in o.serie_ul)
            assert o.ul_mbps == o.serie_ul[-1].value  # la subida actual es el último punto
        if o.ip:
            assert o.ip.startswith("10.45.")  # rango de UEs del laboratorio
        if o.imsi:
            assert o.imsi.startswith("00101")  # PLMN del laboratorio


def test_el_mock_acepta_una_fecha_fija_y_marca_la_fuente():
    p = reglas.panorama(mock.observaciones(AHORA), Modo.avisar, mock.SOURCE, AHORA)
    assert p.ts == AHORA and p.source == "mock" and p.metodo == "reglas"
    assert all(u.source == "mock" for u in p.ues)


def test_el_panorama_se_serializa_con_el_contrato():
    p = reglas.panorama(mock.observaciones(AHORA), Modo.semiautomatico, mock.SOURCE, AHORA)
    copia = Panorama.model_validate_json(p.model_dump_json())
    assert copia == p


def test_las_reglas_publicadas_coinciden_con_las_que_se_aplican():
    ids = {r.id for r in reglas.REGLAS}
    assert ids == {"exceso_ul", "tormenta_registros", "fallos_registro"}
    p = reglas.panorama(mock.observaciones(AHORA), Modo.semiautomatico, mock.SOURCE, AHORA)
    assert {f.id for u in p.ues for f in u.factores} <= ids


# --- Recuento de registros desde ue.log --------------------------------------------------

LOG = [
    "2026-12-02T09:58:30.000000 [NAS5G  ] [I] Sending Registration Request",       # fuera de la ventana
    "2026-12-02T09:59:10.100000 [NAS5G  ] [I] Sending Registration Request",
    "2026-12-02T09:59:11.200000 [RRC-NR ] [I] RRC Connected",
    "2026-12-02T09:59:12.300000 [NAS5G  ] [I] PDU Session Establishment successful. IP: 10.45.1.2",
    "2026-12-02T09:59:40.000000 [NAS5G  ] [I] Sending Registration Request",
    "2026-12-02T09:59:45.000000 [RRC-NR ] [E] Could not finish setup request",
    "2026-12-02T09:59:50.000000 [NAS5G  ] [I] Sending Registration Request",
    "2026-12-02T09:59:55.000000 [PHY-NR ] [I] Cell Selection - Completed with failure",
    "línea sin marca de tiempo",
    "2026-12-02T10:00:05.000000 [NAS5G  ] [I] Sending Registration Request",       # posterior a `ahora`
]


def test_el_recuento_de_registros_usa_la_ventana_del_ultimo_minuto():
    r = contar(LOG, AHORA)
    assert (r.intentos, r.exitos, r.fallos) == (3, 1, 2)


def test_el_recuento_admite_otra_ventana_y_fechas_sin_zona():
    r = contar(LOG, AHORA.replace(tzinfo=None), ventana=timedelta(minutes=2))
    assert r.intentos == 4


def test_el_recuento_de_un_log_vacio_es_cero():
    r = contar([], AHORA)
    assert (r.intentos, r.exitos, r.fallos) == (0, 0, 0)


# --- Rutas de la API -------------------------------------------------------------------------
# Necesitan FastAPI (está en requirements.txt y en las pruebas de GitHub). En un entorno sin
# FastAPI estas pruebas se saltan en lugar de romper las anteriores.

@pytest.fixture()
def client():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from app.main import app

    cliente = TestClient(app)
    yield cliente
    _pantalla(cliente).post("/api/seguridad_ue/modo?modo=semiautomatico")  # deja el modo como estaba


def test_el_panorama_responde_con_el_contrato(client):
    r = client.get("/api/seguridad_ue/panorama")
    assert r.status_code == 200
    p = Panorama.model_validate(r.json())
    assert p.source == "mock" and p.resumen.total == 6


def test_un_ue_existente_y_uno_que_no_existe(client):
    assert client.get("/api/seguridad_ue/ues/ue-4601").json()["seguridad"] == "sospechoso"
    r = client.get("/api/seguridad_ue/ues/zzz")
    assert r.status_code == 404
    assert r.json() == {"detail": "UE 'zzz' no encontrado"}


def _pantalla(cliente):
    """El mismo backend, llamado como la pantalla: desde 127.0.0.1, con X-Nemotel y el token."""
    from fastapi.testclient import TestClient

    return TestClient(cliente.app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000), headers=PANTALLA)


def test_la_ruta_de_reglas_publica_los_umbrales(client):
    r = client.get("/api/seguridad_ue/reglas")
    assert r.status_code == 200
    assert {x["id"] for x in r.json()} == {"exceso_ul", "tormenta_registros", "fallos_registro"}


def test_el_modo_se_puede_consultar_y_cambiar(client):
    assert client.get("/api/seguridad_ue/modo").json()["modo"] == "semiautomatico"
    assert client.post("/api/seguridad_ue/modo?modo=avisar").status_code == 403  # sin cabecera ni token
    r = _pantalla(client).post("/api/seguridad_ue/modo?modo=avisar")
    assert r.status_code == 200 and r.json()["modo"] == "avisar"
    tramites = {u["recomendacion"]["tramite"] for u in client.get("/api/seguridad_ue/panorama").json()["ues"] if u["recomendacion"]}
    assert tramites == {"solo_aviso"}


def test_un_modo_desconocido_se_rechaza(client):
    assert _pantalla(client).post("/api/seguridad_ue/modo?modo=destruir").status_code == 422
    assert client.get("/api/seguridad_ue/modo").json()["modo"] == "semiautomatico"


def test_el_modulo_se_monta_con_el_nombre_de_la_carpeta(client):
    rutas = client.get("/openapi.json").json()["paths"]
    assert "/api/seguridad_ue/panorama" in rutas
    assert not any(r.startswith("/api/seguridad-ue") for r in rutas)


def test_el_panorama_publica_acciones_y_avisos(client):
    p = client.get("/api/seguridad_ue/panorama").json()
    assert p["acciones_disponibles"] == [] and p["avisos"] == []


def test_con_datos_de_ejemplo_el_control_esta_desactivado_y_no_consulta_el_equipo(client):
    r = client.get("/api/seguridad_ue/control")
    assert r.status_code == 200
    estado = r.json()
    assert estado["habilitado"] is False and "scripts/arrancar.sh (sin --mock)" in estado["motivo"]
    assert estado["core"] is None and estado["gnb"] is None and estado["ue"] is None


def test_el_historial_de_ejemplo_tiene_registros_y_eventos(client):
    client.get("/api/seguridad_ue/panorama")
    h = client.get("/api/seguridad_ue/historial").json()
    assert h["disponible"] is True
    assert len(h["registros"]) == 11 and sum(not r["ok"] for r in h["registros"]) == 9
    assert any(e["tipo"] == "estado" and e["ue"] == "ue-4603" for e in h["eventos"])


@pytest.fixture()
def local():
    """Cliente que llama como lo hace la pantalla: desde este equipo y con la cabecera X-Nemotel."""
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from app.main import app

    try:
        return TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000), headers=PANTALLA)
    except TypeError:  # Starlette antiguo: su TestClient no deja elegir la IP del cliente
        pytest.skip("este Starlette no permite fijar la IP del cliente de pruebas")


@pytest.mark.parametrize(
    "ruta",
    [
        "/api/seguridad_ue/simulador?mbps=20&segundos=60",
        "/api/seguridad_ue/simulador/parar",
        "/api/seguridad_ue/acciones/bloquear?ue=ue-4603",
    ],
)
def test_las_rutas_con_efecto_exigen_este_equipo_y_la_cabecera(client, local, ruta):
    assert client.post(ruta).status_code == 403  # Host «testserver» y sin cabecera
    sin_cabecera = local.post(ruta, headers={"X-Nemotel": ""})
    assert sin_cabecera.status_code == 403 and "X-Nemotel" in sin_cabecera.json()["detail"]
    # Desde este equipo y con la cabecera, con datos de ejemplo responden 403 con el motivo
    r = local.post(ruta)
    assert r.status_code == 403 and "scripts/arrancar.sh (sin --mock)" in r.json()["detail"]


def test_arrancar_y_parar_el_laboratorio_ya_no_es_de_este_modulo(local):
    # Es del módulo Laboratorio (/api/laboratorio/acciones/...): aquí solo queda leer el estado
    assert local.post("/api/seguridad_ue/control/iniciar_ue").status_code in (404, 405)
    assert local.get("/api/seguridad_ue/sesiones").status_code == 404  # las sesiones guardadas, en Logs


def test_cada_factor_lleva_sus_evidencias(client):
    p = client.get("/api/seguridad_ue/panorama").json()
    por_id = {u["id"]: u for u in p["ues"]}
    exceso = next(f for f in por_id["ue-4601"]["factores"] if f["id"] == "exceso_ul")
    [muestra] = exceso["evidencias"]
    assert muestra["tipo"] == "metrica" and '"ul_brate"' in muestra["texto"] and muestra["ts"]
    fallos = next(f for f in por_id["ue-4603"]["factores"] if f["id"] == "fallos_registro")
    assert len(fallos["evidencias"]) == 9
    assert all(e["tipo"] == "log" and e["linea"] and e["ruta"].endswith("ue.log") for e in fallos["evidencias"])
    assert all("Registration Reject" in e["texto"] for e in fallos["evidencias"])


def test_el_historial_guarda_las_evidencias_de_los_registros_y_de_los_cambios(client):
    client.get("/api/seguridad_ue/panorama")  # anota los cambios de clasificación
    h = client.get("/api/seguridad_ue/historial").json()
    assert all(r["evidencias"] and r["evidencias"][0]["tipo"] == "log" for r in h["registros"])
    cambio = next(e for e in h["eventos"] if e["tipo"] == "estado" and e["ue"] == "ue-4603")
    assert any(ev["tipo"] == "log" and "Registration" in ev["texto"] for ev in cambio["evidencias"])


def test_la_configuracion_dice_que_falta_y_que_variable_fijar(client, monkeypatch, tmp_path):
    monkeypatch.setenv("NEMOTEL_GNB_CONFIG", str(tmp_path / "no-existe.yaml"))
    monkeypatch.setenv("NEMOTEL_ENV_FILE", "/opt/lab/nemotel.env")
    r = client.get("/api/seguridad_ue/configuracion")
    assert r.status_code == 200
    datos = r.json()
    assert datos["fichero_env"] == "/opt/lab/nemotel.env"
    gnb = next(a for a in datos["ajustes"] if a["clave"] == "gnb_config")
    assert gnb["estado"] == "critical" and gnb["origen"] == "nemotel.env o variable"
    assert "NEMOTEL_GNB_CONFIG" in gnb["mensaje"] and "no-existe.yaml" in gnb["mensaje"]
    assert datos["faltan"] == sum(1 for a in datos["ajustes"] if a["estado"] == "critical") >= 1


def test_el_host_se_compara_sin_puerto():
    pytest.importorskip("fastapi")
    from app.modules.seguridad_ue.router import _nombre_host

    assert _nombre_host("127.0.0.1:8000") == "127.0.0.1"
    assert _nombre_host("[::1]:8000") == "::1"
    assert _nombre_host("LocalHost") == "localhost"
    assert _nombre_host("127.0.0.1.evil.com") == "127.0.0.1.evil.com"


# --- Pantalla (comprobaciones estáticas, sin navegador) --------------------------------------

JS = RAIZ / "frontend" / "js" / "modules" / "seguridad-ue"


def test_la_pantalla_pide_la_api_con_guion_bajo():
    # La carpeta del backend no puede llevar guion: la API es /api/seguridad_ue/...
    codigo = "\n".join(f.read_text(encoding="utf-8") for f in JS.glob("*.js"))
    assert "/api/seguridad_ue/" in codigo
    assert "/api/seguridad-ue" not in codigo


def test_la_pantalla_declara_su_hoja_de_estilos():
    index = (JS / "index.js").read_text(encoding="utf-8")
    assert re.search(r'styles:\s*\["css/seguridad-ue\.css"\]', index)
    assert (RAIZ / "frontend" / "css" / "seguridad-ue.css").is_file()
    assert "pendiente" not in index  # ya no es la vista «en desarrollo»


# --- Acciones forzadas (las pide el Asistente con la confirmación del operador) ------------------


class LabFalso:
    """Laboratorio con el control activado que solo apunta lo que se le pide."""

    def __init__(self):
        self.hechas = []

    def motivo_desactivado(self):
        return None

    def limitar(self, ue, imsi, motivos=None):
        self.hechas.append(("limitar", ue))
        return f"{ue} limitado"

    def bloquear(self, ue, imsi, rnti, motivo, motivos=None):
        self.hechas.append(("bloquear", ue, motivo))
        self.motivos = motivos
        return f"{ue} bloqueado"

    def liberar(self, ue, imsi, motivos=None):
        self.hechas.append(("liberar", ue))
        return f"{ue} liberado"


@pytest.fixture()
def control(monkeypatch):
    """Contexto «real» con el control activado sobre los UEs de ejemplo; todos controlables salvo ue-4602."""
    from app.modules.seguridad_ue import router as modulo
    from app.modules.seguridad_ue.historial import Historial

    class Contexto:
        source = "real"
        lab = LabFalso()
        historial = Historial(None)

        def observaciones(self, ahora):
            return [o.model_copy(update={"controlable": o.id != "ue-4602"}) for o in mock.observaciones(ahora)], []

        def disponibles(self):
            return modulo.ACCIONES_LAB, ""

    ctx = Contexto()
    monkeypatch.setattr(modulo, "contexto", lambda: ctx)
    monkeypatch.setattr(modulo, "modo_actual", lambda: Modo.semiautomatico)
    return ctx


def _recomendada(ue_id):
    ahora = datetime.now(timezone.utc)
    obs = next(o for o in mock.observaciones(ahora) if o.id == ue_id)
    rec = reglas.evaluar(obs.model_copy(update={"controlable": True}), Modo.semiautomatico, "real").recomendacion
    return rec.accion.value if rec else None


def test_la_accion_recomendada_se_ejecuta_sin_forzar(local, control):
    assert _recomendada("ue-4603") == "bloquear"
    r = local.post("/api/seguridad_ue/acciones/bloquear?ue=ue-4603")
    assert r.status_code == 200 and r.json()["ok"] is True
    assert control.lab.hechas[0][:2] == ("bloquear", "ue-4603")
    assert "forzado" not in control.lab.hechas[0][2]
    # lo que motivó la acción viaja con ella como evidencia: las líneas de ue.log de los fallos
    assert control.lab.motivos and all(e.tipo == "log" for e in control.lab.motivos)


def test_una_accion_no_recomendada_se_rechaza_sin_forzar_y_se_ejecuta_forzandola(local, control):
    assert _recomendada("ue-4601") != "bloquear"
    r = local.post("/api/seguridad_ue/acciones/bloquear?ue=ue-4601")
    assert r.status_code == 409 and "no se recomienda" in r.json()["detail"]
    assert control.lab.hechas == []

    r = local.post("/api/seguridad_ue/acciones/bloquear?ue=ue-4601&forzar=true")
    assert r.status_code == 200
    accion, ue, motivo = control.lab.hechas[0]
    assert (accion, ue) == ("bloquear", "ue-4601") and motivo.startswith("forzado por el operador")
    eventos = control.historial.eventos()
    assert any("forzado por el operador" in e["detalle"] and e["ue"] == "ue-4601" for e in eventos)


def test_forzar_no_salta_las_demas_condiciones(local, control, monkeypatch):
    from app.modules.seguridad_ue import router as modulo

    # UE que no es el del laboratorio
    r = local.post("/api/seguridad_ue/acciones/bloquear?ue=ue-4602&forzar=true")
    assert r.status_code == 409 and "ue_zmq.conf" in r.json()["detail"]
    # «vigilar» no se ejecuta nunca
    assert local.post("/api/seguridad_ue/acciones/vigilar?ue=ue-4601&forzar=true").status_code == 409
    # UE inexistente
    assert local.post("/api/seguridad_ue/acciones/bloquear?ue=ue-0000&forzar=true").status_code == 404
    # Política «solo avisar»
    monkeypatch.setattr(modulo, "modo_actual", lambda: Modo.avisar)
    assert local.post("/api/seguridad_ue/acciones/bloquear?ue=ue-4601&forzar=true").status_code == 409
    # Control desactivado
    monkeypatch.setattr(modulo, "modo_actual", lambda: Modo.semiautomatico)
    monkeypatch.setattr(control.lab, "motivo_desactivado", lambda: "sin sudo")
    r = local.post("/api/seguridad_ue/acciones/bloquear?ue=ue-4601&forzar=true")
    assert r.status_code == 403 and r.json()["detail"] == "sin sudo"
    assert control.lab.hechas == []
