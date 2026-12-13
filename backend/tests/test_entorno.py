"""Carga del fichero .env (app/core/entorno.py)."""

import os

from app.core.entorno import RAIZ, cargar_env, leer_env


def test_leer_env_admite_comentarios_comillas_y_export(tmp_path):
    env = tmp_path / ".env"
    env.write_text(
        "# comentario\n"
        "\n"
        "NEMOTEL_A=1\n"
        "export NEMOTEL_B=dos\n"
        'NEMOTEL_C="con espacios # no es comentario"\n'
        "NEMOTEL_D='simple'\n"
        "NEMOTEL_E=http://127.0.0.1:11434  # comentario al final\n"
        "NEMOTEL_F=\n"
        "esto no es una variable\n",
        encoding="utf-8",
    )
    assert leer_env(env) == {
        "NEMOTEL_A": "1",
        "NEMOTEL_B": "dos",
        "NEMOTEL_C": "con espacios # no es comentario",
        "NEMOTEL_D": "simple",
        "NEMOTEL_E": "http://127.0.0.1:11434",
        "NEMOTEL_F": "",
    }


def test_lo_que_ya_esta_en_el_entorno_manda_sobre_el_env(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("NEMOTEL_PRUEBA_X=del_env\nNEMOTEL_PRUEBA_Y=del_env\n", encoding="utf-8")
    monkeypatch.setenv("NEMOTEL_PRUEBA_X", "de_la_linea_de_comandos")
    monkeypatch.delenv("NEMOTEL_PRUEBA_Y", raising=False)
    assert cargar_env(env) == env
    assert os.environ["NEMOTEL_PRUEBA_X"] == "de_la_linea_de_comandos"
    assert os.environ["NEMOTEL_PRUEBA_Y"] == "del_env"
    monkeypatch.delenv("NEMOTEL_PRUEBA_Y")


def test_sin_fichero_o_desactivado_no_se_carga_nada(tmp_path, monkeypatch):
    assert cargar_env(tmp_path / "no-existe") is None
    monkeypatch.setenv("NEMOTEL_ENV_FILE", "")
    assert cargar_env() is None  # las pruebas no leen el .env de quien las ejecuta


def test_la_plantilla_existe_y_configura_edge_con_el_ollama_local():
    plantilla = leer_env(RAIZ / ".env.example")
    assert plantilla["NEMOTEL_EDGE_OLLAMA_URL"] == "http://127.0.0.1:11434"
    assert "NEMOTEL_CLOUD_OLLAMA_URL" not in plantilla and "NEMOTEL_FOG_OLLAMA_URL" not in plantilla  # comentados
    assert all(not v for k, v in plantilla.items() if k.endswith("_TOKEN"))  # ningún secreto en el repositorio


def test_el_env_no_se_sube_al_repositorio():
    gitignore = (RAIZ / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ".env" in gitignore and "!.env.example" in gitignore
