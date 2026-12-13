"""Carga de nemotel.env desde el backend (app/core/entorno.py): las mismas reglas que scripts/nemotel-env.sh."""

import os
import subprocess

from app.core.entorno import RAIZ, cargar_env, leer_env


def test_leer_env_admite_comentarios_comillas_export_y_solo_nemotel(tmp_path):
    env = tmp_path / "nemotel.env"
    env.write_text(
        "# comentario\n"
        "\n"
        "NEMOTEL_A=1\n"
        "export NEMOTEL_B=dos\n"
        'NEMOTEL_C="con espacios # no es comentario"\n'
        "NEMOTEL_D='simple'\n"
        "NEMOTEL_E=http://127.0.0.1:11434  # comentario al final\n"
        "NEMOTEL_F=\n"
        "NEMOTEL_G=~/ARM/Config\n"
        "PATH=/tmp/malo\n"  # solo NEMOTEL_*: el fichero no puede fijar PATH (con sudo, como root)
        "esto no es una variable\n",
        encoding="utf-8",
    )
    assert leer_env(env, casa=tmp_path / "casa") == {
        "NEMOTEL_A": "1",
        "NEMOTEL_B": "dos",
        "NEMOTEL_C": "con espacios # no es comentario",
        "NEMOTEL_D": "simple",
        "NEMOTEL_E": "http://127.0.0.1:11434",
        "NEMOTEL_F": "",
        "NEMOTEL_G": f"{tmp_path / 'casa'}/ARM/Config",
    }


def test_lo_que_ya_esta_en_el_entorno_manda(tmp_path, monkeypatch):
    env = tmp_path / "nemotel.env"
    env.write_text("NEMOTEL_PRUEBA_X=del_fichero\nNEMOTEL_PRUEBA_Y=del_fichero\n", encoding="utf-8")
    monkeypatch.setenv("NEMOTEL_PRUEBA_X", "de_la_linea_de_comandos")
    monkeypatch.delenv("NEMOTEL_PRUEBA_Y", raising=False)
    monkeypatch.delenv("NEMOTEL_ENV_FILE", raising=False)
    assert cargar_env(env) == env
    assert os.environ["NEMOTEL_PRUEBA_X"] == "de_la_linea_de_comandos"
    assert os.environ["NEMOTEL_PRUEBA_Y"] == "del_fichero"
    assert os.environ["NEMOTEL_ENV_FILE"] == str(env)
    monkeypatch.delenv("NEMOTEL_PRUEBA_Y")


def test_busca_nemotel_env_y_ninguno_no_carga_nada(tmp_path, monkeypatch):
    elegido = tmp_path / "otro.env"
    elegido.write_text("NEMOTEL_PRUEBA_Z=1\n", encoding="utf-8")
    monkeypatch.setenv("NEMOTEL_ENV", str(elegido))
    monkeypatch.delenv("NEMOTEL_PRUEBA_Z", raising=False)
    monkeypatch.delenv("NEMOTEL_ENV_FILE", raising=False)
    assert cargar_env() == elegido and os.environ["NEMOTEL_PRUEBA_Z"] == "1"
    monkeypatch.delenv("NEMOTEL_PRUEBA_Z")
    monkeypatch.setenv("NEMOTEL_ENV", "ninguno")
    assert cargar_env() is None  # las pruebas no leen el nemotel.env de quien las ejecuta


def test_lee_lo_mismo_que_el_cargador_de_bash(tmp_path):
    env = tmp_path / "nemotel.env"
    env.write_text("NEMOTEL_A=uno # comentario\nexport NEMOTEL_B=\"dos\"\nNEMOTEL_C=~/x\nOTRA=no\n", encoding="utf-8")
    salida = subprocess.run(
        ["bash", "-c", "source scripts/nemotel-env.sh; echo \"$NEMOTEL_A|$NEMOTEL_B|$NEMOTEL_C|${OTRA:-}\""],
        cwd=RAIZ, capture_output=True, text=True,
        env={"PATH": os.environ["PATH"], "RAIZ": str(RAIZ), "CASA": str(tmp_path), "NEMOTEL_ENV": str(env)},
    ).stdout.strip()
    python = leer_env(env, casa=tmp_path)
    assert salida == f"{python['NEMOTEL_A']}|{python['NEMOTEL_B']}|{python['NEMOTEL_C']}|"


def test_la_plantilla_configura_edge_con_el_ollama_local_y_sin_secretos():
    plantilla = leer_env(RAIZ / "nemotel.env.example")
    assert plantilla["NEMOTEL_EDGE_OLLAMA_URL"] == "http://127.0.0.1:11434"
    assert "NEMOTEL_CLOUD_OLLAMA_URL" not in plantilla and "NEMOTEL_FOG_OLLAMA_URL" not in plantilla  # comentados
    assert all(not v for k, v in plantilla.items() if k.endswith("_TOKEN"))  # ningún secreto en el repositorio


def test_la_configuracion_no_se_sube_al_repositorio():
    gitignore = (RAIZ / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "nemotel.env" in gitignore and ".env" in gitignore
