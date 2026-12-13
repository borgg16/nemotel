"""Pruebas del token de las acciones con efecto (riesgo R7, T36): app/core/seguridad.py y la interfaz."""

import os
import stat
from pathlib import Path

import pytest

from tests.conftest import PANTALLA, TOKEN_PRUEBAS

pytest.importorskip("fastapi")

from fastapi import HTTPException  # noqa: E402

from app.core import seguridad  # noqa: E402

RAIZ = Path(__file__).resolve().parents[2]


class Peticion:
    """Lo mínimo de una Request que mira proteger()."""

    def __init__(self, cabeceras: dict, cliente: str = "127.0.0.1"):
        self.headers = {k.lower(): v for k, v in {"host": "127.0.0.1:8000", **cabeceras}.items()}
        self.client = type("Cliente", (), {"host": cliente})()


@pytest.fixture()
def sin_token_fijo(monkeypatch, tmp_path):
    """Sin NEMOTEL_TOKEN: el token sale del fichero (en tmp_path) o se crea."""
    monkeypatch.delenv("NEMOTEL_TOKEN", raising=False)
    monkeypatch.setenv("NEMOTEL_TOKEN_FILE", str(tmp_path / "nemotel" / "token"))
    monkeypatch.setitem(seguridad._token, "valor", None)
    return tmp_path / "nemotel" / "token"


def test_nemotel_token_manda():
    assert seguridad.token_actual() == TOKEN_PRUEBAS


def test_sin_token_se_crea_uno_que_solo_puede_leer_su_usuario_y_se_reutiliza(sin_token_fijo, monkeypatch):
    token = seguridad.token_actual()
    assert len(token) >= 24 and sin_token_fijo.read_text().strip() == token
    assert stat.S_IMODE(os.stat(sin_token_fijo).st_mode) == 0o600
    monkeypatch.setitem(seguridad._token, "valor", None)  # el portal se reinicia
    assert seguridad.token_actual() == token  # la pestaña abierta sigue valiendo


def test_un_token_guardado_se_usa_tal_cual(sin_token_fijo):
    sin_token_fijo.parent.mkdir(parents=True)
    sin_token_fijo.write_text("token-elegido-por-el-grupo-1234\n")
    assert seguridad.token_actual() == "token-elegido-por-el-grupo-1234"


def test_el_enlace_lleva_el_token_y_el_puerto(monkeypatch):
    monkeypatch.setenv("NEMOTEL_PORT", "8123")
    assert seguridad.enlace() == f"http://127.0.0.1:8123/#token={TOKEN_PRUEBAS}"


@pytest.mark.parametrize("token", [None, "", "otro-token-cualquiera-123456"])
def test_sin_el_token_correcto_no_hay_accion(token):
    cabeceras = {"X-Nemotel": "1"} | ({"X-Nemotel-Token": token} if token is not None else {})
    with pytest.raises(HTTPException) as error:
        seguridad.proteger(Peticion(cabeceras))
    assert error.value.status_code == 403 and "token" in error.value.detail


def test_con_el_token_correcto_pasa():
    seguridad.proteger(Peticion(PANTALLA))  # no lanza


def test_el_origen_y_la_cabecera_se_siguen_comprobando_antes_que_el_token():
    with pytest.raises(HTTPException, match="este equipo"):
        seguridad.proteger(Peticion(PANTALLA, cliente="192.168.1.50"))
    with pytest.raises(HTTPException, match="X-Nemotel"):
        seguridad.proteger(Peticion({"X-Nemotel-Token": TOKEN_PRUEBAS}))


def test_las_rutas_de_seguridad_ue_piden_el_token():
    from fastapi.testclient import TestClient

    from app.main import app

    try:
        sin_token = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 1), headers={"X-Nemotel": "1"})
        con_token = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 1), headers=PANTALLA)
    except TypeError:
        pytest.skip("este Starlette no permite fijar la IP del cliente de pruebas")
    r = sin_token.post("/api/seguridad_ue/simulador/parar")
    assert r.status_code == 403 and "token" in r.json()["detail"]
    r = con_token.post("/api/seguridad_ue/simulador/parar")
    assert r.status_code == 403 and "scripts/arrancar.sh (sin --mock)" in r.json()["detail"]  # pasa al siguiente filtro


def test_la_interfaz_recoge_el_token_antes_de_enrutar_y_lo_envia_en_las_acciones():
    js = RAIZ / "frontend" / "js"
    main = (js / "main.js").read_text(encoding="utf-8")
    assert main.index("capturarToken();") < main.index("navigate();")
    # Seguridad UE y Salud usan postAccion de core/api.js; el Asistente, sus propias cabeceras
    for fichero in ("core/api.js", "modules/asistente/api.js"):
        codigo = (js / fichero).read_text(encoding="utf-8")
        assert "cabecerasAccion(" in codigo and '"X-Nemotel": "1"' not in codigo, fichero
    assert "postAccion as postAccionApi" in (js / "modules" / "seguridad-ue" / "laboratorio.js").read_text(encoding="utf-8")
