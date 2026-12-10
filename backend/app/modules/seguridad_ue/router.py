"""Módulo Seguridad UE. Rutas montadas bajo /api/seguridad_ue.

De dónde salen los datos lo decide NEMOTEL_SOURCE, como en Salud:
  - «mock»: collectors/mock.py (no necesita laboratorio). El historial vive solo en memoria.
  - «real»: collectors/real.py: tráfico por UE del WebSocket del gNB, registros de ue.log e
    historial en SQLite (historial.py). Las sesiones que guarda lab.sh (archivo.py) también
    pasan al historial, y sus ficheros se pueden leer desde la pantalla.
El juicio (riesgo, estado, recomendación) lo hace siempre reglas.py.

Las rutas con efecto real (control del laboratorio, simulador y acciones sobre un UE) además:
  - solo funcionan con datos reales, NEMOTEL_SEGURIDAD_CONTROL=1 y el backend con sudo
    (laboratorio.py); si no, responden 403 con el motivo;
  - solo se aceptan desde este mismo equipo (127.0.0.1, localhost o ::1) y con la cabecera
    `X-Nemotel: 1`, que una web ajena no puede enviar sin permiso (CORS). Así ninguna página
    abierta en el navegador puede parar el gNB por su cuenta;
  - se ejecutan al pulsar el botón (la aprobación explícita del operador) y quedan en el historial.
"""

import threading
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request

from ...core.config import get_settings
from ...core.seguridad import _nombre_host, proteger  # noqa: F401  (_nombre_host: lo usan las pruebas)
from . import reglas
from .ajustes import diagnostico, fichero_env, get_ajustes
from .archivo import Archivo, fin_de_sesion
from .collectors import mock
from .historial import Historial as BaseDeDatos
from .laboratorio import Laboratorio, NoPermitido, NoPosible, Ocupado
from .schemas import (
    UE,
    Accion,
    AccionLab,
    AjusteLab,
    ConfiguracionLab,
    Direccion,
    EstadoControl,
    EstadoModo,
    EstadoSeguridad,
    Historial,
    LineasFichero,
    Modo,
    Observacion,
    Panorama,
    Protocolo,
    Regla,
    Respuesta,
    Secuencias,
    SesionesGuardadas,
    SesionGuardada,
)

router = APIRouter()

DESCRIPCION_MODO = {
    Modo.avisar: "Solo avisar: se señalan los UEs sospechosos, sin proponer acciones con efecto.",
    Modo.semiautomatico: "Semiautomático: las acciones de mitigación quedan en espera de la aprobación del operador.",
    Modo.automatico: "Automático: las acciones se aplicarían solas, visibles en el registro y reversibles.",
}

ETIQUETA = {
    EstadoSeguridad.normal: "normal",
    EstadoSeguridad.observacion: "en observación",
    EstadoSeguridad.sospechoso: "sospechoso",
    EstadoSeguridad.bloqueado: "bloqueado",
    EstadoSeguridad.sin_datos: "sin datos",
}

ACCIONES_LAB = frozenset({Accion.limitar, Accion.bloquear, Accion.liberar})

# Modo elegido por el operador. Vive en memoria: al reiniciar el servidor vuelve a semiautomático.
_modo = {"actual": Modo.semiautomatico}
_cerrojo = threading.Lock()


def modo_actual() -> Modo:
    with _cerrojo:
        return _modo["actual"]


def _estado_modo(modo: Modo) -> EstadoModo:
    return EstadoModo(modo=modo, descripcion=DESCRIPCION_MODO[modo])


# --- Contexto: fuente, historial y laboratorio (se crean al primer uso) ------------------------


class Contexto:
    def __init__(self):
        ajustes = get_ajustes()
        settings = get_settings()
        self.real = settings.source == "real"
        self.source = "real" if self.real else mock.SOURCE
        self.historial = BaseDeDatos(ajustes.db if self.real else None)
        self.archivo = Archivo(ajustes.archivo)
        self._importadas: dict[str, int] = {}  # sesión guardada → intentos ya pasados al historial
        self.lab = Laboratorio(ajustes, self.historial, datos_reales=self.real)
        self.colector = None
        self.fuente = None
        if self.real:
            from .collectors.gnb_ues import ColectorUEs
            from .collectors.real import FuenteReal

            self.colector = ColectorUEs(settings.gnb_ws_url)
            self.colector.iniciar()
            self.fuente = FuenteReal(ajustes, self.colector, self.historial, limitado=self.lab.limitado)
        else:
            for imsi, intento in mock.intentos_ejemplo():
                self.historial.guardar_intentos([intento], imsi)
            for secuencia in mock.secuencias_ejemplo():
                self.historial.guardar_secuencia(secuencia)
        self._cerrojo_fuente = threading.Lock()
        self._cerrojo_estados = threading.Lock()
        self._ultimo_estado: dict[str, EstadoSeguridad] = {}

    def observaciones(self, ahora: datetime) -> tuple[list[Observacion], list[str]]:
        if self.fuente is None:
            return mock.observaciones(ahora), []
        with self._cerrojo_fuente:
            return self.fuente.observaciones(ahora), list(self.fuente.avisos)

    def disponibles(self) -> tuple[frozenset[Accion], str]:
        """Las acciones que se pueden ejecutar ahora y, si no hay ninguna, por qué."""
        motivo = self.lab.motivo_desactivado()
        return (frozenset(), motivo) if motivo else (ACCIONES_LAB, reglas.NOTA_ACCIONES)

    def anotar_cambios(self, ues: list[UE]) -> None:
        """Guarda en el historial cada cambio de clasificación de un UE (y los UEs que aparecen
        ya en observación, sospechosos o bloqueados)."""
        with self._cerrojo_estados:
            for ue in ues:
                antes = self._ultimo_estado.get(ue.id)
                self._ultimo_estado[ue.id] = ue.seguridad
                if antes is ue.seguridad:
                    continue
                if antes is None and ue.seguridad in (EstadoSeguridad.normal, EstadoSeguridad.sin_datos):
                    continue
                motivos = "; ".join(f.titulo for f in ue.factores)
                detalle = f"{ETIQUETA[antes] if antes else 'aparece'} → {ETIQUETA[ue.seguridad]}"
                self.historial.evento("estado", detalle + (f" ({motivos})" if motivos else ""), ue=ue.id)

    def importar_sesiones(self) -> None:
        """Pasa al historial los intentos de registro de las sesiones guardadas (solo con datos
        reales: con datos de ejemplo el historial es de ejemplo). No duplica los que ya estaban."""
        if not self.real:
            return
        for sesion in self.archivo.ids():
            intentos = self.archivo.resumen(sesion).intentos
            if self._importadas.get(sesion) != len(intentos):
                self.historial.guardar_intentos(intentos, self.archivo.imsi(sesion))
                self._importadas[sesion] = len(intentos)

    def cerrar(self) -> None:
        if self.colector is not None:
            self.colector.detener()


_contexto: dict[str, Contexto | None] = {"actual": None}
_cerrojo_contexto = threading.Lock()


def contexto() -> Contexto:
    with _cerrojo_contexto:
        if _contexto["actual"] is None:
            _contexto["actual"] = Contexto()
        return _contexto["actual"]


def reiniciar_contexto() -> None:
    """Olvida fuente, historial y laboratorio: el siguiente uso los crea con los ajustes de entonces."""
    with _cerrojo_contexto:
        if _contexto["actual"] is not None:
            _contexto["actual"].cerrar()
        _contexto["actual"] = None


# --- Protección de las rutas con efecto ---------------------------------------------------------

# proteger() vive en app/core/seguridad.py para que la usen todos los módulos con acciones
# (Seguridad UE y Asistente). Se importa arriba; _nombre_host se reexporta para las pruebas.


def _ejecutar(funcion) -> Respuesta:
    try:
        return Respuesta(ok=True, mensaje=funcion())
    except NoPermitido as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except (Ocupado, NoPosible) as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


# --- Detección ---------------------------------------------------------------------------------


@router.get("/panorama", response_model=Panorama)
def panorama() -> Panorama:
    """Todos los UEs evaluados, el resumen por clasificación, el modo y las acciones disponibles."""
    c = contexto()
    ahora = datetime.now(timezone.utc)
    observaciones, avisos = c.observaciones(ahora)
    disponibles, motivo = c.disponibles()
    resultado = reglas.panorama(observaciones, modo_actual(), c.source, ahora, disponibles, motivo, avisos)
    c.anotar_cambios(resultado.ues)
    return resultado


@router.get("/ues/{ue_id}", response_model=UE)
def ue(ue_id: str) -> UE:
    """Un UE evaluado. Si no existe, responde 404 con un mensaje claro."""
    c = contexto()
    observaciones, _avisos = c.observaciones(datetime.now(timezone.utc))
    for obs in observaciones:
        if obs.id == ue_id:
            return reglas.evaluar(obs, modo_actual(), c.source, *c.disponibles())
    raise HTTPException(status_code=404, detail=f"UE '{ue_id}' no encontrado")


@router.get("/reglas", response_model=list[Regla])
def lista_reglas() -> list[Regla]:
    """Las reglas de detección y sus umbrales."""
    return reglas.REGLAS


@router.get("/modo", response_model=EstadoModo)
def ver_modo() -> EstadoModo:
    return _estado_modo(modo_actual())


@router.post("/modo", response_model=EstadoModo)
def cambiar_modo(modo: Modo) -> EstadoModo:
    """Cambia la política de mitigación: /modo?modo=avisar|semiautomatico|automatico.

    Solo cambia cómo se tramitan las recomendaciones; no ejecuta ninguna acción.
    """
    with _cerrojo:
        anterior, _modo["actual"] = _modo["actual"], modo
    if anterior is not modo:
        contexto().historial.evento("control", f"Política de mitigación: {DESCRIPCION_MODO[modo].split(':')[0]}")
    return _estado_modo(modo)


# --- Historial -------------------------------------------------------------------------------


@router.get("/historial", response_model=Historial)
def historial(limite: int = 50) -> Historial:
    """Los últimos intentos de registro del UE y los últimos eventos (cambios de clasificación y
    acciones ejecutadas: el registro de auditoría), de más reciente a más antiguo."""
    c = contexto()
    c.importar_sesiones()
    datos = c.historial
    if not datos.disponible:
        return Historial(disponible=False, motivo=datos.motivo)
    limite = max(1, min(limite, 500))
    return Historial(disponible=True, registros=datos.registros(limite), eventos=datos.eventos(limite))


# --- Sesiones guardadas por lab.sh --------------------------------------------------------------


@router.get("/sesiones", response_model=SesionesGuardadas)
def sesiones() -> SesionesGuardadas:
    """Las sesiones del laboratorio que guardó lab.sh, de la más reciente a la más antigua, con
    sus ficheros y un resumen de su ue.log."""
    archivo = contexto().archivo
    lista = []
    for sesion in archivo.ids():
        resumen = archivo.resumen(sesion)
        lista.append(
            SesionGuardada(
                id=sesion,
                fin=fin_de_sesion(sesion),
                ficheros=[{"nombre": n, "bytes": b} for n, b in archivo.ficheros(sesion)],
                registros=len(resumen.intentos),
                fallos=sum(1 for i in resumen.intentos if not i.ok),
                problemas=resumen.problemas,
            )
        )
    return SesionesGuardadas(carpeta=str(archivo.carpeta), existe=archivo.carpeta.is_dir(), sesiones=lista)


@router.get("/sesiones/{sesion}/{fichero}", response_model=LineasFichero)
def lineas_fichero(
    sesion: str, fichero: str, buscar: str = "", problemas: bool = False, limite: int = 500
) -> LineasFichero:
    """Las últimas líneas de un fichero de una sesión guardada: todas, las que contienen
    `buscar` o solo errores y avisos (`problemas=true`)."""
    resultado = contexto().archivo.lineas(sesion, fichero, buscar, problemas, max(1, min(limite, 5000)))
    if resultado is None:
        raise HTTPException(status_code=404, detail=f"Fichero '{fichero}' de la sesión '{sesion}' no encontrado")
    lineas, total = resultado
    return LineasFichero(sesion=sesion, fichero=fichero, total=total, lineas=lineas)


# --- Laboratorio: configuración, control, simulador y acciones ---------------------------------


@router.get("/configuracion", response_model=ConfiguracionLab)
def configuracion() -> ConfiguracionLab:
    """Qué rutas, ejecutables y nombres usa el laboratorio, de dónde salen (nemotel.env o búsqueda
    en los sitios habituales) y, si algo falta, dónde se ha buscado y qué variable fijar."""
    ajustes = [AjusteLab(**fila) for fila in diagnostico(get_ajustes())]
    faltan = sum(1 for a in ajustes if a.estado == "critical")  # Estado es un str Enum
    return ConfiguracionLab(fichero_env=fichero_env(), faltan=faltan, ajustes=ajustes)



@router.get("/control", response_model=EstadoControl)
def estado_control() -> EstadoControl:
    """Si el control está activado y, con datos reales, qué está en marcha (core, gNB, N2, UE)."""
    return contexto().lab.estado()


@router.get("/secuencias", response_model=Secuencias)
def secuencias(limite: int = 10) -> Secuencias:
    """Las últimas secuencias de arranque con el tiempo de cada paso y el total (T24), de la más
    reciente a la más antigua. La primera es la que enseña el panel hasta el siguiente intento."""
    datos = contexto().historial
    if not datos.disponible:
        return Secuencias(disponible=False)
    return Secuencias(disponible=True, secuencias=datos.secuencias(max(1, min(limite, 100))))


@router.post("/control/{accion}", response_model=Respuesta)
def controlar(accion: AccionLab, request: Request) -> Respuesta:
    """Arranca, para o reinicia una pieza del laboratorio, en segundo plano (ver GET /control)."""
    proteger(request)
    lab = contexto().lab
    return _ejecutar(lambda: lab.controlar(accion))


@router.post("/simulador", response_model=Respuesta)
def simular(
    request: Request,
    direccion: Direccion = Direccion.subida,
    protocolo: Protocolo = Protocolo.udp,
    mbps: int = 20,
    segundos: int = 60,
) -> Respuesta:
    """Genera tráfico iperf3 entre el UE y el equipo. UDP de subida es el ataque de prueba
    (inundación) que debe marcar la regla de exceso de subida."""
    proteger(request)
    lab = contexto().lab
    return _ejecutar(lambda: lab.simular(direccion, protocolo, mbps, segundos))


@router.post("/simulador/parar", response_model=Respuesta)
def parar_simulador(request: Request) -> Respuesta:
    proteger(request)
    lab = contexto().lab
    return _ejecutar(lab.parar_simulacion)


@router.post("/acciones/{accion}", response_model=Respuesta)
def accionar(accion: Accion, ue: str, request: Request, forzar: bool = False) -> Respuesta:
    """Ejecuta sobre un UE la acción que se le recomienda ahora mismo (/acciones/bloquear?ue=…).

    Solo se acepta la recomendación vigente y ejecutable: si ha cambiado desde que se pintó la
    pantalla, se rechaza con 409 en vez de hacer otra cosa.

    Con `forzar=true` se acepta también una acción que las reglas no recomiendan ahora, porque el
    operador la ha confirmado expresamente (lo usa el Asistente). Sigue haciendo falta todo lo demás:
    el control activado, que la política no sea «solo avisar» y que sea el UE del laboratorio. Queda
    en el historial como forzada.
    """
    proteger(request)
    c = contexto()
    modo = _comprobar_que_se_puede_actuar(c)
    obs, evaluado = _ue_evaluado(c, modo, ue)
    rec = evaluado.recomendacion
    actual = rec.accion.value if rec else "ninguna"
    recomendada = _admitir_accion(accion, forzar, obs, rec, actual)

    motivo = _motivo_de_la_accion(evaluado, rec, recomendada, actual)
    if not recomendada:
        c.historial.evento("accion", f"{accion.value} forzado por el operador (recomendación: {actual})", ue=ue)
    return _aplicar_accion(c, accion, ue, obs, motivo)


def _comprobar_que_se_puede_actuar(c: Contexto) -> Modo:
    """Control activado y política que no sea «solo avisar». Devuelve el modo vigente."""
    desactivado = c.lab.motivo_desactivado()
    if desactivado:
        raise HTTPException(status_code=403, detail=desactivado)
    modo = modo_actual()
    if modo is Modo.avisar:
        raise HTTPException(status_code=409, detail=reglas.NOTA_MODO_AVISAR)
    return modo


def _ue_evaluado(c: Contexto, modo: Modo, ue: str):
    """El UE pedido, tal como lo ven ahora las fuentes, y su evaluación por las reglas."""
    observaciones, _avisos = c.observaciones(datetime.now(timezone.utc))
    obs = next((o for o in observaciones if o.id == ue), None)
    if obs is None:
        raise HTTPException(status_code=404, detail=f"UE '{ue}' no encontrado")
    return obs, reglas.evaluar(obs, modo, c.source, *c.disponibles())


def _admitir_accion(accion: Accion, forzar: bool, obs, rec, actual: str) -> bool:
    """True si la acción es la recomendada; False si se acepta como forzada. Si no procede, 409."""
    if rec is not None and rec.accion is accion:
        if not rec.ejecutable:
            raise HTTPException(status_code=409, detail=rec.nota or "Esta acción no se puede ejecutar ahora.")
        return True
    if not forzar:
        raise HTTPException(
            status_code=409,
            detail=f"Ahora no se recomienda «{accion.value}» para este UE (recomendación actual: {actual}).",
        )
    # Forzada: las mismas condiciones que hacen ejecutable una recomendación, salvo la recomendación
    if accion is Accion.vigilar:
        raise HTTPException(status_code=409, detail="«vigilar» no es una acción que se ejecute.")
    if not obs.controlable:
        raise HTTPException(status_code=409, detail=reglas.NOTA_NO_CONTROLABLE)
    return False


def _motivo_de_la_accion(evaluado, rec, recomendada: bool, actual: str) -> str:
    motivo = "; ".join(f.titulo for f in evaluado.factores) or (rec.motivo if rec else "")
    if recomendada:
        return motivo
    return f"forzado por el operador; las reglas recomendaban: {actual}" + (f" ({motivo})" if motivo else "")


def _aplicar_accion(c: Contexto, accion: Accion, ue: str, obs, motivo: str) -> Respuesta:
    if accion is Accion.limitar:
        return _ejecutar(lambda: c.lab.limitar(ue, obs.imsi))
    if accion is Accion.bloquear:
        return _ejecutar(lambda: c.lab.bloquear(ue, obs.imsi, obs.rnti, motivo))
    return _ejecutar(lambda: c.lab.liberar(ue, obs.imsi))
