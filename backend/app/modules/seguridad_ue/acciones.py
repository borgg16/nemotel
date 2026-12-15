"""Acciones de Seguridad UE con efecto real: limitar, bloquear y liberar el UE del laboratorio, y el simulador
de ataques (el generador de tráfico del portal de Edison).

Arrancar y parar el laboratorio NO es de este módulo: lo hace el módulo Laboratorio con `scripts/lab.sh`, que
apunta su secuencia y su auditoría. Cuando una acción tiene que parar o volver a iniciar el UE (bloquear,
liberar), llama a ese mismo script, así que solo hay una forma de arrancar el UE y queda en el mismo sitio.

Nada de esto necesita que el portal tenga sudo: si no lo tiene, cada acción abre una terminal que pide la
contraseña, como hace el módulo Laboratorio: scripts/lab.sh para el UE (lab_terminal.py) y scripts/simular.sh
para el simulador (simulador_terminal.py). Si el portal corre con sudo y NEMOTEL_SEGURIDAD_CONTROL=1, se
ejecutan directamente.

Todo esto tiene efecto real (para procesos, cambia colas y rutas), así que:
  - solo funciona con datos reales, y con la contraseña de sudo o el portal ya con sudo y el control activado;
  - se ejecuta una acción cada vez, en segundo plano; el progreso se consulta con estado();
  - cada acción queda en el historial (auditoría) con su resultado y, como evidencias, cada orden
    que se ejecutó y lo que respondió, más las evidencias de lo que la motivó (los factores del UE).

En este laboratorio hay un solo srsue, en el espacio de nombres NEMOTEL_UE_NETNS (ue1):
  - limitar: cola tbf en tun_srsue (la subida del UE) a 1 Mb/s. Desaparece si el UE se reinicia;
  - bloquear: parar el UE (lab.sh parar_ue) y anotarlo como bloqueado;
  - liberar: quitar el bloqueo y volver a iniciar el UE (lab.sh iniciar_ue), o quitar el límite.

`sh` y `lanzar_proceso` se pueden sustituir en las pruebas: nada de esto necesita el laboratorio para probarse.
"""

import os
import re
import shlex
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from ...core.evidencia import Evidencia
from .ajustes import AjustesSeguridad
from .historial import Historial
from .lab_terminal import LabTerminal
from .schemas import Direccion, EstadoControl, Protocolo
from .simulador_terminal import PENDIENTES, SimuladorTerminal


class NoPermitido(Exception):
    """No se puede actuar (datos de ejemplo, sin terminal, o con sudo pero sin NEMOTEL_SEGURIDAD_CONTROL=1)."""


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
    """Lanza un proceso en su propia sesión con la salida a un fichero (el servidor de iperf3)."""
    Path(log_path).parent.mkdir(parents=True, exist_ok=True)
    log = open(log_path, "a", buffering=1)
    return subprocess.Popen(
        f"exec stdbuf -oL -eL {comando}", shell=True, stdin=subprocess.DEVNULL, stdout=log,
        stderr=subprocess.STDOUT, text=True, start_new_session=True,
    )


def script_lab() -> Path:
    """scripts/lab.sh del repositorio (el del módulo Laboratorio)."""
    return Path(__file__).resolve().parents[4] / "scripts" / "lab.sh"


def _nombre_proceso(ejecutable: str) -> str:
    """Nombre con el que lo lista pgrep -x (Linux lo corta a 15 caracteres)."""
    return Path(ejecutable).name[:15]


class Acciones:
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
        lab_sh: Path | None = None,
        terminal: SimuladorTerminal | None = None,
        lab_terminal: LabTerminal | None = None,
    ):
        self._a = ajustes
        self._historial = historial
        self._reales = datos_reales
        self._sh = sh
        self._lanzar = lanzar_proceso
        self._dormir = dormir
        self._es_root = es_root
        self._fondo = en_segundo_plano
        self._lab_sh = lab_sh or script_lab()
        self._gnb = _nombre_proceso(ajustes.gnb_bin)
        self._ue = _nombre_proceso(ajustes.ue_bin)
        self._ocupado = threading.Lock()
        self._accion: str | None = None
        self._mensaje: str | None = None
        self._ordenes: list[Evidencia] = []  # las órdenes de la acción en curso (sus evidencias)
        self._simulador_activo = False
        self._simulador_mensaje: str | None = None
        self._terminal = terminal or SimuladorTerminal()
        self._lab_terminal = lab_terminal or LabTerminal()

    # --- permisos y estado (solo lectura) --------------------------------------------------------

    def motivo_desactivado(self) -> str | None:
        if not self._reales:
            return "Estás viendo datos de ejemplo, así que no se actúa sobre ningún UE. Para usar el laboratorio real, arranca el portal con scripts/arrancar.sh (sin --mock)."
        if self._con_terminal:  # quien autoriza es la contraseña que se escribe en la terminal
            return self._lab_terminal.motivo()
        if not self._a.control:
            return "El portal corre con sudo, pero sin el control activado. Ciérralo (Ctrl+C) y arráncalo sin sudo: scripts/arrancar.sh (la contraseña se pide al actuar)."
        return None

    @property
    def habilitado(self) -> bool:
        return self.motivo_desactivado() is None

    @property
    def _con_terminal(self) -> bool:
        """¿La contraseña se pide en una terminal? Sí, salvo que el portal ya tenga sudo."""
        return self._reales and not self._es_root()

    def motivo_simulador(self) -> str | None:
        """Por qué no se puede simular, o None si se puede."""
        return self._terminal.motivo() if self._con_terminal else self.motivo_desactivado()

    def _estado_simulador(self) -> dict:
        motivo = self.motivo_simulador()
        comun = {"simulador_habilitado": motivo is None, "simulador_motivo": motivo,
                 "simulador_terminal": self._con_terminal}
        if self._con_terminal:
            datos = self._terminal.estado()
            fase = datos.get("estado")
            return {**comun, "simulador_activo": fase in PENDIENTES, "simulador_fase": fase,
                    "simulador_mensaje": datos.get("mensaje")}
        return {**comun, "simulador_activo": self._simulador_activo,
                "simulador_fase": "en_curso" if self._simulador_activo else None,
                "simulador_mensaje": self._simulador_mensaje}

    def _vivo(self, proceso: str) -> bool:
        return self._sh(f"pgrep -x {proceso}", 10)[0] == 0

    def _core_ok(self) -> bool | None:
        rc, salida = self._sh(f"docker inspect -f '{{{{.State.Running}}}}' {self._a.core_contenedor}", 15)
        if rc == 0:
            return salida.strip() == "true"
        return False if "No such" in salida else None  # None: no se pudo preguntar a docker

    def _ue_ip(self) -> str | None:
        _rc, salida = self._sh(f"ip netns exec {self._a.netns} ip -4 -o addr show tun_srsue", 10)
        m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", salida)
        return m.group(1) if m else None

    def limitado(self) -> bool:
        """¿Tiene el UE del laboratorio la subida limitada? Con sudo se mira en la propia interfaz."""
        if not self._es_root():
            return self._lab_terminal.limitado(self._a.netns, lambda: self._sh(f"pgrep -x {self._ue}", 10)[1].split())
        _rc, salida = self._sh(f"ip netns exec {self._a.netns} tc qdisc show dev tun_srsue", 10)
        return " tbf " in f" {salida} "

    def estado(self) -> EstadoControl:
        motivo = self.motivo_desactivado()
        if not self._reales:
            return EstadoControl(habilitado=False, motivo=motivo, simulador_motivo=motivo)
        gnb, ue = self._vivo(self._gnb), self._vivo(self._ue)
        return EstadoControl(
            habilitado=motivo is None,
            motivo=motivo,
            terminal=self._con_terminal,
            ocupado=self._ocupado.locked(),
            accion_en_curso=self._accion,
            mensaje=self._mensaje,
            core=self._core_ok(),
            gnb=gnb,
            n2="38412" in self._sh("ss -Sn", 10)[1] if gnb else False,
            ue=ue,
            ue_ip=self._ue_ip() if ue and self._es_root() else None,
            **self._estado_simulador(),
            limitado=self.limitado() if ue else False,
        )

    # --- ejecución: una acción cada vez, con cada orden como evidencia ----------------------------

    def _orden(self, comando: str, timeout: float = 120, nota: str | None = None) -> tuple[int, str]:
        rc, salida = self._sh(comando, timeout)
        self._ordenes.append(Evidencia.de_orden(comando, salida, ts=datetime.now(timezone.utc),
                                                nota=f"{nota + ' · ' if nota else ''}código {rc}"))
        return rc, salida

    def _comprobar(self, comando: str, timeout: float = 120, nota: str | None = None) -> str:
        rc, salida = self._orden(comando, timeout, nota)
        if rc != 0:
            raise RuntimeError(f"falló «{comando}»: {salida[-200:]}")
        return salida

    def _lab(self, accion: str, nota: str) -> str:
        """scripts/lab.sh <acción> <ue>, que deja su secuencia y su auditoría. Como root, sudo no pide
        contraseña; sin sudo en el portal, se abre en una terminal y se espera a que termine."""
        if self._con_terminal:
            def avisar(mensaje: str) -> None:
                self._mensaje = f"{self._accion}: {mensaje}"

            bien, mensaje, evidencias = self._lab_terminal.ejecutar(accion, self._a.netns, avisar, self._dormir)
            self._ordenes.extend(evidencias)
            if not bien:
                raise RuntimeError(mensaje)
            return mensaje
        return self._comprobar(f"{shlex.quote(str(self._lab_sh))} {accion} {shlex.quote(self._a.netns)} < /dev/null",
                               300, nota)

    def _ejecutar(self, nombre: str, ue: str | None, trabajo, motivos: list[Evidencia] | None = None) -> str:
        """Comprueba permisos, toma el turno y ejecuta `trabajo` (en segundo plano si toca). El evento del
        historial lleva como evidencias lo que la motivó y cada orden ejecutada con su salida."""
        motivo = self.motivo_desactivado()
        if motivo:
            raise NoPermitido(motivo)
        if not self._ocupado.acquire(blocking=False):
            raise Ocupado(f"Hay otra acción en curso ({self._accion}); espera a que termine.")
        if self._con_terminal and self._lab_terminal.ocupado():
            self._ocupado.release()
            raise Ocupado("Hay una acción del laboratorio en curso; espera a que termine.")
        self._accion = nombre
        self._mensaje = f"{nombre}: {'abriendo la terminal…' if self._con_terminal else 'en curso…'}"
        self._ordenes = []

        def correr():
            try:
                try:
                    resultado, estado = trabajo(), "ok"
                except Exception as error:  # se registra y se muestra; nunca tumba el backend
                    resultado, estado = f"error: {error}", "error"
                self._mensaje = f"{nombre}: {resultado}"
                self._historial.evento("accion", self._mensaje, ue=ue, resultado=estado,
                                       evidencias=[*(motivos or []), *self._ordenes])
            finally:
                self._accion = None
                self._ocupado.release()

        if self._fondo:
            threading.Thread(target=correr, name=f"seguridad-{nombre}", daemon=True).start()
            if self._con_terminal:
                return "Se abre una terminal en el equipo: introduce tu contraseña de sudo para continuar."
            return f"{nombre}: en curso"
        correr()
        return self._mensaje

    # --- acciones sobre el UE: limitar, bloquear y liberar ------------------------------------------

    def _exigir_permiso(self) -> None:
        motivo = self.motivo_desactivado()
        if motivo:
            raise NoPermitido(motivo)

    def _imsi_lab(self) -> str | None:
        from .collectors.registros_ue import imsi_de_config

        return imsi_de_config(self._a.ue_config)

    def _exigir_ue_lab(self, imsi: str | None) -> None:
        if not imsi or imsi != self._imsi_lab():
            raise NoPosible("solo se puede actuar sobre el UE del laboratorio (el de su configuración de srsue)")

    def limitar(self, ue_id: str, imsi: str | None, motivos: list[Evidencia] | None = None) -> str:
        self._exigir_permiso()
        self._exigir_ue_lab(imsi)
        if not self._vivo(self._ue):
            raise NoPosible("el UE no está en marcha")
        a = self._a

        def trabajo() -> str:
            if self._con_terminal:
                self._lab("limitar_ue", "limitar la subida con scripts/lab.sh")
                return f"subida del UE {imsi} limitada a {a.limite_ul.replace('mbit', ' Mb/s')}"
            self._comprobar(
                f"ip netns exec {a.netns} tc qdisc replace dev tun_srsue root tbf rate {a.limite_ul} burst 32kbit latency 400ms",
                nota="cola tbf en la subida del UE",
            )
            self._orden(f"ip netns exec {a.netns} tc qdisc show dev tun_srsue", 10, "la cola queda puesta")
            return f"subida del UE {imsi} limitada a {a.limite_ul.replace('mbit', ' Mb/s')}"

        return self._ejecutar("limitar", ue_id, trabajo, motivos)

    def bloquear(self, ue_id: str, imsi: str | None, rnti: str | None, motivo: str,
                 motivos: list[Evidencia] | None = None) -> str:
        """Bloquear es parar el UE (scripts/lab.sh parar_ue) y anotarlo, para que siga marcado hasta liberarlo."""
        self._exigir_permiso()
        self._exigir_ue_lab(imsi)

        def trabajo() -> str:
            if not self._con_terminal:
                self._mensaje = "bloquear: parando el UE…"
            self._lab("parar_ue", "parar el UE con scripts/lab.sh")
            self._historial.bloquear(imsi, rnti, motivo)
            return f"UE {imsi} bloqueado ({motivo})"

        return self._ejecutar("bloquear", ue_id, trabajo, motivos)

    def liberar(self, ue_id: str, imsi: str | None, motivos: list[Evidencia] | None = None) -> str:
        """Quita el bloqueo (y vuelve a iniciar el UE del laboratorio) o, si no está bloqueado, el límite."""
        self._exigir_permiso()
        bloqueado = self._historial.esta_bloqueado(imsi)
        if not bloqueado:
            self._exigir_ue_lab(imsi)
            if not self.limitado():
                raise NoPosible("ese UE no está bloqueado ni limitado")

        def trabajo() -> str:
            if not bloqueado and self._con_terminal:
                self._lab("quitar_limite_ue", "quitar el límite con scripts/lab.sh")
                return f"límite de subida del UE {imsi} quitado"
            if not bloqueado:
                self._comprobar(f"ip netns exec {self._a.netns} tc qdisc del dev tun_srsue root", nota="quitar la cola tbf")
                return f"límite de subida del UE {imsi} quitado"
            if imsi != self._imsi_lab():
                self._historial.liberar(imsi)
                return f"UE {imsi} liberado"
            if not self._con_terminal:
                self._mensaje = "liberar: iniciando el UE (reinicia el gNB si hace falta)…"
            self._lab("iniciar_ue", "volver a iniciar el UE con scripts/lab.sh (su secuencia queda en Laboratorio)")
            self._historial.liberar(imsi)  # después: si se cancela la contraseña, sigue bloqueado
            return f"UE {imsi} liberado y vuelto a iniciar"

        return self._ejecutar("liberar", ue_id, trabajo, motivos)

    # --- simulador de ataques (el generador de tráfico de Edison) ------------------------------------

    def simular(self, direccion: Direccion, protocolo: Protocolo, mbps: int, segundos: int) -> str:
        """Lanza tráfico iperf3 entre el UE y el equipo: una inundación de subida en UDP es el ataque de prueba
        que debe detectar la regla «exceso de subida»."""
        motivo = self.motivo_simulador()
        if motivo:
            raise NoPermitido(motivo)
        if not 1 <= mbps <= 100 or not 5 <= segundos <= 300:
            raise NoPosible("el caudal debe estar entre 1 y 100 Mb/s y la duración entre 5 y 300 s")
        if self._con_terminal:
            return self._simular_en_terminal(direccion, protocolo, mbps, segundos)
        if self._simulador_activo:
            raise Ocupado("ya hay una simulación en curso")
        if not self._vivo(self._ue) or not self._ue_ip():
            raise NoPosible("el UE no está conectado: inícialo primero (Salud → Control del laboratorio)")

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
        self._historial.evento("simulador", f"Inicio: {descripcion}", resultado="info",
                               evidencias=[Evidencia.de_orden(cliente, "(en curso)", ts=datetime.now(timezone.utc),
                                                              nota="cliente iperf3 en el espacio de red del UE")])

        def correr():
            servidor = None
            try:
                self._sh(f"ip route replace {a.ue_subred} via {a.core_ip}", 120)  # el equipo responde al UE por el core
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
                evidencias = [Evidencia.de_orden(cliente, salida, ts=datetime.now(timezone.utc), nota=f"resultado de iperf3 · código {rc}")]
            except Exception as error:
                mensaje, resultado, evidencias = f"Simulación fallida: {error}", "error", []
            finally:
                if servidor is not None and servidor.poll() is None:
                    servidor.kill()
            try:
                self._simulador_mensaje = mensaje
                self._historial.evento("simulador", mensaje, resultado=resultado, evidencias=evidencias)
            finally:
                self._simulador_activo = False

        if self._fondo:
            threading.Thread(target=correr, name="seguridad-simulador", daemon=True).start()
        else:
            correr()
        return f"Simulando {descripcion}"

    def _simular_en_terminal(self, direccion: Direccion, protocolo: Protocolo, mbps: int, segundos: int) -> str:
        """Abre la terminal con scripts/simular.sh y sigue su progreso para apuntarlo en el historial. Que el UE
        tenga IP lo comprueba el script: mirar en su espacio de red exige sudo."""
        if not self._vivo(self._ue):
            raise NoPosible("el UE no está conectado: inícialo primero (Salud → Control del laboratorio)")
        resultado = self._terminal.lanzar([direccion.value, protocolo.value, str(mbps), str(segundos), self._a.netns])
        if resultado is None:
            raise Ocupado("ya hay una simulación en curso")
        if not resultado.ok:
            raise NoPosible(resultado.mensaje)

        def evidencia(datos: dict, salida: str, nota: str) -> list[Evidencia]:
            if not datos.get("orden"):
                return []
            return [Evidencia.de_orden(datos["orden"], salida, ts=datetime.now(timezone.utc), nota=nota)]

        def seguir():
            empezada = False
            while True:
                datos = self._terminal.estado()
                fase = datos.get("estado")
                if fase == "en_curso" and not empezada:
                    empezada = True
                    self._historial.evento("simulador", f"Inicio: {datos.get('descripcion', '')}", resultado="info",
                                           evidencias=evidencia(datos, "(en curso)", "cliente iperf3 en el espacio de red del UE"))
                if fase not in PENDIENTES:
                    break
                self._dormir(1)
            self._historial.evento("simulador", datos.get("mensaje") or "Simulación sin resultado",
                                   resultado="ok" if fase == "ok" else "error",
                                   evidencias=evidencia(datos, self._terminal.salida(), "resultado de iperf3"))

        if self._fondo:
            threading.Thread(target=seguir, name="seguridad-simulador", daemon=True).start()
        else:
            seguir()
        return resultado.mensaje

    def parar_simulacion(self) -> str:
        motivo = self.motivo_simulador()
        if motivo:
            raise NoPermitido(motivo)
        if self._con_terminal:  # la para la propia terminal que la lanzó: sin volver a pedir la contraseña
            return "Parando la simulación…" if self._terminal.parar() else "No hay ninguna simulación en curso"
        # Solo los iperf3 de este módulo (llevan su puerto). «[i]perf3» evita que pkill se reconozca en la
        # línea de órdenes de su propio shell.
        orden = f"pkill -f '[i]perf3 .*-p {self._a.puerto_iperf}'"
        rc, salida = self._sh(orden, 10)
        self._historial.evento("simulador", "Simulación detenida por el operador", resultado="info",
                               evidencias=[Evidencia.de_orden(orden, salida, ts=datetime.now(timezone.utc), nota=f"código {rc}")])
        return "Simulación detenida"
