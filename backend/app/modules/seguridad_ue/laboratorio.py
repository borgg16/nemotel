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
import shlex
import subprocess
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .ajustes import AjustesSeguridad
from .historial import Historial
from .schemas import AccionLab, Direccion, EstadoControl, Protocolo, Secuencia as SecuenciaApi
from .secuencia import PLAN_GNB, PLAN_TODO, PLAN_UE, Secuencia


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
        reloj=lambda: datetime.now(timezone.utc),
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
        self._reloj = reloj
        # T24: la secuencia en curso (si la hay) y la última, que se enseña hasta el siguiente intento
        self._sec_activa: Secuencia | None = None
        self._sec_ultima: dict | None = None
        self._nat_if: str | None = None  # interfaz en la que «Levantar todo» puso el NAT (para quitarlo)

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
            # Con datos de ejemplo no se consulta nada del equipo (la secuencia es la de ejemplo)
            return EstadoControl(habilitado=False, motivo=motivo, secuencia=self.secuencia())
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
            secuencia=self.secuencia(),
        )

    # --- secuencia de arranque (T24) ------------------------------------------------------------

    def secuencia(self) -> SecuenciaApi | None:
        """La secuencia en curso o, si no hay, la última (también la de antes de reiniciar el backend)."""
        if self._sec_activa is not None:
            return SecuenciaApi(**self._sec_activa.como_dict())
        if self._sec_ultima is None:
            self._sec_ultima = self._historial.ultima_secuencia()
        return SecuenciaApi(**self._sec_ultima) if self._sec_ultima else None

    def _con_secuencia(self, accion: str, plan: list[str], trabajo) -> str:
        """Ejecuta `trabajo` apuntando sus pasos en una secuencia nueva, que sustituye a la anterior."""
        self._sec_activa = Secuencia(accion, plan, self._reloj)
        try:
            resultado = trabajo()
        except Exception as error:
            self._cerrar_secuencia(False, f"error: {error}")
            raise
        self._cerrar_secuencia(True, resultado)
        return resultado

    def _cerrar_secuencia(self, ok: bool, mensaje: str) -> None:
        sec = self._sec_activa
        sec.cerrar(ok, mensaje)
        self._sec_ultima = sec.como_dict()
        self._sec_activa = None
        self._historial.guardar_secuencia(self._sec_ultima)

    @contextmanager
    def _fase(self, id_: str, texto: str | None = None):
        """Un paso de la secuencia: se marca al empezar y al terminar (o al fallar). Sin secuencia
        en curso (p. ej. al liberar un UE) solo actualiza el mensaje de progreso."""
        if texto:
            self._paso(texto)
        sec = self._sec_activa
        if sec is not None:
            sec.empezar(id_)
        try:
            yield
        except Exception as error:
            if sec is not None:
                sec.terminar(id_, "error", str(error))
            raise
        if sec is not None:
            sec.terminar(id_)

    def _omitir(self, id_: str, detalle: str) -> None:
        if self._sec_activa is not None:
            self._sec_activa.omitir(id_, detalle)

    def _marcar(self, id_: str, estado: str, detalle: str | None = None) -> None:
        if self._sec_activa is not None:
            self._sec_activa.terminar(id_, estado, detalle)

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

    # --- comprobaciones previas: si falta algo, un mensaje que diga dónde se buscó y qué fijar ---

    @staticmethod
    def _exigir_fichero(ruta: Path, que: str, variable: str) -> None:
        if not Path(ruta).is_file():
            raise RuntimeError(f"no encuentro {que} en {ruta}: pon su ruta en {variable} (nemotel.env)")

    def _exigir_ejecutable(self, ejecutable: str, variable: str) -> None:
        if self._sh(f"command -v {shlex.quote(ejecutable)}", 10)[0] != 0:
            raise RuntimeError(
                f"no encuentro el ejecutable «{ejecutable}» (ni en el PATH de root): "
                f"pon su ruta completa en {variable} (nemotel.env)"
            )

    def _iniciar_gnb(self) -> None:
        if self._core_ok() is not True:
            raise RuntimeError("el core no está en marcha: inícialo primero")
        self._exigir_fichero(self._a.gnb_config, "la configuración del gNB", "NEMOTEL_GNB_CONFIG")
        self._exigir_ejecutable(self._a.gnb_bin, "NEMOTEL_GNB_BIN")
        # Si el gNB publica sus métricas en el puente de Grafana (172.19.1.1), ese puente debe existir
        try:
            config = self._a.gnb_config.read_text(encoding="utf-8", errors="replace")
        except OSError as error:
            raise RuntimeError(f"no se puede leer {self._a.gnb_config}: {error}") from error
        metricas = self._a.metricas_ip
        if metricas in config and self._sh(f"ip -4 -o addr show | grep -qw {shlex.quote(metricas)}", 10)[0] != 0:
            raise RuntimeError(
                f"falta la red de métricas {metricas}: levanta Grafana como en la guía del laboratorio y vuelve a intentarlo"
            )
        consola = self._consola("gnb")
        inicio = consola.stat().st_size if consola.exists() else 0
        with self._fase("gnb", "iniciando el gNB…"):
            self._procesos["gnb"] = self._lanzar(
                f"{shlex.quote(self._a.gnb_bin)} -c {shlex.quote(str(self._a.gnb_config))}", consola
            )
            self._gnb_usado = False
        # Espera a "gNB started" y después a la asociación N2 con el AMF: 90 s entre las dos
        restantes = 90
        with self._fase("gnb_started", "esperando «gNB started»…"):
            while not self._arrancado(consola, inicio):
                if not self._vivo(self._gnb):
                    raise RuntimeError(f"el gNB se cerró al arrancar (revisa {consola})")
                restantes -= 1
                if restantes <= 0:
                    raise RuntimeError("el gNB no escribió «gNB started» en 90 s")
                self._dormir(1)
        with self._fase("n2", "esperando la conexión N2 con el AMF…"):
            while not self._n2_ok():
                if not self._vivo(self._gnb):
                    raise RuntimeError(f"el gNB se cerró al conectar con el AMF (revisa {consola})")
                restantes -= 1
                if restantes <= 0:
                    raise RuntimeError("el gNB no conectó con el AMF en 90 s")
                self._dormir(1)
        self._dormir(2)

    @staticmethod
    def _arrancado(consola: Path, desde: int) -> bool:
        try:
            with open(consola, "rb") as f:
                f.seek(desde)
                return b"gNB started" in f.read()
        except OSError:
            return False

    def _iniciar_core(self) -> None:
        a = self._a
        if not (Path(a.ocudu_docker) / "docker-compose.yml").is_file():
            raise RuntimeError(
                f"no encuentro docker-compose.yml en {a.ocudu_docker}: pon la carpeta docker de OCUDU "
                "en NEMOTEL_OCUDU_DOCKER (nemotel.env)"
            )
        self._comprobar(f"cd {shlex.quote(str(a.ocudu_docker))} && docker compose up -d {shlex.quote(a.core_servicio)}", 300)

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
        self._exigir_fichero(self._a.ue_config, "la configuración del UE", "NEMOTEL_UE_CONFIG")
        self._exigir_ejecutable(self._a.ue_bin, "NEMOTEL_SRSUE_BIN")
        # Con ZMQ el UE solo se registra contra un gNB recién arrancado: si no lo es, se reinicia
        ue_vivo, gnb_vivo = self._vivo(self._ue), self._vivo(self._gnb)
        reiniciar_gnb = not gnb_vivo or not self._gnb_propio() or self._gnb_usado or not self._n2_ok()
        if ue_vivo or (reiniciar_gnb and gnb_vivo):
            with self._fase("parar", "parando el UE…"):
                if ue_vivo:
                    self._parar(self._ue)
                if reiniciar_gnb:
                    self._parar_gnb()
        else:
            self._omitir("parar", "no había nada en marcha")
        if reiniciar_gnb:
            self._iniciar_gnb()
        else:
            for id_ in PLAN_GNB:
                self._omitir(id_, "el gNB ya estaba recién arrancado")
        with self._fase("red", "preparando la ruta y el espacio de nombres…"):
            self._netns()
            self._ruta_ues()
        with self._fase("ue", "iniciando el UE…"):
            self._procesos["ue"] = self._lanzar(
                f"{shlex.quote(self._a.ue_bin)} {shlex.quote(str(self._a.ue_config))}", self._consola("ue")
            )
            self._gnb_usado = True
        with self._fase("ip", "esperando la IP del UE…"):
            for _ in range(90):
                ip = self._ue_ip()
                if ip:
                    break
                if not self._vivo(self._ue):
                    raise RuntimeError(f"el UE se cerró (revisa {self._a.ue_log})")
                self._dormir(1)
            else:
                raise RuntimeError("el UE no obtuvo IP en 90 s")
        with self._fase("tunel", "creando la ruta por defecto del UE…"):
            self._comprobar(
                f"ip netns exec {self._a.netns} ip route replace default via {self._a.ue_gateway} dev tun_srsue"
            )
        self._comprobar_ping()
        return f"UE registrado con IP {ip} y ruta por defecto creada"

    def _comprobar_ping(self) -> None:
        """Un ping del UE al core por el túnel. Si falla es un aviso: el UE ya está registrado."""
        if self._sec_activa is None:
            return
        self._sec_activa.empezar("ping")
        self._paso("comprobando el túnel con un ping al core…")
        rc, _salida = self._sh(f"ip netns exec {self._a.netns} ping -c 1 -W 2 {self._a.core_ip}", 10)
        if rc == 0:
            self._marcar("ping", "ok", f"responde {self._a.core_ip}")
        else:
            self._marcar("ping", "aviso", f"{self._a.core_ip} no responde al ping")

    # --- acciones de control -----------------------------------------------------------------

    def controlar(self, accion: AccionLab) -> str:
        a = self._a

        def trabajo() -> str:
            if accion is AccionLab.preparar_red:
                self._ruta_ues()
                self._netns()
                return f"ruta a {a.ue_subred} vía {a.core_ip} y espacio de nombres {a.netns} listos"
            if accion is AccionLab.iniciar_core:
                self._iniciar_core()
                return "core iniciado"
            if accion is AccionLab.parar_core:
                self._comprobar(f"docker stop {shlex.quote(a.core_contenedor)}", 120)
                return "core detenido"
            if accion is AccionLab.iniciar_gnb:
                if self._vivo(self._gnb):
                    return "el gNB ya estaba en marcha"

                def solo_gnb() -> str:
                    self._iniciar_gnb()
                    return "gNB iniciado y conectado al AMF"

                return self._con_secuencia(accion.value, PLAN_GNB, solo_gnb)
            if accion is AccionLab.parar_gnb:
                self._parar_gnb()
                return "gNB detenido (y el UE, si estaba en marcha)"
            if accion is AccionLab.reiniciar_gnb:
                con_ue = self._vivo(self._ue)

                def reiniciar() -> str:
                    with self._fase("parar", "parando el gNB…"):
                        self._parar_gnb()
                    self._iniciar_gnb()
                    return self._iniciar_ue() if con_ue else "gNB reiniciado"

                return self._con_secuencia(accion.value, PLAN_UE if con_ue else ["parar", *PLAN_GNB], reiniciar)
            if accion in (AccionLab.iniciar_ue, AccionLab.reiniciar_ue):
                return self._con_secuencia(accion.value, PLAN_UE, self._iniciar_ue)
            if accion is AccionLab.parar_ue:
                self._parar(self._ue)
                return "UE detenido"
            if accion is AccionLab.levantar_todo:
                return self._con_secuencia(accion.value, PLAN_TODO, self._levantar_todo)
            if accion in (AccionLab.detener_todo, AccionLab.detener_todo_y_core):
                return self._detener_todo(con_core=accion is AccionLab.detener_todo_y_core)
            raise RuntimeError(f"acción desconocida: {accion}")

        return self._ejecutar(accion.value, None, trabajo)

    # --- T15: levantar y detener todo (lo que hacen lab.sh start y lab.sh stop) -----------------

    def _esperar(self, comprobar, segundos: int) -> bool:
        for _ in range(segundos):
            if comprobar():
                return True
            self._dormir(1)
        return comprobar()

    def _red_metricas_ok(self) -> bool:
        return self._sh(f"ip -4 -o addr show | grep -qw {shlex.quote(self._a.metricas_ip)}", 10)[0] == 0

    def _levantar_todo(self) -> str:
        """Core (si está parado), red de métricas de Grafana, la secuencia del UE (gNB recién arrancado,
        N2, UE, IP, túnel y ping), Telegraf y salida a Internet. Cada paso queda en la secuencia."""
        a = self._a
        if self._core_ok() is True:
            self._omitir("core", "ya estaba en marcha")
        else:
            with self._fase("core", "iniciando el core…"):
                self._iniciar_core()
                if not self._esperar(lambda: self._core_ok() is True, 30):
                    raise RuntimeError(f"el contenedor {a.core_contenedor} no está en marcha tras 30 s")
                self._dormir(10)  # el AMF tarda en abrir N2 (38412); como lab.sh

        try:
            config = Path(a.gnb_config).read_text(encoding="utf-8", errors="replace")
        except OSError:
            config = ""
        if a.metricas_ip not in config:
            self._omitir("monitorizacion", f"el gNB no publica métricas en {a.metricas_ip}")
        elif self._red_metricas_ok():
            self._omitir("monitorizacion", "ya estaba en marcha")
        else:
            with self._fase("monitorizacion", "levantando Telegraf, InfluxDB y Grafana…"):
                ui = Path(a.ocudu_docker) / a.compose_ui
                if not ui.is_file():
                    raise RuntimeError(f"no encuentro {ui}: pon su nombre en NEMOTEL_UI_COMPOSE (nemotel.env)")
                self._comprobar(f"cd {shlex.quote(str(a.ocudu_docker))} && docker compose -f {shlex.quote(a.compose_ui)} up -d", 300)
                if not self._esperar(self._red_metricas_ok, 30):
                    raise RuntimeError(f"la red de métricas {a.metricas_ip} no apareció en 30 s")

        resultado = self._iniciar_ue()

        # Telegraf no se reconecta solo al WebSocket de un gNB nuevo: se reinicia (si no, solo Grafana lo nota)
        self._sec_activa.empezar("telegraf")
        _rc, nombres = self._sh("docker ps --format '{{.Names}}'", 15)
        telegraf = next((n for n in nombres.split() if "telegraf" in n.lower()), None)
        if telegraf is None:
            self._marcar("telegraf", "omitido", "no hay contenedor de Telegraf")
        elif self._sh(f"docker restart {shlex.quote(telegraf)}", 60)[0] == 0:
            self._marcar("telegraf", "ok", telegraf)
        else:
            self._marcar("telegraf", "aviso", f"no se pudo reiniciar {telegraf}: Grafana puede no ver el gNB")

        # Salida a Internet del UE (NAT por la interfaz de la ruta por defecto); si falla, es un aviso
        self._sec_activa.empezar("nat")
        _rc, ruta = self._sh("ip route show default", 10)
        m = re.search(r"\bdev (\S+)", ruta)
        if not m:
            self._marcar("nat", "aviso", "el equipo no tiene ruta por defecto: el UE no saldrá a Internet")
        else:
            wan = m.group(1)
            regla = f"POSTROUTING -o {shlex.quote(wan)} -j MASQUERADE"
            self._sh("sysctl -qw net.ipv4.ip_forward=1", 10)
            if self._sh(f"iptables -t nat -C {regla}", 10)[0] == 0:
                self._marcar("nat", "ok", f"ya estaba, por {wan}")
            elif self._sh(f"iptables -t nat -A {regla}", 10)[0] == 0:
                self._nat_if = wan
                self._marcar("nat", "ok", f"por {wan}")
            else:
                self._marcar("nat", "aviso", "iptables no pudo añadir la regla: el UE no saldrá a Internet")
        return f"laboratorio levantado; {resultado}"

    def _guardar_sesion(self) -> str:
        from .archivo import guardar_sesion

        a = self._a
        destino = guardar_sesion(
            a.archivo,
            logs=a.logs,
            ficheros=[(a.ue_log, "ue.log"), (a.gnb_log, "gnb.log"), (self._consola("gnb"), "gnb_consola.log"), (self._consola("ue"), "ue_consola.log")],
            configs=[Path(a.ue_config), Path(a.gnb_config)],
        )
        return f"logs guardados en {destino}" if destino else "no había logs nuevos que guardar"

    def _detener_todo(self, con_core: bool) -> str:
        """Simulador, UE y gNB, y guarda los logs de la sesión (lo que hace lab.sh stop). Con
        `con_core`, además el core, Grafana, la ruta a los UEs, el espacio de nombres y el NAT."""
        a = self._a
        partes = []
        if self._simulador_activo or self._sh(f"pgrep -f '[i]perf3 .*-p {a.puerto_iperf}'", 10)[0] == 0:
            self._paso("parando el simulador…")
            self._sh(f"pkill -f '[i]perf3 .*-p {a.puerto_iperf}'", 10)
            partes.append("simulador parado")
        self._parar_gnb()
        partes.append("UE y gNB parados")
        self._paso("guardando los logs de la sesión…")
        partes.append(self._guardar_sesion())
        if self._nat_if or con_core:
            wan = self._nat_if
            if wan and self._sh(f"iptables -t nat -D POSTROUTING -o {shlex.quote(wan)} -j MASQUERADE", 10)[0] == 0:
                partes.append(f"NAT por {wan} quitado")
            self._nat_if = None
        if con_core:
            self._paso("parando el core y Grafana…")
            ocudu = Path(a.ocudu_docker)
            if (ocudu / a.compose_ui).is_file():
                self._sh(f"cd {shlex.quote(str(ocudu))} && docker compose -f {shlex.quote(a.compose_ui)} down", 300)
            if (ocudu / "docker-compose.yml").is_file():
                self._comprobar(f"cd {shlex.quote(str(ocudu))} && docker compose down", 300)
            else:
                self._comprobar(f"docker stop {shlex.quote(a.core_contenedor)}", 120)
            partes.append("core y Grafana parados")
            self._sh(f"ip netns del {shlex.quote(a.netns)}", 10)
            self._sh(f"ip route del {a.ue_subred}", 10)
            partes.append(f"ruta {a.ue_subred} y espacio de nombres {a.netns} quitados")
        return "; ".join(partes)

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
