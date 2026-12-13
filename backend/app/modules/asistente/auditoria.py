"""Registro de propuestas del Asistente en SQLite: qué propuso el modelo, qué decidió el operador
y qué pasó al ejecutarlo. Es el registro de auditoría del módulo.

Mismo patrón que seguridad_ue/historial.py: con datos de ejemplo (ruta None) vive en memoria; si la
base de datos no se puede abrir, queda desactivada con su motivo y el asistente sigue funcionando.
"""

import json
import os
import sqlite3
import threading
from pathlib import Path

from .schemas import EstadoPropuesta, PasoPlan, Propuesta

ESQUEMA = """
CREATE TABLE IF NOT EXISTS propuestas (
    id TEXT PRIMARY KEY,
    hilo_id TEXT NOT NULL,
    herramienta TEXT NOT NULL,
    titulo TEXT NOT NULL,
    parametros TEXT NOT NULL,   -- JSON
    riesgo TEXT NOT NULL,
    revertible INTEGER NOT NULL,
    estado TEXT NOT NULL,       -- propuesta | rechazada | aplicada | fallida
    ts TEXT NOT NULL,           -- UTC ISO
    resultado TEXT,
    aviso TEXT,                 -- p. ej. acción forzada que las reglas no recomiendan
    verificacion TEXT,          -- verificada | no_verificada | error | sin_verificar
    verificacion_detalle TEXT,
    pasos TEXT,                 -- JSON: los pasos de un plan con su estado
    diff TEXT                   -- cambio de configuración: el diff aprobado
);
"""

COLUMNAS = (
    "id, hilo_id, herramienta, titulo, parametros, riesgo, revertible, estado, ts, resultado, aviso, "
    "verificacion, verificacion_detalle, pasos, diff"
)


def _pasos_json(pasos: list[PasoPlan] | None) -> str | None:
    return json.dumps([p.model_dump() for p in pasos], ensure_ascii=False) if pasos else None


class Auditoria:
    def __init__(self, ruta: Path | None):
        self._ruta = Path(ruta) if ruta is not None else None
        self._cerrojo = threading.Lock()
        self._conexion: sqlite3.Connection | None = None
        self.motivo: str | None = None

    def _db(self) -> sqlite3.Connection | None:
        if self._conexion is not None or self.motivo is not None:
            return self._conexion
        try:
            if self._ruta is None:
                conexion = sqlite3.connect(":memory:", check_same_thread=False)
            else:
                self._ruta.parent.mkdir(parents=True, exist_ok=True)
                conexion = sqlite3.connect(self._ruta, check_same_thread=False)
            conexion.executescript(ESQUEMA)
            # Bases de datos creadas antes de existir estas columnas
            columnas = {fila[1] for fila in conexion.execute("PRAGMA table_info(propuestas)")}
            for nueva in ("aviso", "verificacion", "verificacion_detalle", "pasos", "diff"):
                if nueva not in columnas:
                    conexion.execute(f"ALTER TABLE propuestas ADD COLUMN {nueva} TEXT")
            conexion.commit()
            self._conexion = conexion
            self._devolver_al_usuario()
        except (OSError, sqlite3.Error) as error:
            self.motivo = f"No se puede usar {self._ruta}: {error}"
        return self._conexion

    def _devolver_al_usuario(self) -> None:
        """Con sudo, el fichero lo crea root: se devuelve al usuario que lanzó sudo."""
        uid, gid = os.environ.get("SUDO_UID"), os.environ.get("SUDO_GID")
        if self._ruta is None or not uid or not gid or os.geteuid() != 0:
            return
        try:
            os.chown(self._ruta, int(uid), int(gid))
        except (OSError, ValueError):
            pass

    @property
    def disponible(self) -> bool:
        return self._db() is not None

    def _ejecutar(self, sql: str, args: tuple = ()) -> list[tuple]:
        with self._cerrojo:
            db = self._db()
            if db is None:
                return []
            try:
                filas = db.execute(sql, args).fetchall()
                db.commit()
                return filas
            except sqlite3.Error as error:
                self.motivo = f"Error de la base de datos: {error}"
                self._conexion = None
                return []

    def guardar(self, p: Propuesta) -> None:
        self._ejecutar(
            f"INSERT OR IGNORE INTO propuestas ({COLUMNAS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                p.id,
                p.hilo_id,
                p.herramienta,
                p.titulo,
                json.dumps(p.parametros, ensure_ascii=False),
                p.riesgo.value,
                int(p.revertible),
                p.estado.value,
                p.ts.isoformat(),
                p.resultado,
                p.aviso,
                p.verificacion,
                p.verificacion_detalle,
                _pasos_json(p.pasos),
                p.diff,
            ),
        )

    def decidir(self, propuesta_id: str, estado: EstadoPropuesta, resultado: str | None) -> None:
        self._ejecutar(
            "UPDATE propuestas SET estado = ?, resultado = ? WHERE id = ?", (estado.value, resultado, propuesta_id)
        )

    def verificar(self, propuesta_id: str, estado: str, detalle: str | None) -> None:
        self._ejecutar(
            "UPDATE propuestas SET verificacion = ?, verificacion_detalle = ? WHERE id = ?",
            (estado, detalle, propuesta_id),
        )

    def actualizar_pasos(self, propuesta_id: str, pasos: list[PasoPlan]) -> None:
        self._ejecutar("UPDATE propuestas SET pasos = ? WHERE id = ?", (_pasos_json(pasos), propuesta_id))

    @staticmethod
    def _propuesta(fila: tuple) -> Propuesta:
        (id_, hilo, herramienta, titulo, parametros, riesgo, revertible, estado, ts, resultado, aviso,
         verificacion, verificacion_detalle, pasos, diff) = fila
        return Propuesta(
            id=id_,
            hilo_id=hilo,
            herramienta=herramienta,
            titulo=titulo,
            parametros=json.loads(parametros),
            riesgo=riesgo,
            revertible=bool(revertible),
            estado=estado,
            ts=ts,
            resultado=resultado,
            aviso=aviso,
            verificacion=verificacion,
            verificacion_detalle=verificacion_detalle,
            pasos=json.loads(pasos) if pasos else None,
            diff=diff,
        )

    def obtener(self, propuesta_id: str) -> Propuesta | None:
        filas = self._ejecutar(f"SELECT {COLUMNAS} FROM propuestas WHERE id = ?", (propuesta_id,))
        return self._propuesta(filas[0]) if filas else None

    def listar(self, limite: int = 50) -> list[Propuesta]:
        filas = self._ejecutar(f"SELECT {COLUMNAS} FROM propuestas ORDER BY ts DESC LIMIT ?", (limite,))
        return [self._propuesta(f) for f in filas]
