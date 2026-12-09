"""Control del laboratorio desde el módulo: la secuencia del portal de Edison, el simulador de
ataques y las acciones sobre el UE (limitar, bloquear, liberar).

Todo esto tiene efecto real (arranca y para procesos, cambia rutas y colas), así que:
  - solo funciona con datos reales, NEMOTEL_SEGURIDAD_CONTROL=1 y el backend como root;
  - se ejecuta una acción cada vez, en segundo plano; el progreso se consulta con estado();
  - cada acción queda en el historial (auditoría), con su resultado.

Secuencia de Edison para que el UE se registre con ZMQ: el UE solo se engancha a un gNB recién
arrancado, así que iniciar el UE es «parar UE → parar gNB → iniciar gNB (esperar a "gNB started"
y a la asociación N2 con el AMF) → iniciar UE → esperar su IP → crear su ruta por defecto».

En este laboratorio hay un solo srsue, en el espacio de nombres ue1, así que las acciones solo
pueden aplicarse a ese UE:
  - limitar: cola tbf en tun_srsue (la subida del UE) a 1 Mb/s. Desaparece si el UE se reinicia;
  - bloquear: parar el UE y anotarlo como bloqueado, para que no se pueda volver a iniciar;
  - liberar: quitar el bloqueo (y volver a iniciar el UE) o quitar el límite.

`sh` y `lanzar_proceso` se pueden sustituir en las pruebas, así que nada de esto necesita el
laboratorio para probarse.
"""

import os
import re
import subprocess
import threading
import time
from pathlib import Path

from .ajustes import AjustesSeguridad
from .historial import Historial
from .schemas import AccionLab, Direccion, EstadoControl, Protocolo


class NoPermitido(Exception):
    """El control está desactivado (datos de ejemplo, falta NEMOTEL_SEGURIDAD_CONTROL=1 o root)."""


class Ocupado(Exception):
    """Ya hay una acción en curso."""


class NoPosible(Exception):
    """La acción no se puede hacer ahora (p. ej. el UE no está conectado)."""


def sh_real(comando: str, timeout: float = 120) -> tuple[int, str]:
    try:
        r = subprocess.run(comando, shell=True, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).strip()
    except subprocess.TimeoutExpired:
        return 1, "tiempo agotado"


def lanzar_real(comando: str, log_path) -> subprocess.Popen:
    """Lanza un proceso en su propia sesión, con la salida al fichero de consola y la entrada abierta
    (el gNB lee órdenes por la entrada estándar; se deja abierta mientras viva el backend)."""
    Path(log_path).parent.mkdir(parents=True, exist_ok=True)
    log = open(log_path, "a", buffering=1)
    return subprocess.Popen(
        f"exec stdbuf -oL -eL {comando}",
        shell=True,
        stdin=subprocess.PIPE,
        stdout=log,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )


def _nombre_proceso(ejecutable: str) -> str:
    """Nombre con el que lo lista pgrep -x (Linux lo corta a 15 caracteres)."""
    return Path(ejecutable).name[:15]


class Laboratorio:
    def __init__(
        self,
        ajustes: AjustesSeguridad,
        historial: Historial,
        datos_reales: bool,
        sh=sh_real,
        lanzar_proceso=lanzar_real,
        dormir=time.sleep,
        es_root=lambda: os.geteuid() == 0,
        en_segundo_plano: bool = True,
    ):
        self._a = ajustes
        self._historial = historial
        self._reales = datos_reales
        self._sh = sh
        self._lanzar = lanzar_proceso
        self._dormir = dormir
        self._es_root = es_root
        self._fondo = en_segundo_plano
        self._gnb = _nombre_proceso(ajustes.gnb_bin)
        self._ue = _nombre_proceso(ajustes.ue_bin)
        self._ocupado = threading.Lock()
        self._accion: str | None = None
        self._mensaje: str | None = None
        self._procesos: dict[str, subprocess.Popen] = {}
        self._gnb_usado = False  # con ZMQ, un gNB al que ya se conectó un UE debe reiniciarse
        self._simulador_activo = False
        self._simulador_mensaje: str | None = None

    # --- permisos y estado ------------------------------------------------------------------

    def motivo_desactivado(self) -> str | None:
        if not self._reales:
            return "Con datos de ejemplo no se controla el laboratorio: arranca el backend con NEMOTEL_SOURCE=real."
        if not self._a.control:
            return "El control del laboratorio está desactivado: arranca el backend con NEMOTEL_SEGURIDAD_CONTROL=1."
        if not self._es_root():
            return "El control del laboratorio necesita el backend con sudo (gnb, srsue, ip netns y docker lo exigen)."
        return None

    @property
    def habilitado(self) -> bool:
        return self.motivo_desactivado() is None

    def _vivo(self, proceso: str) -> bool:
        return self._sh(f"pgrep -x {proceso}", 10)[0] == 0

    def _core_ok(self) -> bool | None:
        rc, salida = self._sh(f"docker inspect -f '{{{{.State.Running}}}}' {self._a.core_contenedor}", 15)
        if rc == 0:
            return salida.strip() == "true"
        return False if "No such" in salida else None  # None: no se pudo preguntar a docker

    def _n2_ok(self) -> bool:
        return "38412" in self._sh("ss -Sn", 10)[1]

    def _ue_ip(self) -> str | None:
        _rc, salida = self._sh(f"ip netns exec {self._a.netns} ip -4 -o addr show tun_srsue", 10)
        m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", salida)
        return m.group(1) if m else None

    def limitado(self) -> bool:
        """¿Tiene el UE del laboratorio la subida limitada? Se mira en la propia interfaz."""
        if not self._es_root():
            return False
        _rc, salida = self._sh(f"ip netns exec {self._a.netns} tc qdisc show dev tun_srsue", 10)
        return " tbf " in f" {salida} "

    def estado(self) -> EstadoControl:
        motivo = self.motivo_desactivado()
        if not self._reales:
            # Con datos de ejemplo no se consulta nada del equipo
            return EstadoControl(habilitado=False, motivo=motivo)
        gnb, ue = self._vivo(self._gnb), self._vivo(self._ue)
        return EstadoControl(
            habilitado=motivo is None,
            motivo=motivo,
            ocupado=self._ocupado.locked(),
            accion_en_curso=self._accion,
            mensaje=self._mensaje,
            core=self._core_ok(),
            gnb=gnb,
            n2=self._n2_ok() if gnb else False,
            ue=ue,
            ue_ip=self._ue_ip() if ue and self._es_root() else None,
            simulador_activo=self._simulador_activo,
            simulador_mensaje=self._simulador_mensaje,
        )

    # --- ejecución de una acción, una cada vez ------------------------------------------------

    def _ejecutar(self, nombre: str, ue: str | None, trabajo) -> str:
        """Comprueba permisos, toma el turno y ejecuta `trabajo` (en segundo plano si toca)."""
        motivo = self.motivo_desactivado()
        if motivo:
            raise NoPermitido(motivo)
        if not self._ocupado.acquire(blocking=False):
            raise Ocupado(f"Hay otra acción en curso ({self._accion}); espera a que termine.")
        self._accion = nombre
        self._mensaje = f"{nombre}: en curso…"

        def correr():
            try:
                try:
                    resultado, estado = trabajo(), "ok"
                except Exception as error:  # se registra y se muestra; nunca tumba el backend
                    resultado, estado = f"error: {error}", "error"
                self._mensaje = f"{nombre}: {resultado}"
                self._historial.evento("accion" if ue else "control", self._mensaje, ue=ue, resultado=estado)
            finally:
                self._accion = None
                self._ocupado.release()

        if self._fondo:
            threading.Thread(target=correr, name=f"lab-{nombre}", daemon=True).start()
            return f"{nombre}: en curso"
        correr()
        return self._mensaje

    # --- piezas de la secuencia --------------------------------------------------------------

    def _paso(self, texto: str) -> None:
        self._mensaje = f"{self._accion}: {texto}"

    def _comprobar(self, comando: str, timeout: float = 120) -> str:
        rc, salida = self._sh(comando, timeout)
        if rc != 0:
            raise RuntimeError(f"falló «{comando}»: {salida[-200:]}")
        return salida

    def _parar(self, proceso: str) -> None:
        """Como pulsar Ctrl+C; si no termina en 10 s, se fuerza. Nunca Ctrl+Z."""
        if not self._vivo(proceso):
            return
        self._sh(f"pkill -INT -x {proceso}", 10)
        for _ in range(20):
            if not self._vivo(proceso):
                break
            self._dormir(0.5)
        else:
            self._sh(f"pkill -KILL -x {proceso}", 10)
        self._dormir(1)  # deja libres los puertos ZMQ

    def _ruta_ues(self) -> None:
        self._comprobar(f"ip route replace {self._a.ue_subred} via {self._a.core_ip}")

    def _netns(self) -> None:
        self._comprobar(f"ip netns list | grep -qw {self._a.netns} || ip netns add {self._a.netns}")

    def _consola(self, clave: str) -> Path:
        return self._a.logs / f"{clave}_consola.log"

    def _iniciar_gnb(self) -> None:
        if self._core_ok() is not True:
            raise RuntimeError("el core no está en marcha: inícialo primero")
        # Si el gNB publica sus métricas en el puente de Grafana (172.19.1.1), ese puente debe existir
        try:
            config = self._a.gnb_config.read_text(encoding="utf-8", errors="replace")
        except OSError as error:
            raise RuntimeError(f"no se puede leer {self._a.gnb_config}: {error}") from error
        if "172.19.1.1" in config and self._sh("ip -4 -o addr show | grep -qw 172.19.1.1", 10)[0] != 0:
            raise RuntimeError(
                "falta la red de métricas 172.19.1.1: levanta Grafana como en la guía del laboratorio y vuelve a intentarlo"
            )
        self._paso("iniciando el gNB…")
        consola = self._consola("gnb")
        inicio = consola.stat().st_size if consola.exists() else 0
        self._procesos["gnb"] = self._lanzar(f"{self._a.gnb_bin} -c {self._a.gnb_config}", consola)
        self._gnb_usado = False
        for _ in range(90):  # espera a "gNB started" y a la asociación N2 con el AMF
            if self._arrancado(consola, inicio) and self._n2_ok():
                self._dormir(2)
                return
            if not self._vivo(self._gnb):
                raise RuntimeError(f"el gNB se cerró al arrancar (revisa {consola})")
            self._dormir(1)
        raise RuntimeError("el gNB no conectó con el AMF en 90 s")

    @staticmethod
    def _arrancado(consola: Path, desde: int) -> bool:
        try:
            with open(consola, "rb") as f:
                f.seek(desde)
                return b"gNB started" in f.read()
        except OSError:
            return False

    def _parar_gnb(self) -> None:
        if self._vivo(self._ue):
            self._paso("parando el UE…")
            self._parar(self._ue)
        self._paso("parando el gNB…")
        self._parar(self._gnb)

    def _gnb_propio(self) -> bool:
        proceso = self._procesos.get("gnb")
        return proceso is not None and proceso.poll() is None

    def _imsi_lab(self) -> str | None:
        from .collectors.registros_ue import imsi_de_config

        return imsi_de_config(self._a.ue_config)

    def _iniciar_ue(self) -> str:
        imsi = self._imsi_lab()
        if self._historial.esta_bloqueado(imsi):
            raise RuntimeError(f"el UE {imsi} está bloqueado: libéralo antes de iniciarlo")
        if self._vivo(self._ue):
            self._paso("parando el UE…")
            self._parar(self._ue)
        # Con ZMQ el UE solo se registra contra un gNB recién arrancado: si no lo es, se reinicia
        if not self._vivo(self._gnb) or not self._gnb_propio() or self._gnb_usado or not self._n2_ok():
            self._parar_gnb()
            self._iniciar_gnb()
        self._netns()
        self._ruta_ues()
        self._paso("iniciando el UE…")
        self._procesos["ue"] = self._lanzar(f"{self._a.ue_bin} {self._a.ue_config}", self._consola("ue"))
        self._gnb_usado = True
        for _ in range(90):  # espera la IP del UE y crea su ruta por defecto
            ip = self._ue_ip()
            if ip:
                self._comprobar(
                    f"ip netns exec {self._a.netns} ip route replace default via {self._a.ue_gateway} dev tun_srsue"
                )
                return f"UE registrado con IP {ip} y ruta por defecto creada"
            if not self._vivo(self._ue):
                raise RuntimeError(f"el UE se cerró (revisa {self._a.ue_log})")
            self._dormir(1)
        raise RuntimeError("el UE no obtuvo IP en 90 s")

    # --- acciones de control -----------------------------------------------------------------

    def controlar(self, accion: AccionLab) -> str:
        a = self._a

        def trabajo() -> str:
            if accion is AccionLab.preparar_red:
                self._ruta_ues()
                self._netns()
                return f"ruta a {a.ue_subred} vía {a.core_ip} y espacio de nombres {a.netns} listos"
            if accion is AccionLab.iniciar_core:
                self._comprobar(f"cd {a.ocudu_docker} && docker compose up -d 5gc", 300)
                return "core iniciado"
            if accion is AccionLab.parar_core:
                self._comprobar(f"docker stop {a.core_contenedor}", 120)
                return "core detenido"
            if accion is AccionLab.iniciar_gnb:
                if self._vivo(self._gnb):
                    return "el gNB ya estaba en marcha"
                self._iniciar_gnb()
                return "gNB iniciado y conectado al AMF"
            if accion is AccionLab.parar_gnb:
                self._parar_gnb()
                return "gNB detenido (y el UE, si estaba en marcha)"
            if accion is AccionLab.reiniciar_gnb:
                con_ue = self._vivo(self._ue)
                self._parar_gnb()
                self._iniciar_gnb()
                return self._iniciar_ue() if con_ue else "gNB reiniciado"
            if accion in (AccionLab.iniciar_ue, AccionLab.reiniciar_ue):
                return self._iniciar_ue()
            if accion is AccionLab.parar_ue:
                self._parar(self._ue)
                return "UE detenido"
            raise RuntimeError(f"acción desconocida: {accion}")

        return self._ejecutar(accion.value, None, trabajo)

    # --- acciones sobre el UE: limitar, bloquear y liberar ------------------------------------

    def _exigir_permiso(self) -> None:
        motivo = self.motivo_desactivado()
        if motivo:
            raise NoPermitido(motivo)

    def _exigir_ue_lab(self, imsi: str | None) -> None:
        if not imsi or imsi != self._imsi_lab():
            raise NoPosible("solo se puede actuar sobre el UE del laboratorio (el de ue_zmq.conf)")

    def limitar(self, ue_id: str, imsi: str | None) -> str:
        self._exigir_permiso()
        self._exigir_ue_lab(imsi)
        if not self._vivo(self._ue):
            raise NoPosible("el UE no está en marcha")
        a = self._a

        def trabajo() -> str:
            self._comprobar(
                f"ip netns exec {a.netns} tc qdisc replace dev tun_srsue root tbf rate {a.limite_ul} burst 32kbit latency 400ms"
            )
            return f"subida del UE {imsi} limitada a {a.limite_ul.replace('mbit', ' Mb/s')}"

        return self._ejecutar("limitar", ue_id, trabajo)

    def bloquear(self, ue_id: str, imsi: str | None, rnti: str | None, motivo: str) -> str:
        """Bloquear es parar el UE y anotarlo, para que no se pueda volver a iniciar hasta liberarlo."""
        self._exigir_permiso()
        self._exigir_ue_lab(imsi)

        def trabajo() -> str:
            self._paso("parando el UE…")
            self._parar(self._ue)
            self._historial.bloquear(imsi, rnti, motivo)
            return f"UE {imsi} bloqueado ({motivo})"

        return self._ejecutar("bloquear", ue_id, trabajo)

    def liberar(self, ue_id: str, imsi: str | None) -> str:
        """Quita el bloqueo (y vuelve a iniciar el UE del laboratorio) o, si no está bloqueado, el límite."""
        self._exigir_permiso()
        bloqueado = self._historial.esta_bloqueado(imsi)
        if not bloqueado:
            self._exigir_ue_lab(imsi)
            if not self.limitado():
                raise NoPosible("ese UE no está bloqueado ni limitado")

        def trabajo() -> str:
            if not bloqueado:
                self._comprobar(f"ip netns exec {self._a.netns} tc qdisc del dev tun_srsue root")
                return f"límite de subida del UE {imsi} quitado"
            self._historial.liberar(imsi)
            if imsi != self._imsi_lab():
                return f"UE {imsi} liberado"
            return f"UE {imsi} liberado; {self._iniciar_ue()}"

        return self._ejecutar("liberar", ue_id, trabajo)

    # --- simulador de ataques (el generador de tráfico de Edison) ----------------------------

    def simular(self, direccion: Direccion, protocolo: Protocolo, mbps: int, segundos: int) -> str:
        """Lanza tráfico iperf3 entre el UE y el equipo: una inundación de subida en UDP es el
        ataque de prueba que debe detectar la regla «exceso de subida»."""
        self._exigir_permiso()
        if not 1 <= mbps <= 100 or not 5 <= segundos <= 300:
            raise NoPosible("el caudal debe estar entre 1 y 100 Mb/s y la duración entre 5 y 300 s")
        if self._simulador_activo:
            raise Ocupado("ya hay una simulación en curso")
        if not self._vivo(self._ue) or not self._ue_ip():
            raise NoPosible("el UE no está conectado: inícialo primero")

        a = self._a
        cliente = (
            f"ip netns exec {a.netns} iperf3 -c {a.host_ip} -p {a.puerto_iperf} -t {segundos}"
            + (f" -u -b {mbps}M" if protocolo is Protocolo.udp else "")
            + (" -R" if direccion is Direccion.bajada else "")
        )
        descripcion = f"{protocolo.value.upper()} de {direccion.value} a {mbps} Mb/s durante {segundos} s"
        if protocolo is Protocolo.tcp:
            descripcion = f"TCP de {direccion.value} (lo que dé la celda) durante {segundos} s"
        self._simulador_activo = True
        self._simulador_mensaje = f"Simulando {descripcion}…"
        self._historial.evento("simulador", f"Inicio: {descripcion}", resultado="info")

        def correr():
            servidor = None
            try:
                self._ruta_ues()  # el equipo responde al UE por el core
                servidor = self._lanzar(f"iperf3 -s -1 -p {a.puerto_iperf}", a.logs / "iperf3_servidor.log")
                self._dormir(1)
                rc, salida = self._sh(cliente, segundos + 30)
                linea = next((l for l in salida.splitlines() if "receiver" in l), "")
                caudal = re.search(r"([\d.]+ [KMG]?bits/sec)", linea)
                perdida = re.search(r"\((\d+(?:\.\d+)?%)\)", linea)
                if rc == 0:
                    mensaje = "Simulación terminada: " + (caudal.group(1) if caudal else "sin resultado")
                    mensaje += f", pérdida {perdida.group(1)}" if perdida else ""
                    resultado = "ok"
                else:
                    mensaje, resultado = f"Simulación interrumpida: {salida[-150:]}", "error"
            except Exception as error:
                mensaje, resultado = f"Simulación fallida: {error}", "error"
            finally:
                if servidor is not None and servidor.poll() is None:
                    servidor.kill()
            try:
                self._simulador_mensaje = mensaje
                self._historial.evento("simulador", mensaje, resultado=resultado)
            finally:
                self._simulador_activo = False

        if self._fondo:
            threading.Thread(target=correr, name="lab-simulador", daemon=True).start()
        else:
            correr()
        return f"Simulando {descripcion}"

    def parar_simulacion(self) -> str:
        self._exigir_permiso()
        # Solo los iperf3 de este módulo (llevan su puerto). «[i]perf3» evita que pkill se
        # reconozca en la línea de órdenes de su propio shell.
        self._sh(f"pkill -f '[i]perf3 .*-p {self._a.puerto_iperf}'", 10)
        self._historial.evento("simulador", "Simulación detenida por el operador", resultado="info")
        return "Simulación detenida"
