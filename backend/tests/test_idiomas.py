"""Idiomas de la interfaz (frontend/js/core/i18n.js y frontend/js/i18n/*.js).

El diccionario inglés se lee como texto (no hace falta Node): cada línea «"texto": "traducción",».
scripts/textos_sin_traducir.py lista lo que falta; aquí se exige que el marco de la aplicación (cabecera,
barra lateral, atajos, componentes comunes) y Seguridad UE estén traducidos del todo.
"""

import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "scripts"))

import textos_sin_traducir as tst  # noqa: E402

EN = RAIZ / "frontend" / "js" / "i18n" / "en.js"


def test_el_diccionario_ingles_se_lee_entero_y_sin_claves_repetidas():
    texto = EN.read_text(encoding="utf-8")
    lineas = re.findall(r'^\s*"((?:[^"\\]|\\.)*)":', texto, re.M)
    dicc = tst.diccionario("en")
    assert len(dicc) == len(lineas), "hay una clave repetida en en.js"
    assert len(dicc) >= 300


def test_cada_traduccion_usa_las_mismas_partes_variables():
    for es, en in tst.diccionario("en").items():
        assert set(re.findall(r"\{(\w+)\}", en)) <= set(re.findall(r"\{(\w+)\}", es)), es


def test_el_marco_de_la_aplicacion_y_seguridad_ue_estan_traducidos():
    zonas = ("shell/", "shared/", "core/", "main.js", "modules/seguridad-ue/", "modules/salud/secuencia.js", "modules/logs/sesiones.js")
    pendientes = {c: f for c, f in tst.faltan("en").items() if any(x.startswith(zonas) for x in f)}
    assert not pendientes, f"Faltan en frontend/js/i18n/en.js: {sorted(pendientes)}"


def test_la_cabecera_tiene_el_boton_de_idioma_y_main_arranca_el_traductor():
    js = RAIZ / "frontend" / "js"
    cabecera = (js / "shell" / "header.js").read_text(encoding="utf-8")
    assert "cambiarIdioma(" in cabecera and "siguienteIdioma()" in cabecera
    main = (js / "main.js").read_text(encoding="utf-8")
    assert main.index("iniciarTraductor();") < main.index("mountSidebar(")
    i18n = (js / "core" / "i18n.js").read_text(encoding="utf-8")
    assert 'localStorage.setItem(CLAVE, id)' in i18n and "location.reload()" in i18n  # se recuerda el idioma
