"""Contrato de la pestaña Mapa (T23, T35): plano, gNB fijo y ruta simulada del UE.

Todo en metros. El movimiento del UE es solo visual: no cambia la potencia ni nada de la radio real.
"""

from datetime import datetime

from pydantic import BaseModel, Field, model_validator


class Rectangulo(BaseModel):
    nombre: str = ""
    x: float
    y: float
    ancho: float = Field(gt=0)
    alto: float = Field(gt=0)
    pasillo: bool = False


class Punto(BaseModel):
    nombre: str = ""
    x: float
    y: float


class Plano(BaseModel):
    ancho_m: float = Field(gt=0)
    alto_m: float = Field(gt=0)
    salas: list[Rectangulo] = Field(default_factory=list)
    muebles: list[Rectangulo] = Field(default_factory=list)
    puertas: list[Punto] = Field(default_factory=list)


class GNB(BaseModel):
    nombre: str = "gNB"
    x: float
    y: float
    detalle: str | None = None
    anillos_m: list[float] = Field(default_factory=lambda: [5.0, 10.0])


class RutaUE(BaseModel):
    nombre: str = "UE"
    detalle: str | None = None
    velocidad_m_s: float = Field(default=1.2, gt=0, le=50)
    ruta: list[Punto] = Field(min_length=2)


class Escenario(BaseModel):
    """Respuesta de GET /api/mapa/escenario (y forma de escenario.yaml)."""

    titulo: str = "Mapa del laboratorio"
    plano: Plano
    gnb: GNB
    ue: RutaUE
    longitud_m: float = 0        # lo calcula el backend: una vuelta completa a la ruta
    periodo_s: float = 0         # lo que tarda una vuelta a esa velocidad
    fichero: str | None = None   # de dónde se ha leído
    nota: str = "Movimiento simulado, solo visual: la potencia y la radio real (ZMQ) no cambian."

    @model_validator(mode="after")
    def _dentro_del_plano(self):
        fuera = [p.nombre or f"({p.x}, {p.y})" for p in [self.gnb, *self.ue.ruta]
                 if not (0 <= p.x <= self.plano.ancho_m and 0 <= p.y <= self.plano.alto_m)]
        if fuera:
            raise ValueError(f"fuera del plano de {self.plano.ancho_m} × {self.plano.alto_m} m: {', '.join(fuera)}")
        return self


class Posicion(BaseModel):
    """Respuesta de GET /api/mapa/posicion: dónde está el UE simulado en un instante."""

    ts: datetime
    x: float
    y: float
    distancia_m: float           # al gNB, en línea recta
    desde: str                   # último punto de la ruta por el que pasó
    hacia: str                   # siguiente punto
    progreso: float              # 0 a 1 dentro de la vuelta
