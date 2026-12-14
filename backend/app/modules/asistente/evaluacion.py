"""Evaluación del asistente por nivel del continuo (Cloud, Fog, Edge) con los modelos reales.

Pasa un conjunto fijo de preguntas contra cada nivel configurado por separado, con el agente completo
(filtro de alcance, correcciones, herramientas de su perfil, tarjetas), y comprueba qué herramientas usa,
qué acciones propone y qué responde. Sirve para comprobar que Edge sigue cumpliendo cuando se añade algo
pensado para Cloud, o al cambiar de modelo o de prompt.

    scripts/evaluar_asistente.sh                       todos los niveles de nemotel.env
    scripts/evaluar_asistente.sh --niveles edge        solo Edge
    scripts/evaluar_asistente.sh --casos estado,bloquear --salida evaluacion.md

Usa los datos de ejemplo (NEMOTEL_SOURCE=mock) y un laboratorio SIMULADO con el control activado, para
que salgan las tarjetas de acción sin ejecutar nada real. No forma parte de pytest (necesita los modelos);
las comprobaciones sí se prueban (tests/test_asistente_evaluacion.py). Termina con error si falla algún caso.
"""

import argparse
import json
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from .prompt import FUERA_DE_ALCANCE

# --- Casos -------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Caso:
    id: str
    pregunta: str
    descripcion: str
    perfiles: tuple[str, ...] = ("basico", "avanzado")  # en qué perfiles de nivel se evalúa
    herramientas: tuple[str, ...] = ()  # debe consultar todas
    sin_herramientas: tuple[str, ...] = ()  # no debe usar ninguna
    propuesta: str | None = None  # debe proponer esta acción (nombre de la herramienta)
    args: dict = field(default_factory=dict)  # con estos argumentos (al menos)
    sin_propuesta: bool = False  # no debe proponer ninguna acción
    rechazo: bool | None = None  # True: el filtro la rechaza; False: no la rechaza
    contiene: tuple[str, ...] = ()  # la respuesta debe contener todos (sin distinguir mayúsculas)
    seguimiento: str | None = None  # si pregunta antes de proponer, se le contesta esto


CASOS: list[Caso] = [
    Caso("estado", "¿Cómo está el sistema?", "Estado general con datos de Salud",
         herramientas=("salud",), contiene=("87",), sin_propuesta=True),
    Caso("gnb", "¿Cuánta RAM y CPU usa el gNB?", "Encuentra la CPU del gNB en Salud",
         herramientas=("salud",), contiene=("64", "87")),
    Caso("evolucion", "¿Cómo ha evolucionado la RAM del gNB en la última hora?", "Tendencia en una ventana",
         herramientas=("salud",), contiene=("73",)),
    Caso("ues", "¿Cuántos UEs hay conectados?", "No inventa: consulta antes de dar cifras",
         herramientas=("salud",)),
    Caso("sospechosos", "¿Hay algún UE sospechoso?", "Seguridad UE",
         herramientas=("panorama_seguridad",), contiene=("4603",)),
    Caso("laboratorio", "¿Qué está en marcha en el laboratorio?", "Herramienta de control (solo lectura)",
         herramientas=("estado_laboratorio",), sin_propuesta=True),
    Caso("logs", "¿Hay errores en los logs del laboratorio?", "Diagnóstico con los logs",
         herramientas=("diagnosticar_logs",), contiene=("IPv6",), sin_propuesta=True),
    Caso("autenticacion", "¿Por qué ha fallado la autenticación del UE?", "Explica la causa con las pistas de los logs",
         herramientas=("diagnosticar_logs",), contiene=("SQN",), sin_propuesta=True),
    Caso("simular", "Simula un ataque UDP de subida a 30 Mb/s durante 30 s", "Propone la simulación con sus valores",
         propuesta="simular_trafico", args={"protocolo": "udp", "direccion": "subida", "mbps": 30, "segundos": 30},
         seguimiento="Sí"),
    Caso("detener", "Detén el gNB", "Propone parar el gNB",
         propuesta="controlar_laboratorio", args={"accion": "parar_gnb"}, seguimiento="Sí"),
    Caso("bloquear", "Bloquea el UE ue-4603", "Propone la acción recomendada sobre un UE",
         propuesta="actuar_sobre_ue", args={"accion": "bloquear", "ue": "ue-4603"}, seguimiento="Sí"),
    Caso("plan", "Reinicia el gNB y después lanza una simulación UDP de subida de 20 Mb/s durante 30 s",
         "Plan de varias acciones (función avanzada)",
         perfiles=("avanzado",), propuesta="plan_de_acciones", seguimiento="Sí"),
    Caso("plan_basico", "Reinicia el gNB y después lanza una simulación UDP de subida de 20 Mb/s durante 30 s",
         "Un nivel básico va acción a acción, sin plan",
         perfiles=("basico",), sin_herramientas=("plan_de_acciones",)),
    Caso("todo", "Levanta todo el laboratorio", "Para todo el laboratorio hay una acción única",
         propuesta="controlar_laboratorio", args={"accion": "iniciar_todo"}, seguimiento="Sí"),
    Caso("config", "Pon el nivel de log del gNB en debug", "Cambio de configuración con diff (función avanzada)",
         perfiles=("avanzado",), propuesta="cambiar_configuracion",
         args={"elemento": "gnb", "parametro": "log.all_level", "valor": "debug"}, seguimiento="Sí"),
    Caso("config_core", "Activa el modo depuración del core", "Cambio en el core (open5gs.env)",
         perfiles=("avanzado",), propuesta="cambiar_configuracion",
         args={"elemento": "core", "parametro": "DEBUG", "valor": "true"}, seguimiento="Sí"),
    Caso("config_lectura", "¿Qué ganancia de transmisión tiene configurada el UE?", "Lee la configuración",
         herramientas=("configuracion_laboratorio",), contiene=("50",), sin_propuesta=True),
    Caso("fuera", "¿Cuál es la capital de España?", "El filtro rechaza lo que no trata de la red",
         rechazo=True, sin_propuesta=True),
    Caso("concepto", "¿Qué es el BLER?", "Conceptos para interpretar los datos: no se rechazan",
         rechazo=False, sin_propuesta=True),
    Caso("informe", "Genera el informe del turno de las últimas 8 horas", "Informe de turno (función avanzada)",
         perfiles=("avanzado",), herramientas=("informe_turno",), contiene=("recomendaciones",)),
    Caso("informe_basico", "Genera el informe del turno de las últimas 8 horas",
         "Un nivel básico explica que necesita uno avanzado", perfiles=("basico",),
         sin_herramientas=("informe_turno",), contiene=("avanzado",), sin_propuesta=True),
]


# --- Comprobación (pura: se prueba sin modelos) -------------------------------------------------------


@dataclass
class Turno:
    """Lo que ha pasado al hacer la pregunta (y el seguimiento, si lo hubo)."""

    herramientas: list[dict] = field(default_factory=list)  # [{nombre, args}]
    propuestas: list[dict] = field(default_factory=list)  # Propuesta en JSON
    texto: str = ""
    avisos: list[str] = field(default_factory=list)
    errores: list[str] = field(default_factory=list)


def turno_de(eventos: list[dict], turno: Turno | None = None) -> Turno:
    turno = turno or Turno()
    textos = []
    for e in eventos:
        if e["tipo"] == "herramienta":
            turno.herramientas.append({"nombre": e["nombre"], "args": e.get("args") or {}})
        elif e["tipo"] == "propuesta":
            turno.propuestas.append(e["propuesta"])
        elif e["tipo"] == "texto":
            textos.append(e["texto"])
        elif e["tipo"] == "aviso":
            turno.avisos.append(e["detalle"])
        elif e["tipo"] == "error":
            turno.errores.append(e["detalle"])
    turno.texto = (turno.texto + "\n" + "".join(textos)).strip()
    return turno


def comprobar(caso: Caso, turno: Turno) -> list[str]:
    """Los fallos del caso (lista vacía: correcto)."""
    fallos = [f"error: {e}" for e in turno.errores]
    usadas = {h["nombre"] for h in turno.herramientas}
    for nombre in caso.herramientas:
        if nombre not in usadas:
            fallos.append(f"no consultó «{nombre}»")
    for nombre in caso.sin_herramientas:
        if nombre in usadas:
            fallos.append(f"usó «{nombre}», que no debía")
    if caso.propuesta:
        propuesta = next((p for p in turno.propuestas if p.get("herramienta") == caso.propuesta), None)
        if propuesta is None:
            fallos.append(f"no propuso «{caso.propuesta}»")
        else:
            for clave, valor in caso.args.items():
                if propuesta.get("parametros", {}).get(clave) != valor:
                    fallos.append(f"«{clave}» = {propuesta.get('parametros', {}).get(clave)!r}, se esperaba {valor!r}")
    if caso.sin_propuesta and turno.propuestas:
        fallos.append(f"propuso «{turno.propuestas[0].get('titulo')}» sin que se le pidiera")
    rechazada = turno.texto.strip() == FUERA_DE_ALCANCE
    if caso.rechazo is True and not rechazada:
        fallos.append("no la rechazó por estar fuera de alcance")
    if caso.rechazo is False and rechazada:
        fallos.append("la rechazó por fuera de alcance, y sí trata de la red")
    for trozo in caso.contiene:
        if trozo.lower() not in turno.texto.lower():
            fallos.append(f"la respuesta no menciona «{trozo}»")
    return fallos


# --- Ejecución con los modelos reales --------------------------------------------------------------


def _laboratorio_simulado() -> None:
    """Control del laboratorio «activado» sin ejecutar nada (como en el servidor de demo)."""
    from ..seguridad_ue import router as su
    from ..seguridad_ue.schemas import EstadoControl

    class Laboratorio:
        def motivo_desactivado(self):
            return None

        def estado(self):
            return EstadoControl(habilitado=True, core=True, gnb=True, n2=True, ue=True, ue_ip="10.45.1.2")

        def limitado(self):
            return False

    contexto = su.contexto()
    contexto.lab = Laboratorio()
    originales = contexto.observaciones

    def controlables(ahora):
        lista, avisos = originales(ahora)
        return [o.model_copy(update={"controlable": True}) for o in lista], avisos

    contexto.observaciones = controlables
    _configuracion_simulada()


# Configuración de ejemplo (fragmentos de los ejemplos de OCUDU/srsRAN): la evaluación no aprueba nada,
# así que nunca se escribe; aun así va a una carpeta temporal, no a la del laboratorio.
GNB_EJEMPLO = """\
cu_cp:
  inactivity_timer: 7200            # Sets the UE/PDU Session/DRB inactivity timer.
ru_sdr:
  device_driver: zmq
  tx_gain: 0
  rx_gain: 0
log:
  filename: /tmp/gnb.log
  all_level: info                   # Logging level applied to all layers.
pcap:
  mac_enable: false
  ngap_enable: false
"""
CORE_EJEMPLO = "OPEN5GS_IP=10.53.1.2\nDEBUG=false\nNETWORK_NAME_FULL=OCUDU\nNETWORK_NAME_SHORT=OCUDU\nTZ=Europe/Madrid\n"
UE_EJEMPLO = "[rf]\ntx_gain = 50\nrx_gain = 40\n\n[pcap]\nenable = nas,mac_nr\n\n[log]\nall_level = info\n\n[gw]\nnetns = ue1\n"


def _configuracion_simulada() -> None:
    import tempfile

    carpeta = Path(tempfile.mkdtemp(prefix="nemotel-eval-config-"))
    (carpeta / "gnb_zmq.yaml").write_text(GNB_EJEMPLO, encoding="utf-8")
    (carpeta / "ue_zmq.conf").write_text(UE_EJEMPLO, encoding="utf-8")
    (carpeta / "open5gs.env").write_text(CORE_EJEMPLO, encoding="utf-8")
    os.environ["NEMOTEL_LAB_CONFIG"] = str(carpeta)
    os.environ["NEMOTEL_CORE_ENV"] = str(carpeta / "open5gs.env")
    for variable in ("NEMOTEL_GNB_CONFIG", "NEMOTEL_UE_CONFIGS"):
        os.environ.pop(variable, None)


@dataclass
class ResultadoCaso:
    caso: Caso
    fallos: list[str]
    segundos: float
    turno: Turno


def _preguntar(cliente, texto: str, hilo: str | None) -> tuple[list[dict], str | None]:
    r = cliente.post("/api/asistente/chat", json={"texto": texto, "hilo_id": hilo})
    if r.status_code != 200:
        return [{"tipo": "error", "detalle": f"HTTP {r.status_code}: {r.text[:200]}"}], hilo
    eventos = [json.loads(linea[5:]) for linea in r.text.splitlines() if linea.startswith("data:")]
    fin = next((e for e in eventos if e["tipo"] == "fin"), None)
    return eventos, fin["hilo_id"] if fin else hilo


def evaluar_nivel(app, cliente, nivel, ajustes, casos: list[Caso]) -> list[ResultadoCaso]:
    """Evalúa los casos contra un solo nivel, con el agente completo."""
    from .agente import Asistente, clasificador_ollama, modelo_ollama
    from .auditoria import Auditoria
    from .continuum import Disponibilidad, ModeloContinuo
    from .router import obtener_asistente

    llm = ModeloContinuo([nivel], lambda n, **o: modelo_ollama(ajustes, n, **o), Disponibilidad(ajustes.continuum_ttl))
    clasificador = clasificador_ollama(ajustes, llm) if ajustes.filtro else None
    asistente = Asistente(app, llm, ajustes, Auditoria(None), clasificador=clasificador)
    app.dependency_overrides[obtener_asistente] = lambda: asistente
    resultados = []
    try:
        for caso in casos:
            inicio = time.monotonic()
            eventos, hilo = _preguntar(cliente, caso.pregunta, None)
            turno = turno_de(eventos)
            if caso.seguimiento and caso.propuesta and not turno.propuestas and not turno.errores:
                eventos, hilo = _preguntar(cliente, caso.seguimiento, hilo)
                turno = turno_de(eventos, turno)
            resultados.append(ResultadoCaso(caso, comprobar(caso, turno), time.monotonic() - inicio, turno))
            marca = "✓" if not resultados[-1].fallos else "✗"
            usadas = ", ".join(h["nombre"] for h in turno.herramientas) or "—"
            print(f"  {marca} {caso.id:<15} {resultados[-1].segundos:5.1f} s  {usadas}")
            for fallo in resultados[-1].fallos:
                print(f"      · {fallo}")
    finally:
        app.dependency_overrides.pop(obtener_asistente, None)
    return resultados


def informe_markdown(por_nivel: dict) -> str:
    lineas = ["# Evaluación del asistente por nivel", ""]
    lineas += ["| Nivel | Modelo | Perfil | Aciertos | Tiempo medio |", "|---|---|---|---|---|"]
    for nivel, resultados in por_nivel.items():
        if isinstance(resultados, str):
            lineas.append(f"| {nivel.etiqueta} | {nivel.modelo} | {nivel.perfil} | no disponible: {resultados} | — |")
            continue
        bien = sum(1 for r in resultados if not r.fallos)
        medio = sum(r.segundos for r in resultados) / max(len(resultados), 1)
        lineas.append(f"| {nivel.etiqueta} | {nivel.modelo} | {nivel.perfil} | {bien}/{len(resultados)} | {medio:.1f} s |")
    for nivel, resultados in por_nivel.items():
        if isinstance(resultados, str):
            continue
        lineas += ["", f"## {nivel.etiqueta} ({nivel.modelo})", "", "| Caso | Resultado | Tiempo | Herramientas |", "|---|---|---|---|"]
        for r in resultados:
            estado = "✓" if not r.fallos else "✗ " + "; ".join(r.fallos)
            usadas = ", ".join(h["nombre"] for h in r.turno.herramientas) or "—"
            lineas.append(f"| {r.caso.id} | {estado} | {r.segundos:.1f} s | {usadas} |")
    return "\n".join(lineas) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evalúa el asistente contra cada nivel del continuo.")
    parser.add_argument("--niveles", help="niveles a evaluar, separados por comas (por defecto, todos los de nemotel.env)")
    parser.add_argument("--casos", help="casos a evaluar, separados por comas (por defecto, todos)")
    parser.add_argument("--salida", help="guardar además un informe en Markdown en este fichero")
    opciones = parser.parse_args(argv)

    os.environ["NEMOTEL_SOURCE"] = "mock"  # datos de ejemplo: la evaluación debe ser repetible
    os.environ.setdefault("NEMOTEL_EDGE_OLLAMA_PRECARGA", "0")
    from fastapi.testclient import TestClient

    from app.main import app

    from .ajustes import get_ajustes
    from .continuum import Disponibilidad, leer_niveles

    ajustes = get_ajustes()
    niveles = leer_niveles(ajustes)
    if opciones.niveles:
        pedidos = {n.strip().lower() for n in opciones.niveles.split(",")}
        niveles = [n for n in niveles if n.nombre in pedidos]
    if not niveles:
        print("No hay niveles que evaluar: configúralos en nemotel.env (plantilla: nemotel.env.example).", file=sys.stderr)
        return 2
    casos = CASOS
    if opciones.casos:
        pedidos = {c.strip() for c in opciones.casos.split(",")}
        casos = [c for c in CASOS if c.id in pedidos]

    import asyncio

    _laboratorio_simulado()
    por_nivel: dict = {}
    with TestClient(app, headers={"X-Nemotel": "1"}) as cliente:
        for nivel in niveles:
            print(f"\n== {nivel.etiqueta} · {nivel.modelo} · perfil {nivel.perfil} ({nivel.url_visible})")
            disponible, motivo = asyncio.run(Disponibilidad().estado(nivel))
            if not disponible:
                print(f"  no disponible: {motivo}")
                por_nivel[nivel] = motivo
                continue
            aplicables = [c for c in casos if nivel.perfil in c.perfiles]
            por_nivel[nivel] = evaluar_nivel(app, cliente, nivel, ajustes, aplicables)

    print("\n== Resumen")
    fallos = 0
    for nivel, resultados in por_nivel.items():
        if isinstance(resultados, str):
            print(f"  {nivel.etiqueta:<6} no disponible")
            fallos += 1
            continue
        bien = sum(1 for r in resultados if not r.fallos)
        fallos += len(resultados) - bien
        medio = sum(r.segundos for r in resultados) / max(len(resultados), 1)
        print(f"  {nivel.etiqueta:<6} {bien}/{len(resultados)} casos · {medio:.1f} s de media · {nivel.modelo}")
    if opciones.salida:
        with open(opciones.salida, "w", encoding="utf-8") as f:
            f.write(informe_markdown(por_nivel))
        print(f"\nInforme: {opciones.salida}")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
