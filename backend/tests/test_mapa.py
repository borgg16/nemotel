"""Pruebas de la pestaña Mapa (T23, T35): escenario, posición simulada del UE y rutas de la API."""

import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.modules.mapa import escenario as esc
from app.modules.mapa.schemas import Escenario

RAIZ = Path(__file__).resolve().parents[2]

CUADRADO = """
titulo: Prueba
plano: { ancho_m: 20, alto_m: 10 }
gnb: { nombre: gNB, x: 0, y: 0 }
ue:
  velocidad_m_s: 2
  ruta:
    - { nombre: A, x: 0, y: 0 }
    - { nombre: B, x: 10, y: 0 }
    - { nombre: C, x: 10, y: 10 }
    - { nombre: D, x: 0, y: 10 }
"""


def escribir(tmp_path, texto: str) -> Path:
    ruta = tmp_path / "escenario.yaml"
    ruta.write_text(texto, encoding="utf-8")
    return ruta


def en(segundos_de_unix: float) -> datetime:
    return datetime.fromtimestamp(segundos_de_unix, timezone.utc)


def test_el_escenario_por_defecto_es_valido_y_esta_dentro_del_plano():
    e = esc.cargar(esc.POR_DEFECTO)
    assert e.longitud_m > 0 and e.periodo_s == pytest.approx(e.longitud_m / e.ue.velocidad_m_s, abs=0.01)
    assert 0 <= e.gnb.x <= e.plano.ancho_m and 0 <= e.gnb.y <= e.plano.alto_m
    assert "solo visual" in e.nota


def test_la_ruta_es_un_bucle_y_su_longitud_incluye_la_vuelta(tmp_path):
    e = esc.cargar(escribir(tmp_path, CUADRADO))
    assert e.longitud_m == 40 and e.periodo_s == 20  # 4 lados de 10 m a 2 m/s


def test_el_ue_recorre_la_ruta_a_su_velocidad(tmp_path):
    e = esc.cargar(escribir(tmp_path, CUADRADO))
    inicio = 20 * 1_000_000  # múltiplo del periodo: el UE está en A
    p = esc.posicion(e, en(inicio))
    assert (p.x, p.y, p.desde, p.hacia, p.progreso) == (0, 0, "A", "B", 0)
    p = esc.posicion(e, en(inicio + 2.5))  # 5 m: mitad de A→B
    assert (p.x, p.y, p.desde, p.hacia) == (5, 0, "A", "B") and p.distancia_m == 5
    p = esc.posicion(e, en(inicio + 7.5))  # 15 m: mitad de B→C
    assert (p.x, p.y, p.desde) == (10, 5, "B") and p.distancia_m == round(math.hypot(10, 5), 2)
    p = esc.posicion(e, en(inicio + 17.5))  # 35 m: mitad de D→A (vuelve al principio)
    assert (p.x, p.y, p.desde, p.hacia) == (0, 5, "D", "A")
    assert esc.posicion(e, en(inicio + 20)).model_dump(exclude={"ts"}) == esc.posicion(e, en(inicio)).model_dump(exclude={"ts"})


def test_dos_pantallas_ven_al_ue_en_el_mismo_sitio(tmp_path):
    """La posición depende solo del reloj: no hay estado en el backend."""
    e1 = esc.cargar(escribir(tmp_path, CUADRADO))
    e2 = esc.cargar(escribir(tmp_path, CUADRADO))
    t = en(1_765_280_041.2)
    assert esc.posicion(e1, t) == esc.posicion(e2, t)


def test_nemotel_mapa_elige_otro_escenario(tmp_path, monkeypatch):
    ruta = escribir(tmp_path, CUADRADO)
    monkeypatch.setenv("NEMOTEL_MAPA", str(ruta))
    e = esc.cargar()
    assert e.titulo == "Prueba" and e.fichero == str(ruta)


@pytest.mark.parametrize(
    "texto, motivo",
    [
        ("plano: [", "no es un YAML válido"),
        (CUADRADO.replace("x: 10, y: 10", "x: 50, y: 10"), "fuera del plano"),
        (CUADRADO.replace("velocidad_m_s: 2", "velocidad_m_s: 0"), "no es válido"),
        ("titulo: sin nada más", "no es válido"),
    ],
)
def test_un_escenario_mal_escrito_dice_que_le_pasa(tmp_path, texto, motivo):
    with pytest.raises(esc.ErrorEscenario, match=motivo):
        esc.cargar(escribir(tmp_path, texto))


def test_un_escenario_que_no_existe_dice_que_variable_revisar(tmp_path):
    with pytest.raises(esc.ErrorEscenario, match="NEMOTEL_MAPA"):
        esc.cargar(tmp_path / "no-existe.yaml")


def test_una_ruta_sin_longitud_se_rechaza(tmp_path):
    texto = CUADRADO.replace("x: 10, y: 0", "x: 0, y: 0").replace("x: 10, y: 10", "x: 0, y: 0").replace("x: 0, y: 10", "x: 0, y: 0")
    with pytest.raises(esc.ErrorEscenario, match="no tiene longitud"):
        esc.cargar(escribir(tmp_path, texto))


# --- Rutas de la API (necesitan FastAPI: se saltan sin él) -------------------------------------------


@pytest.fixture()
def client():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)


def test_el_escenario_se_sirve_con_su_contrato(client):
    r = client.get("/api/mapa/escenario")
    assert r.status_code == 200
    e = Escenario.model_validate(r.json())
    assert e.longitud_m > 0 and len(e.ue.ruta) >= 2


def test_la_posicion_se_puede_pedir_en_un_instante(client, monkeypatch, tmp_path):
    monkeypatch.setenv("NEMOTEL_MAPA", str(escribir(tmp_path, CUADRADO)))
    r = client.get("/api/mapa/posicion", params={"t": 20 * 1_000_000 + 2.5}).json()
    assert (r["x"], r["y"], r["distancia_m"], r["desde"], r["hacia"]) == (5, 0, 5, "A", "B")
    assert client.get("/api/mapa/posicion").status_code == 200
    for raro in ("nan", "inf", "-1", "1e20"):  # antes respondían 500
        assert client.get("/api/mapa/posicion", params={"t": raro}).status_code == 422, raro


def test_un_escenario_roto_responde_500_con_el_motivo(client, monkeypatch, tmp_path):
    monkeypatch.setenv("NEMOTEL_MAPA", str(tmp_path / "no-existe.yaml"))
    r = client.get("/api/mapa/escenario")
    assert r.status_code == 500 and "NEMOTEL_MAPA" in r.json()["detail"]


# --- Pantalla ---------------------------------------------------------------------------------------------


def test_la_pestana_mapa_esta_registrada_con_sus_estilos():
    registro = (RAIZ / "frontend" / "js" / "modules" / "registry.js").read_text(encoding="utf-8")
    assert 'id: "mapa"' in registro and 'import("./mapa/index.js")' in registro
    js = (RAIZ / "frontend" / "js" / "modules" / "mapa" / "index.js").read_text(encoding="utf-8")
    assert 'styles: ["css/mapa.css"]' in js and 'const API = "/api/mapa"' in js
    assert (RAIZ / "frontend" / "css" / "mapa.css").is_file()
