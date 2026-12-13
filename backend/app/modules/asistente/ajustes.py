"""Ajustes del módulo Asistente. Cada valor se cambia con una variable de entorno, normalmente en el
nemotel.env (plantilla: nemotel.env.example; lo cargan scripts/nemotel-env.sh y app/core/entorno.py).

Los niveles de Ollama (Cloud, Fog, Edge) se configuran con NEMOTEL_<NIVEL>_OLLAMA_* (ver continuum.py).
Estas son las de antes del continuo: NEMOTEL_OLLAMA_URL y _TOKEN equivalen a las de Edge, y _MODELO y
_TIMEOUT son los valores por defecto de los niveles que no los definan.

    NEMOTEL_OLLAMA_URL=                          Edge (si no hay NEMOTEL_EDGE_OLLAMA_URL)
    NEMOTEL_OLLAMA_MODELO=qwen3.5:9b             modelo (debe admitir herramientas: qwen3.5, lfm2.5, llama3.1…)
    NEMOTEL_OLLAMA_TOKEN=                        token que se envía como «Authorization: Bearer …» (vacío: ninguno)
    NEMOTEL_OLLAMA_TIMEOUT=120                   segundos máximos de espera de cada respuesta

Comportamiento del asistente:

    NEMOTEL_ASISTENTE_RAZONAR=0                  1 = el modelo razona antes de contestar (más lento; con
                                                 lfm2.5 conviene 1, porque si no escribe el razonamiento
                                                 dentro del texto)
    NEMOTEL_ASISTENTE_CTX=16384                  ventana de contexto que se pide a Ollama (con 8192, una pregunta
                                                 que consulta Salud y Seguridad UE se queda muy justa)
    NEMOTEL_ASISTENTE_DB=datos/asistente.db      registro de propuestas (auditoría)
    NEMOTEL_ASISTENTE_FILTRO=1                   0 = no filtrar las preguntas que no tratan de la red
    NEMOTEL_ASISTENTE_RESPALDOS=datos/config_respaldo   copias de los ficheros antes de cambiarlos (router.py)

Continuo Edge-Cloud (ver continuum.py): NEMOTEL_CLOUD_OLLAMA_* y NEMOTEL_FOG_OLLAMA_* (URL, MODELO, TOKEN,
TIMEOUT, CTX, API, PERFIL, RAZONAR) añaden niveles por encima del local; NEMOTEL_EDGE_OLLAMA_* configura el local (si no, las
NEMOTEL_OLLAMA_* de arriba).

    NEMOTEL_CONTINUUM_TTL=30                     segundos que se recuerda si un nivel está disponible
    NEMOTEL_CONTINUUM_SONDEO=2                   segundos máximos para comprobar un nivel
    NEMOTEL_EDGE_OLLAMA_PRECARGA=1               si Edge es local, cargar su modelo al arrancar (0 = no)
    NEMOTEL_EDGE_OLLAMA_KEEP_ALIVE=-1            cuánto lo mantiene Ollama en memoria (-1: siempre; «30m»…)

Ollama no tiene autenticación propia. En este equipo, que escuche solo en 127.0.0.1 (su opción por
defecto). En otra máquina, detrás de un proxy con HTTPS que exija el token, o por un túnel SSH
(ver README.md). El token es un secreto: va en el entorno o en nemotel.env, nunca en el repositorio.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


def _por_defecto_db() -> Path:
    return Path(__file__).resolve().parent / "datos" / "asistente.db"


def url_sin_credenciales(url: str) -> str:
    """La URL sin «usuario:contraseña@», para enseñarla en pantalla o en los mensajes de error."""
    partes = urlsplit(url)
    if "@" not in partes.netloc:
        return url
    return urlunsplit(partes._replace(netloc=partes.netloc.rsplit("@", 1)[1]))


@dataclass(frozen=True)
class AjustesAsistente:
    ollama_url: str = field(
        default_factory=lambda: os.getenv("NEMOTEL_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    )
    modelo: str = field(default_factory=lambda: os.getenv("NEMOTEL_OLLAMA_MODELO", "qwen3.5:9b"))
    # repr=False: el token no debe aparecer en trazas ni en registros
    ollama_token: str | None = field(
        default_factory=lambda: os.getenv("NEMOTEL_OLLAMA_TOKEN") or None, repr=False
    )
    ollama_timeout: float = field(default_factory=lambda: float(os.getenv("NEMOTEL_OLLAMA_TIMEOUT", "120")))
    contexto: int = field(default_factory=lambda: int(os.getenv("NEMOTEL_ASISTENTE_CTX", "16384")))
    temperatura: float = 0.0
    # Razonamiento (think) desactivado por defecto: con qwen3.5:9b no mejoró los aciertos y multiplicaba
    # el tiempo por casi 3. Si se activa, Ollama lo devuelve aparte. lfm2.5 razona siempre: con él
    # conviene activarlo, o lo escribe dentro del texto (pensamiento.py lo filtra igualmente).
    razonar: bool = field(default_factory=lambda: os.getenv("NEMOTEL_ASISTENTE_RAZONAR", "0") == "1")
    db: Path = field(
        default_factory=lambda: Path(os.getenv("NEMOTEL_ASISTENTE_DB", "")).expanduser()
        if os.getenv("NEMOTEL_ASISTENTE_DB")
        else _por_defecto_db()
    )
    # Precarga del modelo de Edge si es local (continuum.py): cargado al arrancar y mantenido en memoria
    precarga: bool = field(default_factory=lambda: os.getenv("NEMOTEL_EDGE_OLLAMA_PRECARGA", "1") == "1")
    continuum_ttl: float = field(default_factory=lambda: float(os.getenv("NEMOTEL_CONTINUUM_TTL", "30")))
    continuum_sondeo: float = field(default_factory=lambda: float(os.getenv("NEMOTEL_CONTINUUM_SONDEO", "2")))
    # Filtro de alcance: rechaza lo que no trata de la red antes de que llegue al agente
    filtro: bool = field(default_factory=lambda: os.getenv("NEMOTEL_ASISTENTE_FILTRO", "1") == "1")
    # Vueltas máximas modelo ⇄ herramientas por mensaje, para que un modelo confundido no entre en bucle
    max_pasos: int = 8

    @property
    def cabeceras_ollama(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.ollama_token}"} if self.ollama_token else {}

    @property
    def ollama_url_visible(self) -> str:
        return url_sin_credenciales(self.ollama_url)


def get_ajustes() -> AjustesAsistente:
    return AjustesAsistente()
