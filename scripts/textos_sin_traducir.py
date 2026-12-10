#!/usr/bin/env python3
"""Lista los textos en español de la interfaz que todavía no están en un diccionario (por defecto, en.js).

    python3 scripts/textos_sin_traducir.py          # los que faltan en inglés
    python3 scripts/textos_sin_traducir.py fr       # los que faltan en frontend/js/i18n/fr.js

Busca las cadenas de frontend/js que parecen texto (palabras en español) y las compara con las claves del
diccionario, también con las que tienen partes variables («Riesgo {n}»). Es orientativo: puede listar alguna
cadena que no se ve en pantalla (una clase CSS con espacios, por ejemplo). Las que vienen de la API no las ve.
"""

import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
JS = RAIZ / "frontend" / "js"
RUIDO = re.compile(
    r"class:|\{ size|icon\(|=>|\bh\(|aria-|location\.|\.join|\$\{|^[\s,)\]]|^[\w-]+( [\w-]+)*$"  # código
    r"|^\.{1,2}/|^[\w-]+:\S|^[\w-]+:$|^[\w.-]+$|--\{x\}|-\{x\}|^\[data-|^[:}]"  # imports, estilos, clases, selectores
)


def diccionario(idioma: str) -> dict[str, str]:
    """Las entradas «"texto": "traducción"» del fichero (no se ejecuta: se leen con una expresión regular)."""
    texto = (JS / "i18n" / f"{idioma}.js").read_text(encoding="utf-8")
    return {json.loads(f'"{k}"'): json.loads(f'"{v}"') for k, v in re.findall(r'^\s*"((?:[^"\\]|\\.)*)":\s*"((?:[^"\\]|\\.)*)",?\s*$', texto, re.M)}


def textos_de_la_interfaz() -> dict[str, set[str]]:
    encontrados: dict[str, set[str]] = {}
    for fichero in sorted(JS.rglob("*.js")):
        relativo = fichero.relative_to(JS).as_posix()
        if relativo.startswith(("i18n/", "modules/_plantilla/")) or relativo == "core/icons.js":
            continue
        codigo = re.sub(r"^\s*//.*$", "", fichero.read_text(encoding="utf-8"), flags=re.M)
        for m in re.finditer(r'"((?:[^"\\\n]|\\.){3,})"|`((?:[^`\\]|\\.)*)`', codigo):
            cadena = m.group(1) if m.group(1) is not None else re.sub(r"\$\{[^{}]*\}", "{x}", m.group(2))
            cadena = cadena.strip()  # los trozos que se concatenan («… en el ») se buscan sin sus espacios
            if RUIDO.search(cadena):
                continue
            if not re.search(r"[a-záéíóúñ]{3,}[\s,.:]|[áéíóúñ¿¡]", cadena) or cadena.startswith(("/api", "css/", "http", "#")):
                continue
            encontrados.setdefault(cadena, set()).add(relativo)
    return encontrados


def traducido(cadena: str, dicc: dict[str, str], patrones: list[re.Pattern]) -> bool:
    if cadena in dicc:
        return True
    partes = re.split(r" · |; ", cadena)
    if len(partes) > 1 and all(traducido(p, dicc, patrones) or not re.search(r"[a-záéíóúñ]{3,}", p) for p in partes):
        return True
    muestra = re.sub(r"\{x\}", "1", cadena)
    return any(p.match(muestra) for p in patrones)


def faltan(idioma: str = "en") -> dict[str, set[str]]:
    dicc = diccionario(idioma)
    patrones = [re.compile("^" + re.sub(r"\\\{\w+\\\}", "(.+?)", re.escape(k)) + "$", re.S) for k in dicc if "{" in k]
    return {c: f for c, f in textos_de_la_interfaz().items() if not traducido(c, dicc, patrones)}


if __name__ == "__main__":
    idioma = sys.argv[1] if len(sys.argv) > 1 else "en"
    pendientes = faltan(idioma)
    for cadena, ficheros in sorted(pendientes.items(), key=lambda x: sorted(x[1])):
        print(f"{', '.join(sorted(ficheros))}: {cadena}")
    print(f"\n{len(pendientes)} textos sin traducir en frontend/js/i18n/{idioma}.js", file=sys.stderr)
