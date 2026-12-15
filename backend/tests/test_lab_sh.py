"""scripts/lab.sh: arranca, para y reinicia el laboratorio pidiendo la contraseña de sudo.

Se ejecuta el script de verdad, pero con ejecutables falsos (sudo, docker, tmux, pgrep, pkill, ss, ip…)
al principio del PATH: simulan el laboratorio y apuntan cada orden. Así se comprueba el orden de las
operaciones, que la contraseña se pide siempre, el cerrojo y el estado que lee la API, sin tocar el equipo.
"""

import fcntl
import json
from datetime import datetime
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
clave="$(printf '%s' "$ultimo" | tr '/ ' '__')"
netns_de() { sed -n 's/^[[:space:]]*netns[[:space:]]*=[[:space:]]*\([A-Za-z0-9_-]*\).*/\1/p' "$1" | head -1; }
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
  pgrep) [ -e "$SIM/vivo_$clave" ]; exit $? ;;
  pkill)
    rm -f "$SIM/vivo_$clave"
    if [[ "$ultimo" == "srsue "* ]]; then rm -f "$SIM/ip_$(netns_de "${ultimo#srsue }")"; fi
    exit 0 ;;
  tmux)
    case "$1" in
      new-session)
        if [[ "$ultimo" == "exec stdbuf -oL -eL srsue "* ]]; then
          linea="$(printf '%s' "$ultimo" | sed -n 's/^exec stdbuf -oL -eL \(srsue [^ ]*\) >>.*/\1/p')"
          touch "$SIM/vivo_$(printf '%s' "$linea" | tr '/ ' '__')"
          touch "$SIM/ip_$(netns_de "${linea#srsue }")"
        else
          touch "$SIM/vivo_gnb"; echo "==== gNB started ===" >> "$SIM_LOGS/gnb_consola.log"
        fi ;;
    esac ;;
  ss) if [ -e "$SIM/vivo_gnb" ] && [ -e "$SIM/core" ]; then echo "ESTAB 0 0 10.53.1.1:38412 10.53.1.2:38412"; fi ;;
  ip)
    case "$1 $2" in
      "-4 -o") printf '2: eth0 inet 10.53.1.1/24\n3: br0 inet 172.19.1.1/24\n' ;;
      "netns list") [ -e "$SIM/netns" ] && echo ue1 ;;
      "netns add") touch "$SIM/netns" ;;
      "netns exec")
        if [[ "$*" == *"addr show "* ]] && [ -e "$SIM/ip_$3" ]; then
          echo "7: ${@: -1}    inet 10.45.1.$(( ${3//[!0-9]/} + 1 ))/24 scope global"
        fi ;;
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
        self.confs: dict[str, Path] = {}
        self.agregar_ue("ue1", "ue_zmq.conf")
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
            "NEMOTEL_ENV": "ninguno",  # nunca el nemotel.env de quien ejecuta las pruebas
            "HOME": str(tmp_path),
        }

    def agregar_ue(self, ue_id: str, nombre: str | None = None) -> Path:
        """Una configuración de srsue más (cada UE se identifica por su netns)."""
        ruta = self.lab / "Config" / (nombre or f"ue_zmq_{ue_id}.conf")
        ruta.write_text(f"[usim]\nimsi = 00101012345678{len(self.confs)}\n[gw]\nnetns = {ue_id}\nip_devname = tun_srsue\n", encoding="utf-8")
        self.confs[ue_id] = ruta
        return ruta

    def marca_ue(self, ue_id: str) -> str:
        return "vivo_" + f"srsue {self.confs[ue_id]}".replace("/", "_").replace(" ", "_")

    def poner_ue(self, ue_id: str) -> None:
        self.poner(self.marca_ue(ue_id), f"ip_{ue_id}", "netns")

    def ue_vivo(self, ue_id: str) -> bool:
        return self.hay(self.marca_ue(ue_id))

    def parada_ue(self, ue_id: str) -> int:
        return self.indice(f"pkill -INT -f -x srsue {self.confs[ue_id]}")

    def arranque_ue(self, ue_id: str) -> int:
        return next(i for i, o in enumerate(self.ordenes) if o.startswith(f"tmux new-session -d -s nemotel-ue-{ue_id} "))

    # estado simulado del equipo
    def poner(self, *marcas: str) -> None:
        for marca in marcas:
            (self.sim / marca).touch()

    def hay(self, marca: str) -> bool:
        return (self.sim / marca).exists()

    def lanzar(self, accion: str, clave_ok: bool = True, ue: str | None = None, **extra) -> subprocess.CompletedProcess:
        env = {**self.env, "SIM_CLAVE_OK": "1" if clave_ok else "0", **extra}
        return subprocess.run([str(SCRIPT), accion, *([ue] if ue else [])], env=env, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)

    @property
    def ordenes(self) -> list[str]:
        ruta = self.sim / "ordenes"
        return ruta.read_text(encoding="utf-8").splitlines() if ruta.exists() else []

    def indice(self, texto: str, desde: int = 0) -> int:
        return next(i for i, o in enumerate(self.ordenes) if i >= desde and texto in o)

    def arranque(self, pieza: str) -> int:
        """Índice de la orden que lanza el gNB en su sesión de tmux (no la que la cierra)."""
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
    assert r.returncode == 0 and e.ue_vivo("ue1")
    assert "UE ue1 registrado con IP 10.45.1.2" in e.estado()["mensaje"]
    assert any("ip netns exec ue1 ip route replace default via 10.45.1.1" in o for o in e.ordenes)
    assert (e.run / "gnb_usado").exists()  # a ese gNB ya se conectó un UE


def test_el_ue_arranca_contra_un_gnb_recien_arrancado(e):
    e.poner("core")
    e.lanzar("iniciar_ue")  # arranca el gNB y luego el UE
    assert e.arranque("gnb") < e.arranque_ue("ue1")


def test_si_el_gnb_ya_tuvo_un_ue_se_reinicia_antes_de_lanzar_otro(e):
    e.poner("core", "vivo_gnb")
    (e.run).mkdir(parents=True, exist_ok=True)
    (e.run / "gnb_fresco").touch(); (e.run / "gnb_usado").touch()  # ya se había usado
    e.lanzar("iniciar_ue")
    parada = e.indice("pkill -INT -x gnb")
    arranque_gnb = e.arranque("gnb")
    arranque_ue = e.arranque_ue("ue1")
    assert parada < arranque_gnb < arranque_ue


def test_un_gnb_arrancado_por_otro_medio_se_reinicia_para_el_ue(e):
    # Sin marca «fresco» (p. ej. lo lanzó arm-lab): no se sabe si es nuevo, así que se reinicia
    e.poner("core", "vivo_gnb")
    e.lanzar("iniciar_ue")
    assert e.indice("pkill -INT -x gnb") < e.arranque_ue("ue1")


def test_parar_el_gnb_para_tambien_el_ue(e):
    e.poner("core", "vivo_gnb")
    e.poner_ue("ue1")
    e.lanzar("parar_gnb")
    assert e.parada_ue("ue1") < e.indice("pkill -INT -x gnb")
    assert not e.hay("vivo_gnb") and not e.ue_vivo("ue1") and e.hay("core")


def test_parar_el_core_para_antes_todo_lo_que_depende_de_el(e):
    e.poner("core", "vivo_gnb")
    e.poner_ue("ue1")
    r = e.lanzar("parar_core")
    assert r.returncode == 0 and not e.hay("core") and not e.hay("vivo_gnb") and not e.ue_vivo("ue1")
    assert e.parada_ue("ue1") < e.indice("pkill -INT -x gnb") < e.indice("docker stop")


def test_parar_algo_ya_parado_no_es_un_error(e):
    r = e.lanzar("parar_ue")
    assert r.returncode == 0 and e.estado()["mensaje"] == "el UE ue1 ya estaba parado"


# --- la arquitectura entera -------------------------------------------------------------------------------------

def test_iniciar_todo_arranca_en_orden_core_gnb_ue(e):
    r = e.lanzar("iniciar_todo")
    assert r.returncode == 0 and e.hay("core") and e.hay("vivo_gnb") and e.ue_vivo("ue1")
    assert e.indice("docker compose") < e.arranque("gnb") < e.arranque_ue("ue1")
    assert e.estado()["mensaje"] == "laboratorio en marcha (core, gNB y UEs)"


def test_parar_todo_para_en_orden_ue_gnb_core(e):
    e.poner("core", "vivo_gnb")
    e.poner_ue("ue1")
    r = e.lanzar("parar_todo")
    assert r.returncode == 0 and not e.hay("core") and not e.hay("vivo_gnb") and not e.ue_vivo("ue1")
    assert e.parada_ue("ue1") < e.indice("pkill -INT -x gnb") < e.indice("docker stop")


def test_reiniciar_todo_para_y_vuelve_a_arrancar_todo(e):
    e.poner("core", "vivo_gnb")
    e.poner_ue("ue1")
    r = e.lanzar("reiniciar_todo")
    assert r.returncode == 0 and e.hay("core") and e.hay("vivo_gnb") and e.ue_vivo("ue1")
    parada = e.indice("docker stop")
    assert parada < e.indice("docker compose") < e.arranque("gnb") < e.arranque_ue("ue1")
    assert e.estado()["mensaje"] == "laboratorio reiniciado (core, gNB y UEs)"


def test_reiniciar_el_core_vuelve_a_levantar_lo_que_estaba_en_marcha(e):
    e.poner("core", "vivo_gnb")
    e.poner_ue("ue1")
    r = e.lanzar("reiniciar_core")
    assert r.returncode == 0 and e.hay("core") and e.hay("vivo_gnb") and e.ue_vivo("ue1")
    assert e.indice("docker stop") < e.indice("docker compose") < e.arranque("gnb") < e.arranque_ue("ue1")
    assert "core reiniciado y las piezas que dependen de él" == e.estado()["mensaje"]


def test_reiniciar_el_gnb_sin_ue_no_lanza_el_ue(e):
    e.poner("core", "vivo_gnb")
    e.lanzar("reiniciar_gnb")
    assert e.hay("vivo_gnb") and not e.ue_vivo("ue1")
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
    del_script = set(re.findall(r"(?:iniciar|parar|reiniciar)_(?:core|gnb|ues?|todo)", bloque))
    assert del_script == {a.value for a in Accion}
    # Las de Seguridad UE no se pueden pedir desde /api/laboratorio: tienen sus propias comprobaciones
    assert set(re.findall(r"\b(?:quitar_)?limit\w+", bloque)) == {"limitar_ue", "quitar_limite_ue"}


# --- limitar un UE (lo pide Seguridad UE) ----------------------------------------------------------------------

def test_limitar_y_quitar_el_limite(e):
    from app.modules.seguridad_ue.ajustes import AjustesSeguridad

    e.poner("core", "vivo_gnb")
    e.poner_ue("ue1")
    assert e.lanzar("limitar_ue", ue="ue1").returncode == 0
    e.indice(f"ip netns exec ue1 tc qdisc replace dev tun_srsue root tbf rate {AjustesSeguridad.limite_ul} ")
    assert (e.run / "limite_ue1").exists()
    assert e.estado()["mensaje"] == "subida del UE ue1 limitada a 1 Mb/s"
    assert e.lanzar("quitar_limite_ue", ue="ue1").returncode == 0
    e.indice("ip netns exec ue1 tc qdisc del dev tun_srsue root")
    assert not (e.run / "limite_ue1").exists()


def test_no_se_limita_un_ue_parado_ni_sin_contrasena(e):
    assert e.lanzar("limitar_ue", ue="ue1").returncode == 1
    e.poner_ue("ue1")
    assert e.lanzar("limitar_ue", ue="ue1", clave_ok=False).returncode == 1
    assert not any("tc qdisc" in o for o in e.ordenes) and not (e.run / "limite_ue1").exists()


def test_parar_el_ue_olvida_su_limite(e):
    e.poner_ue("ue1")
    e.lanzar("limitar_ue", ue="ue1")
    e.lanzar("parar_ue", ue="ue1")
    assert not (e.run / "limite_ue1").exists()


# --- varios UEs (varios srsue, cada uno con su configuración y su netns) -----------------------------------------

@pytest.fixture()
def tres(e):
    """Tres UEs descubiertos por sus configuraciones: ue1 (ue_zmq.conf), ue2 y ue3."""
    e.agregar_ue("ue2")
    e.agregar_ue("ue3")
    return e


def gnb_nuevo(e, *ues):
    e.poner("core", "vivo_gnb")
    e.run.mkdir(parents=True, exist_ok=True)
    (e.run / "gnb_fresco").touch()
    for u in ues:
        e.poner_ue(u)
    if ues:
        (e.run / "gnb_usado").touch()


def test_con_varios_ues_hay_que_decir_cual(tres):
    tres.poner("core")
    r = tres.lanzar("iniciar_ue")
    assert r.returncode == 1 and "Hay varios UEs (ue1 ue2 ue3): indica cuál" in tres.estado()["mensaje"]
    assert not any("tmux new-session" in o for o in tres.ordenes)


def test_un_ue_que_no_existe_se_rechaza(tres):
    tres.poner("core")
    r = tres.lanzar("iniciar_ue", ue="ue9")
    assert r.returncode == 1 and "No existe el UE «ue9»" in tres.estado()["mensaje"]


def test_un_identificador_de_ue_con_caracteres_raros_se_rechaza_antes_de_pedir_la_contrasena(tres):
    r = tres.lanzar("iniciar_ue", ue="ue1; rm -rf /")
    assert r.returncode == 2 and "no válido" in r.stderr
    assert tres.ordenes == []


def test_iniciar_un_ue_concreto_solo_lanza_ese(tres):
    tres.poner("core")
    r = tres.lanzar("iniciar_ue", ue="ue2")
    assert r.returncode == 0 and tres.ue_vivo("ue2") and not tres.ue_vivo("ue1") and not tres.ue_vivo("ue3")
    assert "UE ue2 registrado con IP 10.45.1.3" in tres.estado()["mensaje"]
    assert tres.estado()["ue"] == "ue2"
    assert any("ip netns exec ue2 ip route replace default via 10.45.1.1 dev tun_srsue" in o for o in tres.ordenes)


def test_cada_ue_corre_en_su_propia_sesion_de_tmux(tres):
    tres.poner("core")
    tres.lanzar("iniciar_ue", ue="ue2")
    assert any(o.startswith("tmux new-session -d -s nemotel-ue-ue2 ") for o in tres.ordenes)


def test_con_otros_ues_en_marcha_no_se_reinicia_el_gnb(tres):
    gnb_nuevo(tres, "ue1")  # el gNB ya tuvo un UE: con uno solo habría que reiniciarlo, con otros en marcha no
    r = tres.lanzar("iniciar_ue", ue="ue2")
    assert r.returncode == 0 and tres.ue_vivo("ue1") and tres.ue_vivo("ue2") and tres.hay("vivo_gnb")
    assert not any(o.startswith("pkill") and "gnb" in o for o in tres.ordenes)  # el gNB no se tocó
    assert not any(o.startswith("pkill") and "srsue" in o for o in tres.ordenes)  # y el UE que ya estaba, tampoco
    assert "el gNB no se reinició para no desconectar a: ue1" in tres.estado()["mensaje"]


def test_un_solo_ue_en_marcha_que_ya_uso_el_gnb_si_pide_reiniciarlo(tres):
    gnb_nuevo(tres)  # sin otros UEs en marcha
    (tres.run / "gnb_usado").touch()
    tres.lanzar("iniciar_ue", ue="ue2")
    assert tres.indice("pkill -INT -x gnb") < tres.arranque("gnb") < tres.arranque_ue("ue2")


def test_parar_un_ue_no_toca_a_los_demas(tres):
    gnb_nuevo(tres, "ue1", "ue2", "ue3")
    r = tres.lanzar("parar_ue", ue="ue2")
    assert r.returncode == 0 and not tres.ue_vivo("ue2") and tres.ue_vivo("ue1") and tres.ue_vivo("ue3")
    assert tres.hay("vivo_gnb") and tres.estado()["mensaje"] == "UE ue2 detenido"
    pkills = [o for o in tres.ordenes if o.startswith("pkill")]
    assert pkills and all(str(tres.confs["ue2"]) in o for o in pkills)  # solo se señaló al srsue de esa configuración


def test_parar_un_ue_ya_parado_no_es_un_error(tres):
    gnb_nuevo(tres, "ue1")
    r = tres.lanzar("parar_ue", ue="ue3")
    assert r.returncode == 0 and tres.estado()["mensaje"] == "el UE ue3 ya estaba parado"


def test_iniciar_todos_los_ues_arranca_un_gnb_nuevo_y_los_lanza_en_orden(tres):
    tres.poner("core")
    r = tres.lanzar("iniciar_ues")
    assert r.returncode == 0 and all(tres.ue_vivo(u) for u in ("ue1", "ue2", "ue3"))
    assert tres.arranque("gnb") < tres.arranque_ue("ue1") < tres.arranque_ue("ue2") < tres.arranque_ue("ue3")
    assert sum(1 for o in tres.ordenes if o.startswith("tmux new-session -d -s nemotel-gnb")) == 1  # un solo arranque del gNB
    assert tres.estado()["mensaje"] == "UEs en marcha: ue1 ue2 ue3"


def test_iniciar_todos_los_ues_no_repite_los_que_ya_estaban(tres):
    gnb_nuevo(tres, "ue2")
    tres.lanzar("iniciar_ues")
    assert not any(o.startswith("tmux new-session -d -s nemotel-ue-ue2 ") for o in tres.ordenes)
    assert tres.ue_vivo("ue1") and tres.ue_vivo("ue3")


def test_parar_todos_los_ues_deja_el_gnb_y_el_core(tres):
    gnb_nuevo(tres, "ue1", "ue2", "ue3")
    r = tres.lanzar("parar_ues")
    assert r.returncode == 0 and not any(tres.ue_vivo(u) for u in ("ue1", "ue2", "ue3"))
    assert tres.hay("vivo_gnb") and tres.hay("core")
    assert tres.estado()["mensaje"] == "UEs detenidos"


def test_parar_el_gnb_para_antes_todos_los_ues(tres):
    gnb_nuevo(tres, "ue1", "ue2")
    tres.lanzar("parar_gnb")
    assert not tres.ue_vivo("ue1") and not tres.ue_vivo("ue2") and not tres.hay("vivo_gnb")
    assert max(tres.parada_ue("ue1"), tres.parada_ue("ue2")) < tres.indice("pkill -INT -x gnb")


def test_reiniciar_el_gnb_vuelve_a_lanzar_los_ues_que_estaban_en_marcha(tres):
    gnb_nuevo(tres, "ue1", "ue3")  # ue2 estaba parado
    r = tres.lanzar("reiniciar_gnb")
    assert r.returncode == 0 and tres.hay("vivo_gnb") and tres.ue_vivo("ue1") and tres.ue_vivo("ue3") and not tres.ue_vivo("ue2")
    assert tres.estado()["mensaje"] == "gNB reiniciado y los UEs vueltos a lanzar"


def test_iniciar_todo_con_varios_ues(tres):
    r = tres.lanzar("iniciar_todo")
    assert r.returncode == 0 and tres.hay("core") and all(tres.ue_vivo(u) for u in ("ue1", "ue2", "ue3"))
    assert tres.indice("docker compose") < tres.arranque("gnb") < tres.arranque_ue("ue1") < tres.arranque_ue("ue3")


def test_parar_todo_con_varios_ues_para_antes_todos_los_ues_luego_el_gnb_y_el_core(tres):
    gnb_nuevo(tres, "ue1", "ue2", "ue3")
    tres.lanzar("parar_todo")
    assert not tres.hay("core") and not tres.hay("vivo_gnb")
    assert max(tres.parada_ue(u) for u in ("ue1", "ue2", "ue3")) < tres.indice("pkill -INT -x gnb") < tres.indice("docker stop")


def test_un_ue_lanzado_a_mano_con_la_misma_configuracion_tambien_se_reconoce(tres):
    # (p. ej. arm-lab: «sudo srsue ~/arm/Config/ue_zmq.conf»): su línea de órdenes coincide
    gnb_nuevo(tres, "ue1")
    tres.lanzar("parar_ue", ue="ue1")
    assert not tres.ue_vivo("ue1")


def test_una_configuracion_sin_netns_se_ignora_con_un_aviso(tres):
    sin_ns = tres.lab / "Config" / "ue_zmq_otro.conf"
    sin_ns.write_text("[usim]\nimsi = 1\n", encoding="utf-8")
    tres.poner("core")
    r = tres.lanzar("iniciar_ue", ue="ue2")
    assert r.returncode == 0 and "ue_zmq_otro.conf no define «netns»" in r.stderr


def test_el_patron_de_configuraciones_se_puede_cambiar(e):
    otra = e.lab / "otros" / "mi_ue.conf"
    otra.parent.mkdir()
    otra.write_text("[gw]\nnetns = solo\nip_devname = tun_x\n", encoding="utf-8")
    e.confs["solo"] = otra
    e.poner("core")
    r = e.lanzar("iniciar_ue", ue="solo", NEMOTEL_UE_CONFIGS=str(e.lab / "otros" / "*.conf"))
    assert r.returncode == 0 and e.ue_vivo("solo")
    assert any("ip netns exec solo ip route replace default via 10.45.1.1 dev tun_x" in o for o in e.ordenes)


def test_sin_ninguna_configuracion_de_ue_se_explica(e):
    for ruta in (e.lab / "Config").glob("ue_zmq*.conf"):
        ruta.unlink()
    e.poner("core")
    r = e.lanzar("iniciar_ue")
    assert r.returncode == 1 and "No se encontró ninguna configuración de UE" in e.estado()["mensaje"]


def test_un_netns_con_caracteres_raros_se_ignora_entero_no_recortado(tres):
    raro = tres.lab / "Config" / "ue_zmq_raro.conf"
    raro.write_text("[gw]\nnetns = ue;rm\n", encoding="utf-8")
    tres.poner("core")
    r = tres.lanzar("iniciar_ue", ue="ue2")
    assert r.returncode == 0 and "«ue;rm» de" in r.stderr and "no es válido" in r.stderr
    r2 = tres.lanzar("iniciar_ue", ue="ue")  # ni siquiera existe una versión recortada
    assert r2.returncode == 1 and "No existe el UE «ue»" in tres.estado()["mensaje"]


# --- Secuencia de arranque (T24), evidencias y sesiones guardadas ------------------------------------------------

def _pasos(e) -> list[dict]:
    return [json.loads(l) for l in (e.run / "pasos.jsonl").read_text(encoding="utf-8").splitlines()]


def test_la_secuencia_apunta_cada_paso_con_su_hora_y_sus_evidencias(e):
    e.poner("core")
    assert e.lanzar("iniciar_ue").returncode == 0
    eventos = _pasos(e)
    inicios = [x for x in eventos if x["evento"] == "inicio"]
    textos = [x["texto"] for x in inicios]
    assert textos[:3] == ["Lanzando el gNB…", "Esperando «gNB started»…", "Esperando la asociación N2 (SCTP) con el AMF…"]
    assert any(t.startswith("Comprobando el túnel") for t in textos)
    # cada paso que empieza termina, con su hora, y en orden
    fines = {x["n"]: x for x in eventos if x["evento"] == "fin"}
    assert set(fines) == {x["n"] for x in inicios}
    # Las horas son de reloj de pared (`date`): se comprueba que estén, no su orden, porque el reloj de una
    # máquina virtual puede saltar hacia atrás (ha pasado en el flujo de GitHub). La duración nunca sale negativa.
    assert all(datetime.fromisoformat(x["ts"].replace("Z", "+00:00")) for x in eventos)
    # «gNB started» con su fichero y su número de línea, y la asociación N2 con la orden que la comprobó
    log = next(x for x in eventos if x["evento"] == "evidencia" and x["tipo"] == "log")
    assert log["ruta"].endswith("gnb_consola.log") and log["linea"] == 1 and "gNB started" in log["texto"]
    n2 = next(x for x in eventos if x["evento"] == "evidencia" and "38412" in x.get("orden", "") + x.get("texto", ""))
    assert n2["tipo"] == "orden" and "38412" in n2["texto"]


def test_el_numero_de_linea_cuenta_lo_que_ya_habia_en_el_log(e):
    e.poner("core")
    (e.logs / "gnb_consola.log").write_text("arranque anterior\n==== gNB started ===\notra línea\n", encoding="utf-8")
    e.lanzar("iniciar_gnb")
    log = next(x for x in _pasos(e) if x["evento"] == "evidencia" and x["tipo"] == "log")
    assert log["linea"] == 4  # la del arranque nuevo, no la del anterior


def test_la_accion_terminada_queda_en_el_historial_de_secuencias(e):
    e.poner("core")
    e.lanzar("iniciar_gnb")
    e.lanzar("parar_gnb")
    lineas = (e.logs / "nemotel_secuencias.jsonl").read_text(encoding="utf-8").splitlines()
    datos = [json.loads(l) for l in lineas]
    assert [d["accion"] for d in datos] == ["iniciar_gnb", "parar_gnb"]
    assert datos[0]["estado"] == "ok" and datos[0]["eventos"][0]["evento"] == "inicio"


def test_un_paso_que_falla_queda_en_error(e):
    e.poner("core")
    (e.lab / "Config" / "gnb_zmq.yaml").write_text("x: 1\n", encoding="utf-8")
    r = e.lanzar("iniciar_gnb", NEMOTEL_HOST_IP="10.99.0.1")  # el puente no existe en este equipo
    assert r.returncode == 1 and "10.99.0.1" in e.estado()["mensaje"]


def test_parar_el_gnb_guarda_la_sesion(e):
    import gzip

    e.poner("core")
    e.lanzar("iniciar_gnb")
    e.lanzar("parar_gnb")
    sesiones = list((e.logs / "old").iterdir())
    assert len(sesiones) == 1
    with gzip.open(sesiones[0] / "gnb_consola.log.gz", "rt") as f:
        assert "gNB started" in f.read()
    assert (sesiones[0] / "gnb_zmq.yaml").exists() and (sesiones[0] / "ue_zmq.conf").exists()


def test_sin_logs_no_se_guarda_una_sesion_vacia(e):
    e.poner("core", "vivo_gnb")
    e.lanzar("parar_gnb")
    assert not list((e.logs / "old").glob("*")) if (e.logs / "old").exists() else True


def test_las_ips_salen_de_nemotel_env(e, tmp_path):
    env = tmp_path / "nemotel.env"
    env.write_text("NEMOTEL_HOST_IP=10.88.0.1\n", encoding="utf-8")
    e.poner("core")
    r = e.lanzar("iniciar_gnb", NEMOTEL_ENV=str(env))
    assert r.returncode == 1 and "10.88.0.1" in e.estado()["mensaje"]
