"""Markdown del asistente en la interfaz (frontend/js/modules/asistente/markdown.js).

El analizador es JavaScript puro; sus pruebas (tests/js/markdown.test.mjs) se ejecutan con gjs si
está instalado (Fedora lo trae con GNOME). En la CI no lo está y se omiten; las comprobaciones
estáticas de abajo se ejecutan siempre.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
MODULO = RAIZ / "frontend" / "js" / "modules" / "asistente"


@pytest.mark.skipif(shutil.which("gjs") is None, reason="gjs no está instalado")
def test_el_analizador_markdown_pasa_sus_pruebas():
    r = subprocess.run(
        ["gjs", "-m", str(Path(__file__).parent / "js" / "markdown.test.mjs")],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert r.returncode == 0 and "TODO OK" in r.stdout, r.stdout + r.stderr


def test_las_respuestas_del_asistente_se_pintan_como_markdown_y_sin_innerhtml():
    index = (MODULO / "index.js").read_text(encoding="utf-8")
    md = (MODULO / "markdown.js").read_text(encoding="utf-8")
    assert 'import { markdown } from "./markdown.js"' in index
    assert "replaceChildren(markdown(" in index
    assert not re.search(r"\.(inner|outer)HTML\s*=|insertAdjacentHTML\(|DOMParser", md)
    # Los enlaces solo pueden ser web y se abren sin acceso a la consola
    assert "noopener noreferrer" in md and "^https?:" in md


def test_el_atributo_hidden_oculta_de_verdad_en_el_asistente():
    # Una regla con display (flex, grid…) anula el [hidden] del navegador: «Pensando…» no se ocultaba
    css = (RAIZ / "frontend" / "css" / "asistente.css").read_text(encoding="utf-8")
    assert re.search(r"\.as \[hidden\]\s*\{\s*display:\s*none !important;", css)
