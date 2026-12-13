"""Evidencias (core/evidencia.py), el log del portal y las sesiones guardadas del módulo Logs."""

import gzip
import logging
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.core.evidencia import Evidencia, dentro_de, fragmento
from app.main import app
from app.modules.logs import fuentes as fu
from app.modules.logs import parsers, portal
from app.modules.logs.sesiones import Sesiones, es_problema

client = TestClient(app, base_url="http://127.0.0.1")


@pytest.fixture
def logs(tmp_path, monkeypatch):
    """Una carpeta de logs del laboratorio con un log y una sesión guardada."""
    carpeta = tmp_path / "Logs"
    carpeta.mkdir()
    (carpeta / "ue1.log").write_text("".join(f"2026-12-10T10:00:{i:02d}.000000 [NAS5G  ] [I] línea {i}\n" for i in range(1, 21)))
    sesion = carpeta / "old" / "2026-12-10_183012"
    sesion.mkdir(parents=True)
    with gzip.open(sesion / "ue_ue1.log.gz", "wt") as f:
        f.write("2026-12-10T10:00:01.000000 [NAS5G  ] [I] Sending Registration Request\n")
        f.write("2026-12-10T10:00:02.000000 [NAS5G  ] [E] Registration Reject\n")
    (sesion / "gnb_zmq.yaml").write_text("log:\n  filename: /tmp/gnb.log\n")
    for k in ("NEMOTEL_LAB_DIR", "NEMOTEL_LAB_CONFIG", "NEMOTEL_GNB_CONFIG", "NEMOTEL_UE_CONFIGS", "NEMOTEL_LAB_ARCHIVO"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("NEMOTEL_LAB_LOGS", str(carpeta))
    monkeypatch.setenv("NEMOTEL_PORTAL_LOG", str(carpeta / "nemotel_portal.log"))
    return carpeta


# --- core/evidencia.py ------------------------------------------------------------------------------------------


def test_fragmento_devuelve_las_lineas_alrededor(logs):
    f = fragmento(logs / "ue1.log", 10, antes=2, despues=2)
    assert [x.n for x in f.lineas] == [8, 9, 10, 11, 12]
    assert f.encontrada and f.lineas[2].texto.endswith("línea 10")


def test_fragmento_de_una_linea_que_ya_no_existe(logs):
    f = fragmento(logs / "ue1.log", 40, antes=2, despues=2)
    assert f.lineas == [] and not f.encontrada


def test_fragmento_lee_ficheros_comprimidos(logs):
    f = fragmento(logs / "old" / "2026-12-10_183012" / "ue_ue1.log.gz", 2, antes=1, despues=1)
    assert [x.n for x in f.lineas] == [1, 2] and "Registration Reject" in f.lineas[1].texto


def test_dentro_de_rechaza_lo_que_esta_fuera_y_los_enlaces(logs, tmp_path):
    fuera = tmp_path / "secreto.txt"
    fuera.write_text("x\n")
    enlace = logs / "enlace.log"
    enlace.symlink_to(fuera)
    assert dentro_de(logs / "ue1.log", [logs])
    assert not dentro_de(fuera, [logs])
    assert not dentro_de(enlace, [logs])  # el enlace apunta fuera: se mira el destino real
    assert not dentro_de(logs / "no-existe.log", [logs])


def test_dentro_de_no_acepta_una_raiz_fichero_que_es_un_enlace(tmp_path):
    # Log en /tmp: otro usuario deja /tmp/gnb.log -> /etc/shadow antes de que arranque el gNB
    secreto = tmp_path / "shadow"
    secreto.write_text("root:x\n")
    raiz = tmp_path / "gnb.log"
    raiz.symlink_to(secreto)
    assert not dentro_de(raiz, [raiz])
    assert not dentro_de(secreto, [raiz])


def test_evidencia_recorta_textos_largos():
    e = Evidencia.de_orden("ip -4 addr", "x" * 10_000)
    assert e.tipo == "orden" and len(e.texto) == 4000


# --- /api/logs/fragmento -------------------------------------------------------------------------------------------


def test_ruta_fragmento(logs):
    r = client.get("/api/logs/fragmento", params={"ruta": str(logs / "ue1.log"), "linea": 3, "contexto": 1})
    assert r.status_code == 200, r.text
    assert [x["n"] for x in r.json()["lineas"]] == [2, 3, 4]


def test_ruta_fragmento_no_sirve_ficheros_ajenos(logs):
    r = client.get("/api/logs/fragmento", params={"ruta": "/etc/passwd", "linea": 1})
    assert r.status_code == 404
    r = client.get("/api/logs/fragmento", params={"ruta": "ue1.log", "linea": 1})  # relativa
    assert r.status_code == 404


def test_ruta_fragmento_solo_desde_este_equipo(logs):
    remoto = TestClient(app, base_url="http://10.0.0.5")
    r = remoto.get("/api/logs/fragmento", params={"ruta": str(logs / "ue1.log"), "linea": 1})
    assert r.status_code == 403


# --- Sesiones guardadas ---------------------------------------------------------------------------------------------


def test_sesiones_y_sus_lineas_numeradas(logs):
    r = client.get("/api/logs/sesiones")
    assert r.status_code == 200
    datos = r.json()
    assert datos["existe"] and [s["id"] for s in datos["sesiones"]] == ["2026-12-10_183012"]
    assert datos["sesiones"][0]["problemas"] == 1
    r = client.get("/api/logs/sesiones/2026-12-10_183012/ue_ue1.log.gz", params={"problemas": True})
    assert r.status_code == 200
    assert r.json()["lineas"] == [{"n": 2, "texto": "2026-12-10T10:00:02.000000 [NAS5G  ] [E] Registration Reject"}]


@pytest.mark.parametrize("sesion,fichero", [("../etc", "passwd"), ("2026-12-10_183012", "..%2Fue1.log"), ("2026-12-10_183012", "nada.log")])
def test_sesiones_no_salen_de_su_carpeta(logs, sesion, fichero):
    assert client.get(f"/api/logs/sesiones/{sesion}/{fichero}").status_code == 404


def test_es_problema():
    assert es_problema("[E] algo") and es_problema("Registration Reject") and not es_problema("[I] RRC Connected")


def test_sesiones_sin_carpeta(tmp_path):
    s = Sesiones(tmp_path / "no-existe")
    assert s.ids() == [] and s.lineas("2026-12-10_183012", "ue.log.gz") is None


# --- Log del portal --------------------------------------------------------------------------------------------------


def test_el_log_del_portal_usa_el_formato_de_srsran_y_se_interpreta(tmp_path):
    destino = tmp_path / "portal.log"
    manejador = logging.FileHandler(destino, encoding="utf-8")
    manejador.setFormatter(portal.Formato())
    registrador = logging.getLogger("nemotel.pruebas")
    registrador.propagate = False  # solo a su fichero, no al log del portal
    registrador.addHandler(manejador)
    registrador.setLevel(logging.INFO)
    try:
        registrador.warning("El gNB no responde")
    finally:
        registrador.removeHandler(manejador)
        manejador.close()
    eventos = parsers.eventos_srsran(destino.read_text().splitlines(), "portal", "control")
    assert len(eventos) == 1 and eventos[0].nivel == "warning" and eventos[0].mensaje == "El gNB no responde"


def test_el_log_del_portal_no_guarda_el_sondeo():
    def registro(metodo, codigo):
        return logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d', ("127.0.0.1", metodo, "/api/x", "1.1", codigo), None)

    assert not portal.sin_sondeo(registro("GET", 200))
    assert portal.sin_sondeo(registro("GET", 404))
    assert portal.sin_sondeo(registro("POST", 200))


def test_el_portal_aparece_entre_las_fuentes(logs):
    registros, _capturas, _ues = fu.descubrir()
    portal_def = next(d for d in registros if d.fuente.id == "portal")
    assert portal_def.formato == "srsran" and portal_def.ruta == logs / "nemotel_portal.log"


def test_ruta_del_portal_sin_carpeta_de_logs(monkeypatch, tmp_path):
    monkeypatch.delenv("NEMOTEL_PORTAL_LOG", raising=False)
    ruta = portal.ruta({"HOME": str(tmp_path), "NEMOTEL_LAB_LOGS": str(tmp_path / "no-existe")})
    assert ruta.name.startswith("nemotel_portal-")


def test_fecha_de_una_sesion():
    from app.modules.logs.sesiones import fin_de_sesion

    assert fin_de_sesion("2026-12-10_183012").astimezone(timezone.utc).tzinfo is timezone.utc
    assert isinstance(fin_de_sesion("2026-12-10_183012"), datetime)


def test_el_log_del_portal_escribe_la_hora_en_utc():
    # Sin zona en la línea, el lector la toma como UTC (igual que las del gNB y el UE)
    registro = logging.LogRecord("nemotel.x", logging.INFO, "", 0, "hola", None, None)
    registro.created = 0.0  # 1970-01-01 00:00:00 UTC
    registro.msecs = 0
    assert portal.Formato().format(registro).startswith("1970-01-01T00:00:00.000 ")


def test_desde_deja_fuera_lo_anterior_al_arranque():
    from datetime import datetime, timezone

    from app.modules.logs import filtros as fl
    from app.modules.logs.schemas import Evento

    def ev(minuto):
        ts = datetime(2026, 12, 13, 17, minuto, tzinfo=timezone.utc)
        return Evento(id=f"e{minuto}", ts=ts, fuente="gnb", bloque="gnb", nivel="warning", capa="CU-CP", mensaje="x", crudo="x")

    criterio = fl.Criterio(desde=datetime(2026, 12, 13, 17, 44, 21, tzinfo=timezone.utc))
    assert not criterio.admite(ev(44)) and criterio.admite(ev(45))
