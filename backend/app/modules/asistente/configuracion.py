"""Cambios en la configuración del laboratorio desde el asistente: lista cerrada, diff, copia y revertir.

Solo se pueden cambiar los parámetros de PARAMETROS, cada uno con sus valores válidos: el modelo nunca
escribe texto libre en un fichero. Ficheros (los mismos que usan scripts/lab.sh y el módulo Laboratorio):

  gNB   NEMOTEL_GNB_CONFIG, o gnb_zmq.yaml junto a las configuraciones de los UEs   (YAML de OCUDU/srsRAN)
  UEs   NEMOTEL_UE_CONFIGS, por defecto <laboratorio>/Config/ue_zmq*.conf; el UE es su `netns` (INI de srsUE)
  core  NEMOTEL_CORE_ENV, o open5gs/open5gs.env de la carpeta docker de OCUDU (CLAVE=valor). Docker
        Compose lo lee al crear el contenedor: el cambio se aplica al reiniciar el core, que lo recrea.
        Su open5gs-5gc.yml va dentro de la imagen (cambiarlo exige reconstruirla): queda fuera.

Cómo se cambia: solo la línea del parámetro, conservando la sangría y el comentario de la línea (el resto
del fichero, con sus comentarios, queda igual); si no existe, se añade en su sección. Después se vuelve a
leer el fichero para comprobar que el valor es el pedido y que sigue siendo válido.

Seguridad del cambio:
  · la propuesta lleva el diff exacto; al aprobar se vuelve a calcular y, si el fichero ha cambiado entre
    medias, no se aplica (lo aprobado es lo que se escribe);
  · antes de escribir se guarda una copia (datos/config_respaldo/<propuesta>/); revertir la restaura, solo si
    nadie ha vuelto a tocar el fichero desde el cambio;
  · un cambio no tiene efecto hasta reiniciar el elemento: el asistente lo dice y ofrece el reinicio aparte.

Esta es la parte de «aplicar un cambio de configuración» del servicio compartido de acciones de
docs/MODULOS.md §10 (estados propuesta → aplicada/fallida → revertida), dentro del Asistente hasta que el
equipo lo lleve a core/.
"""

import configparser
import difflib
import hashlib
import json
import os
import re
import subprocess
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import yaml

from ..laboratorio import ues as descubrir_ues

NIVELES_LOG = ("none", "error", "warning", "info", "debug")


@dataclass(frozen=True)
class Parametro:
    nombre: str  # «log.all_level»: sección.clave
    elementos: str  # «gnb» o «ue»
    descripcion: str
    valores: tuple[str, ...] | None = None  # valores permitidos (texto)
    minimo: float | None = None  # o un número en un rango
    maximo: float | None = None
    riesgo: str = "bajo"
    entero: bool = False  # el número no admite decimales
    patron: str | None = None  # o un texto que cumpla este patrón
    zona: bool = False  # o una zona horaria (Europe/Madrid)
    lista: bool = False  # valores separados por comas, en cualquier orden («nas,mac_nr»)

    @property
    def seccion(self) -> str:
        return self.nombre.split(".", 1)[0] if "." in self.nombre else ""

    @property
    def clave(self) -> str:
        return self.nombre.split(".", 1)[-1]

    def validar(self, valor: str) -> str:
        """El valor normalizado, o ValueError con el motivo."""
        valor = str(valor).strip()
        if self.zona:
            if valor not in _zonas():
                raise ValueError(f"«{self.nombre}» es una zona horaria, p. ej. Europe/Madrid o UTC")
            return valor
        if self.patron is not None:
            if not re.fullmatch(self.patron, valor):
                raise ValueError(f"«{self.nombre}»: {self.rango()}")
            return valor
        if self.valores is not None:
            if self.lista:
                partes = [x.strip() for x in valor.lower().split(",") if x.strip()]
                if not partes or any(x not in self.valores for x in partes) or ("none" in partes and len(partes) > 1):
                    raise ValueError(f"«{self.nombre}» admite none o una lista de: {', '.join(v for v in self.valores if v != 'none')}")
                return ",".join(dict.fromkeys(partes))
            if valor.lower() not in self.valores:
                raise ValueError(f"«{self.nombre}» admite: {', '.join(self.valores)}")
            return valor.lower()
        try:
            numero = float(valor.replace(",", "."))
        except ValueError:
            raise ValueError(f"«{self.nombre}» es un número entre {self.minimo:g} y {self.maximo:g}") from None
        if not (self.minimo <= numero <= self.maximo):
            raise ValueError(f"«{self.nombre}» debe estar entre {self.minimo:g} y {self.maximo:g}")
        if self.entero and not numero.is_integer():
            raise ValueError(f"«{self.nombre}» es un número entero")
        return str(int(numero)) if numero.is_integer() else f"{numero:g}"

    def igual(self, a: str | None, b: str) -> bool:
        """¿Son el mismo valor? (sin distinguir mayúsculas y, en las listas, sin importar el orden)"""
        if a is None:
            return False
        if self.lista:
            return {x.strip() for x in a.lower().split(",")} == {x.strip() for x in b.split(",")}
        if self.zona or self.patron is not None:
            return a == b
        if self.valores is None:
            try:
                return float(a) == float(b)
            except ValueError:
                return False
        return a.lower() == b

    def rango(self) -> str:
        if self.zona:
            return "una zona horaria (p. ej. Europe/Madrid o UTC)"
        if self.patron is not None:
            return "de 1 a 24 letras, números, puntos, guiones o guiones bajos (sin espacios)"
        return ", ".join(self.valores) if self.valores is not None else f"{self.minimo:g} a {self.maximo:g}"


ZMQ = " Con la radio simulada por ZMQ apenas influye."

PARAMETROS = [
    Parametro("log.all_level", "gnb", "Nivel de detalle del registro del gNB (debug genera mucho más).", NIVELES_LOG),
    Parametro("cu_cp.inactivity_timer", "gnb", "Segundos sin actividad tras los que se libera el UE, la sesión PDU o el DRB.",
              minimo=1, maximo=7200, entero=True),
    Parametro("pcap.mac_enable", "gnb", "Captura MAC del gNB (para Wireshark).", ("true", "false")),
    Parametro("pcap.ngap_enable", "gnb", "Captura NGAP (interfaz N2) del gNB.", ("true", "false")),
    Parametro("ru_sdr.tx_gain", "gnb", "Ganancia de transmisión de la radio del gNB (dB)." + ZMQ, minimo=0, maximo=90, riesgo="medio"),
    Parametro("ru_sdr.rx_gain", "gnb", "Ganancia de recepción de la radio del gNB (dB)." + ZMQ, minimo=0, maximo=90, riesgo="medio"),
    Parametro("log.all_level", "ue", "Nivel de detalle del registro del UE.", NIVELES_LOG),
    Parametro("pcap.enable", "ue", "Capturas del UE: none, o una lista con mac_nr y nas.", ("none", "mac_nr", "nas"), lista=True),
    Parametro("rf.tx_gain", "ue", "Ganancia de transmisión de la radio del UE (dB)." + ZMQ, minimo=0, maximo=90, riesgo="medio"),
    Parametro("rf.rx_gain", "ue", "Ganancia de recepción de la radio del UE (dB)." + ZMQ, minimo=0, maximo=90, riesgo="medio"),
    # Core (open5gs.env): solo lo que no rompe el laboratorio. MCC/MNC deben coincidir con el gNB, el UE y los
    # abonados; UE_IP_BASE, con las rutas de lab.sh; las IP, con la red de Docker; SUBSCRIBER_DB lleva las claves.
    Parametro("DEBUG", "core", "Open5GS en modo depuración (registro mucho más detallado).", ("true", "false")),
    Parametro("NETWORK_NAME_FULL", "core", "Nombre largo de la red que el core envía al UE.", patron=r"[A-Za-z0-9._-]{1,24}"),
    Parametro("NETWORK_NAME_SHORT", "core", "Nombre corto de la red que el core envía al UE.", patron=r"[A-Za-z0-9._-]{1,24}"),
    Parametro("TZ", "core", "Zona horaria del core, que también envía al UE.", zona=True),
]
NOMBRES = tuple(sorted({p.nombre for p in PARAMETROS}))


@cache
def _zonas() -> frozenset[str]:
    import zoneinfo

    return frozenset(zoneinfo.available_timezones())


def tipo_de(elemento: str) -> str:
    return elemento if elemento in ("gnb", "core") else "ue"


NOMBRE_ELEMENTO = {"gnb": "el gNB", "core": "el core", "ue": "un UE"}


class ErrorConfiguracion(Exception):
    """El cambio no se puede proponer o aplicar; el mensaje se muestra tal cual."""


def parametro(elemento: str, nombre: str) -> Parametro:
    tipo = tipo_de(elemento)
    for p in PARAMETROS:
        if p.nombre == nombre and p.elementos == tipo:
            return p
    validos = ", ".join(p.nombre for p in PARAMETROS if p.elementos == tipo)
    raise ErrorConfiguracion(f"«{nombre}» no se puede cambiar en {NOMBRE_ELEMENTO[tipo]}. Se puede: {validos}.")


# --- Ficheros ---------------------------------------------------------------------------------------


def ficheros(env: dict[str, str] | None = None) -> dict[str, Path]:
    """elemento (gnb, ue1, ue2…) → su fichero de configuración."""
    env = _con_casa_del_usuario(os.environ if env is None else env)
    patron = Path(descubrir_ues.patron_de_configuraciones(env))
    gnb = Path(os.path.expanduser(env["NEMOTEL_GNB_CONFIG"])) if env.get("NEMOTEL_GNB_CONFIG") else patron.parent / "gnb_zmq.yaml"
    return {"gnb": gnb, "core": fichero_core(env), **{ue.id: ue.config for ue in descubrir_ues.descubrir(env)}}


def _con_casa_del_usuario(env) -> dict[str, str]:
    """Con sudo, HOME es /root: las configuraciones del laboratorio están en la carpeta de quien lanzó
    sudo (mismo criterio que Seguridad UE, carpeta_personal)."""
    if not env.get("SUDO_USER"):
        return env
    from ..seguridad_ue.ajustes import carpeta_personal

    return {**env, "HOME": str(carpeta_personal())}


def fichero_core(env: dict[str, str] | None = None) -> Path:
    """El open5gs.env que usa el docker-compose de OCUDU (mismo criterio que scripts/lab.sh)."""
    from ..seguridad_ue.ajustes import _ocudu_por_defecto

    env = os.environ if env is None else env
    if env.get("NEMOTEL_CORE_ENV"):
        return Path(os.path.expanduser(env["NEMOTEL_CORE_ENV"]))
    docker = Path(os.path.expanduser(env["NEMOTEL_OCUDU_DOCKER"])) if env.get("NEMOTEL_OCUDU_DOCKER") else _ocudu_por_defecto()
    return docker / env.get("OPEN_5GS_ENV_FILE", "open5gs/open5gs.env")


def entorno_del_contenedor(env: dict[str, str] | None = None) -> dict[str, str] | None:
    """Las variables con las que arrancó el contenedor del core (docker inspect), o None si no se sabe."""
    env = os.environ if env is None else env
    try:
        salida = subprocess.run(
            ["docker", "inspect", "-f", "{{json .Config.Env}}", env.get("NEMOTEL_CORE_CONTAINER", "open5gs_5gc")],
            capture_output=True, text=True, timeout=5, check=True,
        ).stdout
        return dict(v.split("=", 1) for v in json.loads(salida) if "=" in v)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def fichero(elemento: str, env: dict[str, str] | None = None) -> Path:
    rutas = ficheros(env)
    if elemento not in rutas:
        raise ErrorConfiguracion(f"No hay ningún elemento «{elemento}». Hay: {', '.join(rutas)}.")
    if not rutas[elemento].is_file():
        raise ErrorConfiguracion(f"No se encuentra la configuración de {elemento} ({rutas[elemento]}).")
    return rutas[elemento]


def huella(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


# --- Leer un valor ---------------------------------------------------------------------------------


def _leer_env(texto: str, clave: str) -> str | None:
    valor = None
    for linea in texto.splitlines():  # la última aparición manda, como en Docker Compose
        m = re.match(rf"^\s*{re.escape(clave)}\s*=(.*)$", linea)
        if m:
            valor = re.sub(r"\s+#.*$", "", m.group(1)).strip().strip("\"'")
    return valor


def leer_valor(texto: str, formato: str | bool, p: Parametro) -> str | None:
    """formato: «yaml», «ini» o «env» (True/False: yaml/ini)."""
    formato = {True: "yaml", False: "ini"}.get(formato, formato)
    if formato == "env":
        return _leer_env(texto, p.clave)
    if formato == "yaml":
        try:
            datos = yaml.safe_load(texto) or {}
        except yaml.YAMLError as error:
            raise ErrorConfiguracion(f"El fichero no es YAML válido: {error}") from None
        valor = (datos.get(p.seccion) or {}).get(p.clave) if isinstance(datos, dict) else None
        if isinstance(valor, bool):
            return "true" if valor else "false"
        return None if valor is None else (f"{valor:g}" if isinstance(valor, float) else str(valor))
    ini = configparser.ConfigParser(inline_comment_prefixes=("#", ";"), interpolation=None, strict=False)
    try:
        ini.read_string(texto)
    except configparser.Error as error:
        raise ErrorConfiguracion(f"El fichero no es INI válido: {error}") from None
    return ini.get(p.seccion, p.clave, fallback=None)


def valores(env: dict[str, str] | None = None) -> dict:
    """Los valores actuales de los parámetros que se pueden cambiar, por elemento."""
    resultado = {}
    for elemento, ruta in ficheros(env).items():
        tipo = tipo_de(elemento)
        entrada: dict = {"fichero": str(ruta)}
        try:
            texto = ruta.read_text(encoding="utf-8")
            entrada["valores"] = {p.nombre: leer_valor(texto, FORMATO[tipo], p) for p in PARAMETROS if p.elementos == tipo}
        except (OSError, ErrorConfiguracion) as error:
            entrada["error"] = str(error) if isinstance(error, ErrorConfiguracion) else f"no se puede leer: {error.strerror}"
        if tipo == "core" and "valores" in entrada:
            en_uso = entorno_del_contenedor(env)
            if en_uso is not None:
                # Lo que el contenedor tiene ahora: si difiere del fichero, falta reiniciar el core
                entrada["en_uso"] = {k: en_uso.get(k) for k in entrada["valores"]}
                entrada["pendiente_de_reiniciar"] = [
                    k for k, v in entrada["valores"].items() if v is not None and en_uso.get(k) != v
                ]
        resultado[elemento] = entrada
    return resultado


FORMATO = {"gnb": "yaml", "ue": "ini", "core": "env"}


# --- Cambiar una línea -----------------------------------------------------------------------------


def _cambiar_yaml(texto: str, p: Parametro, valor: str) -> str:
    """Cambia `clave` dentro de `seccion` (solo un hijo directo, no una clave igual más anidada)."""
    lineas = texto.splitlines(keepends=True)
    inicio = next((i for i, l in enumerate(lineas) if re.match(rf"^{re.escape(p.seccion)}\s*:\s*(#.*)?$", l.rstrip("\n"))), None)
    if inicio is None:  # sin la sección: se añade al final
        fin = "" if not texto or texto.endswith("\n") else "\n"
        return f"{texto}{fin}\n{p.seccion}:\n  {p.clave}: {valor}\n"
    sangria = None  # la de los hijos directos: la de la primera línea de la sección
    for i in range(inicio + 1, len(lineas)):
        l = lineas[i]
        if not l.strip() or l.lstrip().startswith("#"):
            continue
        if not l[0].isspace():
            break  # empieza otra sección
        propia = l[: len(l) - len(l.lstrip())]
        sangria = sangria or propia
        if propia != sangria:
            continue  # más anidada
        m = re.match(rf"^(\s+{re.escape(p.clave)}\s*:[ \t]*)([^#\n]*?)([ \t]*#.*)?(\n?)$", l)
        if m:
            # Se respeta la columna del comentario si cabe el valor nuevo
            hueco = len(m.group(2)) + len(m.group(3) or "") - len((m.group(3) or "").lstrip())
            relleno = " " * max(1, hueco - len(valor)) if m.group(3) else ""
            comentario = (relleno + m.group(3).lstrip()) if m.group(3) else ""
            lineas[i] = f"{m.group(1)}{valor}{comentario}{m.group(4)}"
            return "".join(lineas)
    lineas.insert(inicio + 1, f"{sangria or '  '}{p.clave}: {valor}\n")
    return "".join(lineas)


def _resto_cambiado(original: str, nuevo: str) -> bool:
    """¿Cambia algo más que una línea (o se añade más de una)? Entonces la edición no es la esperada."""
    a, b = original.splitlines(), nuevo.splitlines()
    distintas = [x for x in difflib.ndiff(a, b) if x[:1] in "+-"]
    return len([x for x in distintas if x.startswith("-")]) > 1 or len([x for x in distintas if x.startswith("+")]) > 3


def _cambiar_ini(texto: str, p: Parametro, valor: str) -> str:
    lineas = texto.splitlines(keepends=True)
    inicio = next((i for i, l in enumerate(lineas) if l.strip().lower() == f"[{p.seccion}]"), None)
    if inicio is None:
        fin = "" if not texto or texto.endswith("\n") else "\n"
        return f"{texto}{fin}\n[{p.seccion}]\n{p.clave} = {valor}\n"
    for i in range(inicio + 1, len(lineas)):
        l = lineas[i]
        if l.strip().startswith("["):
            break
        m = re.match(rf"^(\s*{re.escape(p.clave)}\s*=\s*)([^#;\n]*?)(\s*[#;].*)?(\n?)$", l)
        if m:
            lineas[i] = f"{m.group(1)}{valor}{m.group(3) or ''}{m.group(4)}"
            return "".join(lineas)
    lineas.insert(inicio + 1, f"{p.clave} = {valor}\n")
    return "".join(lineas)


def _cambiar_env(texto: str, p: Parametro, valor: str) -> str:
    lineas = texto.splitlines(keepends=True)
    for i in range(len(lineas) - 1, -1, -1):  # la última aparición es la que vale
        m = re.match(rf"^(\s*{re.escape(p.clave)}\s*=)([^#\n]*?)(\s+#.*)?(\n?)$", lineas[i])
        if m:
            lineas[i] = f"{m.group(1)}{valor}{m.group(3) or ''}{m.group(4)}"
            return "".join(lineas)
    fin = "" if not texto or texto.endswith("\n") else "\n"
    return f"{texto}{fin}{p.clave}={valor}\n"


EDITORES = {"yaml": _cambiar_yaml, "ini": _cambiar_ini, "env": _cambiar_env}


# Claves con secretos (las de la SIM y de los abonados): su valor no sale en el diff aunque sea una línea
# de contexto, porque el diff va a la tarjeta, a la auditoría y al modelo.
SECRETOS = re.compile(r"^([ +-]\s*(?:SUBSCRIBER_DB|k|opc|op)\s*[=:]\s*)\S.*$", re.IGNORECASE | re.MULTILINE)


def _ocultar_secretos(diff: str) -> str:
    return SECRETOS.sub(r"\1(oculto)", diff)


@dataclass(frozen=True)
class Cambio:
    elemento: str
    ruta: Path
    parametro: Parametro
    anterior: str | None
    valor: str
    original: str
    nuevo: str
    diff: str


def preparar(elemento: str, nombre: str, valor: str, env: dict[str, str] | None = None) -> Cambio:
    """Calcula el cambio sin escribir nada. ErrorConfiguracion si no procede."""
    p = parametro(elemento, nombre)
    try:
        valor = p.validar(valor)
    except ValueError as error:
        raise ErrorConfiguracion(str(error)) from None
    ruta = fichero(elemento, env)
    try:
        original = ruta.read_text(encoding="utf-8")
    except OSError as error:
        raise ErrorConfiguracion(f"No se puede leer {ruta}: {error.strerror}") from None
    formato = FORMATO[tipo_de(elemento)]
    anterior = leer_valor(original, formato, p)
    if p.igual(anterior, valor):
        raise ErrorConfiguracion(f"{p.nombre} de {elemento} ya vale {valor}: no hay nada que cambiar.")
    nuevo = EDITORES[formato](original, p, valor)
    if not p.igual(leer_valor(nuevo, formato, p), valor) or _resto_cambiado(original, nuevo):  # la edición de la línea no ha dado lo esperado: no se toca
        raise ErrorConfiguracion(f"No se ha podido cambiar {p.nombre} en {ruta} de forma segura; cámbialo a mano.")
    diff = _ocultar_secretos("".join(
        difflib.unified_diff(original.splitlines(keepends=True), nuevo.splitlines(keepends=True), str(ruta), str(ruta), n=1)
    ))
    return Cambio(elemento, ruta, p, anterior, valor, original, nuevo, diff)


def elemento_a_reiniciar(elemento: str) -> str:
    return {"gnb": "reiniciar_gnb", "core": "reiniciar_core"}.get(elemento, "reiniciar_ue")


def que_reiniciar(elemento: str) -> str:
    if elemento == "core":
        return "el core (se recrea su contenedor; se cortan el gNB y los UEs)"
    return "el gNB" if elemento == "gnb" else f"el UE {elemento}"


# --- Aplicar y revertir ------------------------------------------------------------------------------


def _respaldo(carpeta: Path, propuesta_id: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", propuesta_id):
        raise ErrorConfiguracion("Identificador de propuesta no válido.")
    return carpeta / propuesta_id


def aplicar(
    propuesta_id: str, elemento: str, nombre: str, valor: str, diff_aprobado: str | None, carpeta: Path,
    env: dict[str, str] | None = None,
) -> str:
    """Escribe el cambio aprobado, con copia previa. Devuelve el mensaje; ErrorConfiguracion si no procede."""
    cambio = preparar(elemento, nombre, valor, env)
    if diff_aprobado is not None and cambio.diff != diff_aprobado:
        raise ErrorConfiguracion(
            f"La configuración de {elemento} ha cambiado desde que se propuso: no se aplica. Vuelve a pedir el cambio."
        )
    respaldo = _respaldo(carpeta, propuesta_id)
    try:
        respaldo.mkdir(parents=True, exist_ok=True)
        (respaldo / "original").write_text(cambio.original, encoding="utf-8")
        (respaldo / "cambio.json").write_text(
            json.dumps({"ruta": str(cambio.ruta), "elemento": elemento, "parametro": nombre, "anterior": cambio.anterior,
                        "valor": cambio.valor, "huella_nueva": huella(cambio.nuevo)}, ensure_ascii=False),
            encoding="utf-8",
        )
        # En el sitio: se conservan el propietario y los permisos del fichero
        cambio.ruta.write_text(cambio.nuevo, encoding="utf-8")
    except OSError as error:
        raise ErrorConfiguracion(f"No se pudo escribir {cambio.ruta}: {error.strerror}") from None
    reiniciar = que_reiniciar(elemento)
    return (
        f"{nombre} de {elemento}: {cambio.anterior if cambio.anterior is not None else '(sin definir)'} → {cambio.valor} "
        f"en {cambio.ruta}. Copia guardada para revertir. Tendrá efecto al reiniciar {reiniciar}."
    )


@dataclass(frozen=True)
class Reversion:
    mensaje: str
    verificada: bool  # el fichero vuelve a tener el valor de antes
    detalle: str


def revertir(propuesta_id: str, carpeta: Path) -> Reversion:
    """Restaura la copia de un cambio, solo si el fichero sigue como lo dejó ese cambio, y comprueba que
    el parámetro vuelve a tener el valor de antes."""
    respaldo = _respaldo(carpeta, propuesta_id)
    try:
        datos = json.loads((respaldo / "cambio.json").read_text(encoding="utf-8"))
        original = (respaldo / "original").read_text(encoding="utf-8")
    except (OSError, ValueError):
        raise ErrorConfiguracion("No hay copia de ese cambio: no se puede revertir.") from None
    ruta = Path(datos["ruta"])
    try:
        actual = ruta.read_text(encoding="utf-8")
    except OSError as error:
        raise ErrorConfiguracion(f"No se puede leer {ruta}: {error.strerror}") from None
    if huella(actual) != datos["huella_nueva"]:
        raise ErrorConfiguracion(
            f"{ruta} ha cambiado después de este cambio: no se revierte para no deshacer otros cambios. Revísalo a mano."
        )
    try:
        ruta.write_text(original, encoding="utf-8")
    except OSError as error:
        raise ErrorConfiguracion(f"No se pudo escribir {ruta}: {error.strerror}") from None
    anterior = datos.get("anterior")
    texto_anterior = anterior if anterior is not None else "(sin definir)"
    try:
        p = parametro(datos["elemento"], datos["parametro"])
        ahora = leer_valor(ruta.read_text(encoding="utf-8"), FORMATO[tipo_de(datos["elemento"])], p)
        verificada = ahora == anterior or (anterior is not None and p.igual(ahora, anterior))
    except (OSError, ErrorConfiguracion):
        ahora, verificada = None, False
    detalle = (
        f"el fichero de {datos['elemento']} vuelve a tener {datos['parametro']} = {texto_anterior}"
        if verificada
        else f"el fichero de {datos['elemento']} no ha vuelto al valor de antes ({datos['parametro']} = {ahora})"
    )
    mensaje = f"Revertido: {datos['parametro']} de {datos['elemento']} vuelve a {texto_anterior}. Tendrá efecto al reiniciar."
    return Reversion(mensaje, verificada, detalle)
