"""Cambios en la configuración del laboratorio desde el asistente: lista cerrada, diff, copia y revertir.

Solo se pueden cambiar los parámetros de PARAMETROS, cada uno con sus valores válidos: el modelo nunca
escribe texto libre en un fichero. Ficheros (los mismos que usan scripts/lab.sh y el módulo Laboratorio):

  gNB  NEMOTEL_GNB_CONFIG, o gnb_zmq.yaml junto a las configuraciones de los UEs   (YAML de OCUDU/srsRAN)
  UEs  NEMOTEL_UE_CONFIGS, por defecto <laboratorio>/Config/ue_zmq*.conf; el UE es su `netns` (INI de srsUE)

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
from dataclasses import dataclass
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
    lista: bool = False  # valores separados por comas, en cualquier orden («nas,mac_nr»)

    @property
    def seccion(self) -> str:
        return self.nombre.split(".", 1)[0]

    @property
    def clave(self) -> str:
        return self.nombre.split(".", 1)[1]

    def validar(self, valor: str) -> str:
        """El valor normalizado, o ValueError con el motivo."""
        valor = str(valor).strip()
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
        if self.valores is None:
            try:
                return float(a) == float(b)
            except ValueError:
                return False
        return a.lower() == b

    def rango(self) -> str:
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
]
NOMBRES = tuple(sorted({p.nombre for p in PARAMETROS}))


class ErrorConfiguracion(Exception):
    """El cambio no se puede proponer o aplicar; el mensaje se muestra tal cual."""


def parametro(elemento: str, nombre: str) -> Parametro:
    tipo = "gnb" if elemento == "gnb" else "ue"
    for p in PARAMETROS:
        if p.nombre == nombre and p.elementos == tipo:
            return p
    validos = ", ".join(p.nombre for p in PARAMETROS if p.elementos == tipo)
    raise ErrorConfiguracion(f"«{nombre}» no se puede cambiar en {'el gNB' if tipo == 'gnb' else 'un UE'}. Se puede: {validos}.")


# --- Ficheros ---------------------------------------------------------------------------------------


def ficheros(env: dict[str, str] | None = None) -> dict[str, Path]:
    """elemento (gnb, ue1, ue2…) → su fichero de configuración."""
    env = os.environ if env is None else env
    patron = Path(descubrir_ues.patron_de_configuraciones(env))
    gnb = Path(os.path.expanduser(env["NEMOTEL_GNB_CONFIG"])) if env.get("NEMOTEL_GNB_CONFIG") else patron.parent / "gnb_zmq.yaml"
    return {"gnb": gnb, **{ue.id: ue.config for ue in descubrir_ues.descubrir(env)}}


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


def leer_valor(texto: str, es_yaml: bool, p: Parametro) -> str | None:
    if es_yaml:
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
        tipo = "gnb" if elemento == "gnb" else "ue"
        entrada: dict = {"fichero": str(ruta)}
        try:
            texto = ruta.read_text(encoding="utf-8")
            entrada["valores"] = {p.nombre: leer_valor(texto, tipo == "gnb", p) for p in PARAMETROS if p.elementos == tipo}
        except (OSError, ErrorConfiguracion) as error:
            entrada["error"] = str(error) if isinstance(error, ErrorConfiguracion) else f"no se puede leer: {error.strerror}"
        resultado[elemento] = entrada
    return resultado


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
    es_yaml = elemento == "gnb"
    anterior = leer_valor(original, es_yaml, p)
    if p.igual(anterior, valor):
        raise ErrorConfiguracion(f"{p.nombre} de {elemento} ya vale {valor}: no hay nada que cambiar.")
    nuevo = (_cambiar_yaml if es_yaml else _cambiar_ini)(original, p, valor)
    if not p.igual(leer_valor(nuevo, es_yaml, p), valor) or _resto_cambiado(original, nuevo):  # la edición de la línea no ha dado lo esperado: no se toca
        raise ErrorConfiguracion(f"No se ha podido cambiar {p.nombre} en {ruta} de forma segura; cámbialo a mano.")
    diff = "".join(
        difflib.unified_diff(original.splitlines(keepends=True), nuevo.splitlines(keepends=True), str(ruta), str(ruta), n=1)
    )
    return Cambio(elemento, ruta, p, anterior, valor, original, nuevo, diff)


def elemento_a_reiniciar(elemento: str) -> str:
    return "reiniciar_gnb" if elemento == "gnb" else "reiniciar_ue"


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
    reiniciar = "el gNB" if elemento == "gnb" else f"el UE {elemento}"
    return (
        f"{nombre} de {elemento}: {cambio.anterior if cambio.anterior is not None else '(sin definir)'} → {cambio.valor} "
        f"en {cambio.ruta}. Copia guardada para revertir. Tendrá efecto al reiniciar {reiniciar}."
    )


def revertir(propuesta_id: str, carpeta: Path) -> str:
    """Restaura la copia de un cambio, solo si el fichero sigue como lo dejó ese cambio."""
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
    return (
        f"Revertido: {datos['parametro']} de {datos['elemento']} vuelve a "
        f"{anterior if anterior is not None else '(sin definir)'}. Tendrá efecto al reiniciar."
    )
