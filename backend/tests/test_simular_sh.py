"""scripts/simular.sh: simula tráfico con iperf3 desde el UE pidiendo la contraseña de sudo.

Se ejecuta el script de verdad con ejecutables falsos (sudo, ip, iperf3) al principio del PATH, sin tocar
el equipo ni pedir ninguna contraseña."""

import fcntl
import json
import os
import subprocess
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "simular.sh"

MAESTRO = r"""#!/usr/bin/env bash
SIM="${SIM_DIR:?}"; n="$(basename "$0")"; echo "$n $*" >> "$SIM/ordenes"
case "$n" in
  sudo)
    case "${1:-}" in
      -k) rm -f "$SIM/clave"; exit 0 ;;
      -v) [ -e "$SIM/clave_lenta" ] && exec sleep 20
          [ "${SIM_CLAVE_OK:-1}" = 1 ] && touch "$SIM/clave"; exit $? ;;
    esac
    [ -e "$SIM/clave" ] || exit 1
    exec "$@" ;;
  ip)
    [[ "$*" == *"addr show"* ]] && [ "${SIM_UE:-1}" = 1 ] && echo "7: tun_srsue inet 10.45.1.2/24"
    [ "$1 $2" = "netns exec" ] && [ "$4" = iperf3 ] && { shift 3; exec "$@"; }
    exit 0 ;;
  iperf3)
    if [ "$1" = -s ]; then
      [ "${SIM_PUERTO_OCUPADO:-0}" = 1 ] && { echo "iperf3: error - Address already in use"; exit 1; }
      echo $$ > "$SIM/servidor"; exec sleep 20
    fi
    if [ -e "$SIM/larga" ]; then
      while kill -0 "$(cat "$SIM/servidor")" 2> /dev/null; do sleep 0.1; done
      echo "iperf3: error - the server has terminated"; exit 1
    fi
    echo "[  5]   0.00-30.04  sec  70.9 MBytes  19.8 Mbits/sec  0.412 ms  259/51772 (0.5%)  receiver" ;;
esac
"""


class Entorno:
    def __init__(self, tmp_path: Path):
        self.sim, self.bin, self.run, self.logs = (tmp_path / n for n in ("sim", "bin", "run", "Logs"))
        for carpeta in (self.sim, self.bin, self.logs):
            carpeta.mkdir()
        maestro = self.bin / "maestro"
        maestro.write_text(MAESTRO, encoding="utf-8")
        maestro.chmod(0o755)
        for nombre in ("sudo", "ip", "iperf3"):
            (self.bin / nombre).symlink_to(maestro)
        self.env = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}", "SIM_DIR": str(self.sim),
                    "NEMOTEL_CONTROL_DIR": str(self.run), "NEMOTEL_LAB_LOGS": str(self.logs),
                    "NEMOTEL_ENV": "ninguno", "HOME": str(tmp_path)}

    def abrir(self, *args: str, **extra) -> subprocess.Popen:
        return subprocess.Popen([str(SCRIPT), *args], env={**self.env, **extra}, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def lanzar(self, *args: str, **extra) -> int:
        p = self.abrir(*args, **extra)
        self.texto = "".join(p.communicate(timeout=30))
        return p.returncode

    def estado(self) -> dict:
        try:
            return json.loads((self.run / "simulador.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}

    def esperar(self, fase: str) -> None:
        fin = time.monotonic() + 10
        while self.estado().get("estado") != fase:
            assert time.monotonic() < fin, self.estado()
            time.sleep(0.05)

    @property
    def ordenes(self) -> list[str]:
        ruta = self.sim / "ordenes"
        return ruta.read_text(encoding="utf-8").splitlines() if ruta.exists() else []


@pytest.fixture()
def e(tmp_path):
    return Entorno(tmp_path)


def test_usa_los_valores_elegidos_y_resume_el_resultado(e):
    assert e.lanzar("subida", "udp", "20", "30", "ue1") == 0
    assert "iperf3 -c 10.53.1.1 -p 5202 -t 30 -u -b 20M" in e.ordenes
    assert e.estado()["estado"] == "ok"
    assert e.estado()["mensaje"] == "Simulación terminada: 19.8 Mbits/sec, pérdida 0.5%"
    assert "accion=simular resultado=ok" in (e.logs / "nemotel_control.log").read_text(encoding="utf-8")
    assert e.ordenes[0] == "sudo -k" and e.ordenes[-1] == "sudo -k"  # pide la contraseña siempre y no la deja


def test_tcp_de_bajada(e):
    assert e.lanzar("bajada", "tcp", "20", "10", "ue2") == 0
    assert any(o.startswith("ip netns exec ue2 iperf3") and o.endswith("-t 10 -R") for o in e.ordenes)


@pytest.mark.parametrize("args", [
    (), ("arriba", "udp", "20", "30"), ("subida", "icmp", "20", "30"), ("subida", "udp", "0", "30"),
    ("subida", "udp", "101", "30"), ("subida", "udp", "20", "4"), ("subida", "udp", "20", "301"),
    ("subida", "udp", "20;id", "30"), ("subida", "udp", "20", "30", "ue1;id"), ("subida", "udp", "20", "30", "-x"),
])
def test_rechaza_valores_no_validos_sin_pedir_la_contrasena(e, args):
    assert e.lanzar(*args) == 2
    assert e.ordenes == []


def test_sin_la_contrasena_no_se_hace_nada(e):
    assert e.lanzar("subida", "udp", "20", "30", SIM_CLAVE_OK="0") == 1
    assert "Contraseña incorrecta" in e.estado()["mensaje"]
    assert not any("iperf3" in o or "route" in o for o in e.ordenes)


def test_sin_ue_o_con_el_puerto_ocupado_lo_explica(e):
    assert e.lanzar("subida", "udp", "20", "30", SIM_UE="0") == 1
    assert "UE no está conectado" in e.estado()["mensaje"]
    assert e.lanzar("subida", "udp", "20", "30", SIM_PUERTO_OCUPADO="1") == 1
    assert "Address already in use" in e.estado()["mensaje"]


def test_un_log_de_root_no_impide_simular(e):
    (e.logs / "iperf3_servidor.log").touch(mode=0o444)  # lo deja así el portal cuando corre con sudo
    assert e.lanzar("subida", "udp", "20", "30") == 0


def test_parar_desde_la_pagina_detiene_la_simulacion_en_marcha(e):
    (e.sim / "larga").touch()
    p = e.abrir("subida", "udp", "20", "30")
    e.esperar("en_curso")
    (e.run / "simulador.parar").touch()
    assert p.wait(timeout=10) == 0
    assert e.estado()["mensaje"] == "Simulación detenida por el operador"
    assert not (e.run / "simulador.parar").exists()


def test_parar_mientras_espera_la_contrasena_la_cancela(e):
    (e.sim / "clave_lenta").touch()
    p = e.abrir("subida", "udp", "20", "30")
    e.esperar("esperando_clave")
    (e.run / "simulador.parar").touch()
    p.wait(timeout=10)
    assert e.estado()["estado"] == "error" and "cancelada" in e.estado()["mensaje"]


def test_una_simulacion_cada_vez(e):
    e.run.mkdir(mode=0o700)
    with open(e.run / "bloqueo_simulador", "w") as cerrojo:
        fcntl.flock(cerrojo, fcntl.LOCK_EX)
        assert e.lanzar("subida", "udp", "20", "30") == 3
    assert e.ordenes == []
