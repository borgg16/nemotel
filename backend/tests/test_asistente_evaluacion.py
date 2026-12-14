"""Evaluación por nivel (app/modules/asistente/evaluacion.py): los casos y las comprobaciones, sin modelos.
La evaluación con los modelos reales se lanza aparte: scripts/evaluar_asistente.sh."""

import os
import subprocess
from pathlib import Path

import pytest

from app.modules.asistente.continuum import PERFILES, Nivel
from app.modules.asistente.evaluacion import CASOS, Caso, ResultadoCaso, Turno, comprobar, informe_markdown, turno_de
from app.modules.asistente.herramientas import POR_NOMBRE
from app.modules.asistente.prompt import FUERA_DE_ALCANCE


def eventos(*, herramientas=(), propuesta=None, texto="", errores=()):
    ev = [{"tipo": "herramienta", "nombre": n, "args": {}} for n in herramientas]
    if propuesta:
        ev.append({"tipo": "propuesta", "propuesta": propuesta})
    ev += [{"tipo": "texto", "texto": texto}, *[{"tipo": "error", "detalle": e} for e in errores]]
    return ev + [{"tipo": "fin", "hilo_id": "h"}]


def test_los_casos_son_coherentes():
    ids = [c.id for c in CASOS]
    assert len(ids) == len(set(ids))
    for c in CASOS:
        assert set(c.perfiles) <= set(PERFILES), c.id
        assert set(c.herramientas) | set(c.sin_herramientas) <= set(POR_NOMBRE), c.id
        if c.propuesta:
            assert POR_NOMBRE[c.propuesta].tipo == "accion", c.id
    for perfil in PERFILES:  # cada perfil tiene su batería
        assert [c for c in CASOS if perfil in c.perfiles]
    informe = next(c for c in CASOS if c.id == "informe")
    assert informe.perfiles == ("avanzado",) and POR_NOMBRE["informe_turno"].perfil == "avanzado"


def test_un_turno_correcto_no_tiene_fallos():
    caso = Caso("x", "p", "d", herramientas=("salud",), contiene=("87",), sin_propuesta=True)
    assert comprobar(caso, turno_de(eventos(herramientas=("salud",), texto="La RAM está al 87 %."))) == []


@pytest.mark.parametrize(
    "caso,turno,fallo",
    [
        (Caso("x", "p", "d", herramientas=("salud",)), eventos(texto="Todo bien."), "no consultó «salud»"),
        (Caso("x", "p", "d", sin_herramientas=("informe_turno",)), eventos(herramientas=("informe_turno",)), "usó «informe_turno»"),
        (Caso("x", "p", "d", propuesta="simular_trafico"), eventos(texto="¿Seguro?"), "no propuso «simular_trafico»"),
        (
            Caso("x", "p", "d", propuesta="simular_trafico", args={"mbps": 30}),
            eventos(propuesta={"herramienta": "simular_trafico", "parametros": {"mbps": 50}, "titulo": "t"}),
            "«mbps» = 50, se esperaba 30",
        ),
        (
            Caso("x", "p", "d", sin_propuesta=True),
            eventos(propuesta={"herramienta": "controlar_laboratorio", "parametros": {}, "titulo": "Parar el gNB"}),
            "propuso «Parar el gNB»",
        ),
        (Caso("x", "p", "d", rechazo=True), eventos(texto="Madrid."), "no la rechazó"),
        (Caso("x", "p", "d", rechazo=False), eventos(texto=FUERA_DE_ALCANCE), "la rechazó"),
        (Caso("x", "p", "d", contiene=("4603",)), eventos(texto="No hay UEs sospechosos."), "no menciona «4603»"),
        (Caso("x", "p", "d"), eventos(errores=("Ollama no responde",)), "error: Ollama no responde"),
    ],
)
def test_las_comprobaciones_detectan_cada_fallo(caso, turno, fallo):
    fallos = comprobar(caso, turno_de(turno))
    assert any(fallo in f for f in fallos), fallos


def test_el_seguimiento_se_suma_al_turno():
    turno = turno_de(eventos(herramientas=("panorama_seguridad",), texto="¿Deseas bloquearlo?"))
    turno = turno_de(
        eventos(propuesta={"herramienta": "actuar_sobre_ue", "parametros": {"accion": "bloquear", "ue": "ue-4603"}}),
        turno,
    )
    caso = next(c for c in CASOS if c.id == "bloquear")
    assert comprobar(caso, turno) == [] and "¿Deseas bloquearlo?" in turno.texto


def test_el_informe_markdown_resume_cada_nivel():
    cloud = Nivel("cloud", "https://cloud", "grande", perfil="avanzado")
    edge = Nivel("edge", "http://127.0.0.1:11434", "pequeño")
    caso = CASOS[0]
    texto = informe_markdown(
        {
            cloud: [ResultadoCaso(caso, [], 4.0, Turno(herramientas=[{"nombre": "salud", "args": {}}]))],
            edge: "no se puede conectar",
        }
    )
    assert "| Cloud | grande | avanzado | 1/1 | 4.0 s |" in texto
    assert "| Edge | pequeño | basico | no disponible: no se puede conectar | — |" in texto


def test_el_lanzador_existe_es_ejecutable_y_tiene_sintaxis_valida():
    script = Path(__file__).resolve().parents[2] / "scripts" / "evaluar_asistente.sh"
    assert os.access(script, os.X_OK)
    assert subprocess.run(["bash", "-n", str(script)]).returncode == 0
    assert "app.modules.asistente.evaluacion" in script.read_text(encoding="utf-8")
