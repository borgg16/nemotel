"""scripts/lab.sh: arranca, para y reinicia el laboratorio pidiendo la contraseña de sudo.

Se ejecuta el script de verdad, pero con ejecutables falsos (sudo, docker, tmux, pgrep, pkill, ss, ip…)
al principio del PATH: simulan el laboratorio y apuntan cada orden. Así se comprueba el orden de las
operaciones, que la contraseña se pide siempre, el cerrojo y el estado que lee la API, sin tocar el equipo.
"""

import fcntl
import json
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "lab.sh"

MAESTRO = r"""#!/usr/bin/env bash
# Ejecutable falso: hace de sudo, docker, pgrep, pkill, tmux, ss, ip y sleep según su nombre.
SIM="${SIM_DIR:?}"
n="$(basename "$0")"
echo "$n $*" >> "$SIM/ordenes"
ultimo="${*: -1}"
case "$n" in
  sleep) exit 0 ;;
  sudo)
    case "${1:-}" in
      -k) rm -f "$SIM/clave"; exit 0 ;;
      -v) if [ "${SIM_CLAVE_OK:-1}" = 1 ]; then touch "$SIM/clave"; exit 0; else exit 1; fi ;;
    esac
    [ -e "$SIM/clave" ] || { echo "sudo: se requiere contraseña" >&2; exit 1; }
    exec "$@" ;;
  docker)
    case "$1" in
      inspect) if [ -e "$SIM/core" ]; then echo true; else echo false; fi ;;
      compose) touch "$SIM/core" ;;
      stop) rm -f "$SIM/core" ;;
    esac ;;
  pgrep) [ -e "$SIM/vivo_$ultimo" ]; exit $? ;;
  pkill) rm -f "$SIM/vivo_$ultimo"; [ "$ultimo" = srsue ] && rm -f "$SIM/ip"; exit 0 ;;
  tmux)
    case "$1" in
      new-session)
        if [[ "$ultimo" == *gnb* ]]; then
          touch "$SIM/vivo_gnb"; echo "==== gNB started ===" >> "$SIM_LOGS/gnb_consola.log"
        else
          touch "$SIM/vivo_srsue"; touch "$SIM/ip"
        fi ;;
    esac ;;
  ss) if [ -e "$SIM/vivo_gnb" ] && [ -e "$SIM/core" ]; then echo "ESTAB 0 0 10.53.1.1:38412 10.53.1.2:38412"; fi ;;
  ip)
    case "$1 $2" in
      "-4 -o") printf '2: eth0 inet 10.53.1.1/24\n3: br0 inet 172.19.1.1/24\n' ;;
      "netns list") [ -e "$SIM/netns" ] && echo ue1 ;;
      "netns add") touch "$SIM/netns" ;;
      "netns exec")
        if [[ "$*" == *"addr show tun_srsue"* ]] && [ -e "$SIM/ip" ]; then echo "7: tun_srsue    inet 10.45.1.2/24 scope global"; fi ;;
    esac ;;
esac
exit 0
"""


class Entorno:
    def __init__(self, tmp_path: Path):
        self.sim = tmp_path / "sim"
        self.bin = tmp_path / "bin"
        self.run = tmp_path / "run"
        self.lab = tmp_path / "lab"
        self.logs = tmp_path / "lab" / "Logs"
        for carpeta in (self.sim, self.bin, self.logs, self.lab / "Config", tmp_path / "docker"):
            carpeta.mkdir(parents=True, exist_ok=True)
        (self.lab / "Config" / "gnb_zmq.yaml").write_text("metrics:\n  addr: 172.19.1.1\n", encoding="utf-8")
        maestro = self.bin / "maestro"
        maestro.write_text(MAESTRO, encoding="utf-8")
        maestro.chmod(0o755)
        for nombre in ("sudo", "docker", "pgrep", "pkill", "tmux", "ss", "ip", "sleep"):
            (self.bin / nombre).symlink_to(maestro)
        self.env = {
            **os.environ,
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "SIM_DIR": str(self.sim),
            "SIM_LOGS": str(self.logs),
            "NEMOTEL_CONTROL_DIR": str(self.run),
            "NEMOTEL_LAB_DIR": str(self.lab),
            "NEMOTEL_OCUDU_DOCKER": str(tmp_path / "docker"),
            "NEMOTEL_LAB_ESPERA": "3",
            "HOME": str(tmp_path),
        }

    # estado simulado del equipo
    def poner(self, *marcas: str) -> None:
        for marca in marcas:
            (self.sim / marca).touch()

    def hay(self, marca: str) -> bool:
        return (self.sim / marca).exists()

    def lanzar(self, accion: str, clave_ok: bool = True, **extra) -> subprocess.CompletedProcess:
        env = {**self.env, "SIM_CLAVE_OK": "1" if clave_ok else "0", **extra}
        return subprocess.run([str(SCRIPT), accion], env=env, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)

    @property
    def ordenes(self) -> list[str]:
        ruta = self.sim / "ordenes"
        return ruta.read_text(encoding="utf-8").splitlines() if ruta.exists() else []

    def indice(self, texto: str, desde: int = 0) -> int:
        return next(i for i, o in enumerate(self.ordenes) if i >= desde and texto in o)

    def arranque(self, pieza: str) -> int:
        """Índice de la orden que lanza gnb o ue en su sesión de tmux (no la que la cierra)."""
        return next(i for i, o in enumerate(self.ordenes) if o.startswith(f"tmux new-session -d -s nemotel-{pieza}"))

    def estado(self) -> dict:
        return json.loads((self.run / "estado.json").read_text(encoding="utf-8"))

    @property
    def auditoria(self) -> str:
        ruta = self.logs / "nemotel_control.log"
        return ruta.read_text(encoding="utf-8") if ruta.exists() else ""


@pytest.fixture()
def e(tmp_path):
    return Entorno(tmp_path)


# --- seguridad: la contraseña ----------------------------------------------------------------------------

def test_una_accion_desconocida_se_rechaza_sin_ejecutar_nada(e):
    r = e.lanzar("borrar_todo")
    assert r.returncode == 2 and "Uso:" in r.stderr
    assert e.ordenes == []


def test_sin_la_contrasena_correcta_no_se_hace_nada(e):
    e.poner("core", "vivo_gnb")
    r = e.lanzar("parar_core", clave_ok=False)
    assert r.returncode == 1
    assert e.hay("core") and e.hay("vivo_gnb")  # todo sigue como estaba
    assert not any(o.startswith(("docker stop", "pkill", "tmux")) for o in e.ordenes)
    assert e.estado()["estado"] == "error" and "Contraseña" in e.estado()["mensaje"]


def test_la_contrasena_se_pide_siempre_y_no_se_deja_guardada(e):
    e.lanzar("iniciar_core")
    primeras = e.ordenes[:2]
    assert primeras == ["sudo -k", "sudo -v"]  # antes de nada: se borra la guardada y se pide de nuevo
    assert e.ordenes[-1] == "sudo -k"           # y al terminar se borra otra vez
    assert not e.hay("clave")


def test_sin_haber_pasado_por_la_contrasena_sudo_no_ejecuta_nada(e):
    # El sudo falso solo deja actuar tras «sudo -v»: si el script se saltara la contraseña, fallaría
    r = subprocess.run(["sudo", "tmux", "new-session"], env=e.env, capture_output=True, text=True)
    assert r.returncode == 1 and not e.hay("vivo_gnb")


# --- las piezas -------------------------------------------------------------------------------------------------

def test_iniciar_el_core(e):
    r = e.lanzar("iniciar_core")
    assert r.returncode == 0 and e.hay("core")
    assert e.estado()["estado"] == "ok" and e.estado()["mensaje"] == "core iniciado"
    assert "accion=iniciar_core resultado=ok" in e.auditoria


def test_el_gnb_necesita_el_core(e):
    r = e.lanzar("iniciar_gnb")
    assert r.returncode == 1 and not e.hay("vivo_gnb")
    assert "core no está en marcha" in e.estado()["mensaje"]


def test_iniciar_el_gnb_espera_a_que_este_listo(e):
    e.poner("core")
    r = e.lanzar("iniciar_gnb")
    assert r.returncode == 0 and e.hay("vivo_gnb")
    assert e.estado()["mensaje"] == "gNB iniciado y conectado al AMF"
    assert (e.run / "gnb_fresco").exists() and not (e.run / "gnb_usado").exists()


def test_el_gnb_que_se_cierra_al_arrancar_se_notifica(e):
    e.poner("core")
    # el tmux falso lo deja vivo; se simula que muere quitando su marca justo después de lanzarlo
    (e.bin / "tmux").unlink()
    cierra = e.bin / "tmux"
    cierra.write_text("#!/usr/bin/env bash\necho \"tmux $*\" >> \"$SIM_DIR/ordenes\"\nexit 0\n", encoding="utf-8")
    cierra.chmod(0o755)
    r = e.lanzar("iniciar_gnb")
    assert r.returncode == 1 and "se cerró al arrancar" in e.estado()["mensaje"]


def test_iniciar_el_ue_deja_su_ip_y_su_ruta(e):
    e.poner("core")
    r = e.lanzar("iniciar_ue")
    assert r.returncode == 0 and e.hay("vivo_srsue")
    assert "UE registrado con IP 10.45.1.2" in e.estado()["mensaje"]
    assert any("ip netns exec ue1 ip route replace default via 10.45.1.1" in o for o in e.ordenes)
    assert (e.run / "gnb_usado").exists()  # a ese gNB ya se conectó un UE


def test_el_ue_arranca_contra_un_gnb_recien_arrancado(e):
    e.poner("core")
    e.lanzar("iniciar_ue")  # arranca el gNB y luego el UE
    assert e.arranque("gnb") < e.arranque("ue")


def test_si_el_gnb_ya_tuvo_un_ue_se_reinicia_antes_de_lanzar_otro(e):
    e.poner("core", "vivo_gnb")
    (e.run).mkdir(parents=True, exist_ok=True)
    (e.run / "gnb_fresco").touch(); (e.run / "gnb_usado").touch()  # ya se había usado
    e.lanzar("iniciar_ue")
    parada = e.indice("pkill -INT -x gnb")
    arranque_gnb = e.arranque("gnb")
    arranque_ue = e.arranque("ue")
    assert parada < arranque_gnb < arranque_ue


def test_un_gnb_arrancado_por_otro_medio_se_reinicia_para_el_ue(e):
    # Sin marca «fresco» (p. ej. lo lanzó arm-lab): no se sabe si es nuevo, así que se reinicia
    e.poner("core", "vivo_gnb")
    e.lanzar("iniciar_ue")
    assert e.indice("pkill -INT -x gnb") < e.arranque("ue")


def test_parar_el_gnb_para_tambien_el_ue(e):
    e.poner("core", "vivo_gnb", "vivo_srsue", "ip")
    e.lanzar("parar_gnb")
    assert e.indice("pkill -INT -x srsue") < e.indice("pkill -INT -x gnb")
    assert not e.hay("vivo_gnb") and not e.hay("vivo_srsue") and e.hay("core")


def test_parar_el_core_para_antes_todo_lo_que_depende_de_el(e):
    e.poner("core", "vivo_gnb", "vivo_srsue", "ip")
    r = e.lanzar("parar_core")
    assert r.returncode == 0 and not e.hay("core") and not e.hay("vivo_gnb") and not e.hay("vivo_srsue")
    assert e.indice("pkill -INT -x srsue") < e.indice("pkill -INT -x gnb") < e.indice("docker stop")


def test_parar_algo_ya_parado_no_es_un_error(e):
    r = e.lanzar("parar_ue")
    assert r.returncode == 0 and e.estado()["mensaje"] == "el UE ya estaba parado"


# --- la arquitectura entera -------------------------------------------------------------------------------------

def test_iniciar_todo_arranca_en_orden_core_gnb_ue(e):
    r = e.lanzar("iniciar_todo")
    assert r.returncode == 0 and e.hay("core") and e.hay("vivo_gnb") and e.hay("vivo_srsue")
    assert e.indice("docker compose") < e.arranque("gnb") < e.arranque("ue")
    assert e.estado()["mensaje"] == "laboratorio en marcha (core, gNB y UE)"


def test_parar_todo_para_en_orden_ue_gnb_core(e):
    e.poner("core", "vivo_gnb", "vivo_srsue", "ip")
    r = e.lanzar("parar_todo")
    assert r.returncode == 0 and not e.hay("core") and not e.hay("vivo_gnb") and not e.hay("vivo_srsue")
    assert e.indice("pkill -INT -x srsue") < e.indice("pkill -INT -x gnb") < e.indice("docker stop")


def test_reiniciar_todo_para_y_vuelve_a_arrancar_todo(e):
    e.poner("core", "vivo_gnb", "vivo_srsue", "ip")
    r = e.lanzar("reiniciar_todo")
    assert r.returncode == 0 and e.hay("core") and e.hay("vivo_gnb") and e.hay("vivo_srsue")
    parada = e.indice("docker stop")
    assert parada < e.indice("docker compose") < e.arranque("gnb") < e.arranque("ue")
    assert e.estado()["mensaje"] == "laboratorio reiniciado (core, gNB y UE)"


def test_reiniciar_el_core_vuelve_a_levantar_lo_que_estaba_en_marcha(e):
    e.poner("core", "vivo_gnb", "vivo_srsue", "ip")
    r = e.lanzar("reiniciar_core")
    assert r.returncode == 0 and e.hay("core") and e.hay("vivo_gnb") and e.hay("vivo_srsue")
    assert e.indice("docker stop") < e.indice("docker compose") < e.arranque("gnb") < e.arranque("ue")
    assert "core reiniciado y las piezas que dependen de él" == e.estado()["mensaje"]


def test_reiniciar_el_gnb_sin_ue_no_lanza_el_ue(e):
    e.poner("core", "vivo_gnb")
    e.lanzar("reiniciar_gnb")
    assert e.hay("vivo_gnb") and not e.hay("vivo_srsue")
    assert e.estado()["mensaje"] == "gNB reiniciado"


# --- una acción cada vez y estado para la API -----------------------------------------------------------------------

def test_si_hay_otra_accion_en_curso_no_se_empieza_otra(e):
    e.run.mkdir(parents=True, exist_ok=True)
    with open(e.run / "bloqueo", "w") as ocupado:
        fcntl.flock(ocupado, fcntl.LOCK_EX | fcntl.LOCK_NB)
        r = e.lanzar("iniciar_core")
    assert r.returncode == 3 and "otra acción en curso" in r.stderr
    assert e.ordenes == []


def test_el_estado_que_lee_la_api_dice_quien_que_y_cuando(e):
    e.poner("core")
    e.lanzar("parar_ue")
    estado = e.estado()
    assert estado["accion"] == "parar_ue" and estado["estado"] == "ok" and estado["usuario"]
    assert estado["inicio"].endswith("Z") and estado["fin"].endswith("Z") and isinstance(estado["pid"], int)


def test_el_estado_no_se_rompe_con_comillas_en_los_mensajes(e):
    e.poner("core")
    (e.lab / "Config" / "gnb_zmq.yaml").write_text("x: 172.19.1.1\n", encoding="utf-8")
    r = e.lanzar("iniciar_gnb", NEMOTEL_LAB_LOGS=str(e.logs))
    json.loads((e.run / "estado.json").read_text(encoding="utf-8"))  # sigue siendo JSON válido
    assert r.returncode == 0


def test_la_carpeta_del_estado_es_privada(e):
    e.lanzar("parar_ue")
    assert (e.run.stat().st_mode & 0o777) == 0o700


def test_el_script_acepta_exactamente_las_acciones_de_la_api():
    from app.modules.laboratorio.schemas import Accion

    texto = SCRIPT.read_text(encoding="utf-8")
    bloque = texto[texto.index('case "$ACCION" in'):texto.index("*)")]
    import re
    del_script = set(re.findall(r"(?:iniciar|parar|reiniciar)_(?:core|gnb|ue|todo)", bloque))
    assert del_script == {a.value for a in Accion}
