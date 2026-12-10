"""Historial del módulo en SQLite: registros del UE, eventos y UEs bloqueados.

Cuatro tablas:
  - registros: cada intento de registro leído de ue.log. Así no se pierden cuando srsue
    vuelve a arrancar y sobrescribe su log.
  - eventos: cambios de clasificación de un UE (normal → sospechoso…) y toda acción ejecutada
    desde el módulo (registro de auditoría: qué, sobre quién, cuándo y con qué resultado).
  - bloqueados: UEs bloqueados, por IMSI, para que sigan apareciendo aunque ya no estén en la celda.

Trazabilidad: cada intento de registro guarda las líneas de ue.log de sus hitos, y cada evento sus
evidencias (los factores que cambiaron la clasificación, con sus líneas o muestras, o las órdenes que
ejecutó una acción y lo que respondieron). Se guardan al ocurrir, así que siguen valiendo aunque el log
se sobrescriba. Las secuencias de arranque (T24) las lleva el módulo Laboratorio.

Con datos de ejemplo (mock) el historial vive solo en memoria (ruta None), para no mezclarlo
con el del laboratorio.

Si la base de datos no se puede abrir (por ejemplo, la creó root con sudo y ahora el backend corre
sin sudo), el historial queda desactivado con su motivo y el resto del módulo sigue funcionando.
"""

import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

ESQUEMA = """
CREATE TABLE IF NOT EXISTS registros (
    inicio TEXT PRIMARY KEY,   -- UTC ISO con Z
    ok INTEGER NOT NULL,
    causa TEXT NOT NULL,
    rnti TEXT,
    ip TEXT,
    imsi TEXT,
    duracion_s REAL NOT NULL,
    fases TEXT NOT NULL,       -- JSON [[nombre, segundos], ...]
    evidencias TEXT NOT NULL DEFAULT '[]'  -- JSON [Evidencia, ...] (core/evidencia.py)
);
CREATE TABLE IF NOT EXISTS eventos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    tipo TEXT NOT NULL,        -- estado | accion | simulador | control
    ue TEXT,
    detalle TEXT NOT NULL,
    resultado TEXT NOT NULL,   -- ok | error | info
    evidencias TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS bloqueados (
    imsi TEXT PRIMARY KEY,
    rnti TEXT,
    ts TEXT NOT NULL,
    motivo TEXT NOT NULL
);
"""


def _iso(momento: datetime) -> str:
    if momento.tzinfo is None:
        momento = momento.replace(tzinfo=timezone.utc)
    return momento.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _migrar(conexion: sqlite3.Connection) -> None:
    """Una base de datos de antes de la trazabilidad: se le añade la columna de evidencias (vacía)."""
    for tabla in ("registros", "eventos"):
        columnas = {f[1] for f in conexion.execute(f"PRAGMA table_info({tabla})")}
        if "evidencias" not in columnas:
            conexion.execute(f"ALTER TABLE {tabla} ADD COLUMN evidencias TEXT NOT NULL DEFAULT '[]'")


def _json_evidencias(evidencias) -> str:
    return json.dumps([e.model_dump(mode="json", exclude_none=True) if hasattr(e, "model_dump") else e for e in evidencias or []])


class Historial:
    def __init__(self, ruta: Path | None, reloj=lambda: datetime.now(timezone.utc)):
        self._ruta = Path(ruta) if ruta is not None else None
        self._reloj = reloj
        self._cerrojo = threading.Lock()
        self._conexion: sqlite3.Connection | None = None
        self.motivo: str | None = None  # por qué no está disponible, si no lo está

    # --- conexión ---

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
            _migrar(conexion)
            conexion.commit()
            self._conexion = conexion
            self._devolver_al_usuario()
        except (OSError, sqlite3.Error) as error:
            self.motivo = f"No se puede usar {self._ruta}: {error}"
        return self._conexion

    def _devolver_al_usuario(self) -> None:
        """Con sudo, el fichero lo crea root: se le devuelve al usuario que lanzó sudo para que
        el backend pueda seguir usándolo después sin sudo."""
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

    # --- registros ---

    def guardar_intentos(self, intentos, imsi: str | None) -> None:
        """Guarda los intentos terminados; los que ya estaban (misma hora de inicio) se ignoran."""
        for i in intentos:
            duracion = round(sum(s for _n, s in i.fases), 2)
            self._ejecutar(
                "INSERT OR IGNORE INTO registros (inicio, ok, causa, rnti, ip, imsi, duracion_s, fases, evidencias) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (_iso(i.inicio), int(i.ok), i.causa, i.rnti, i.ip, imsi, duracion, json.dumps(i.fases),
                 _json_evidencias(getattr(i, "evidencias", []))),
            )

    def registros(self, limite: int = 50) -> list[dict]:
        filas = self._ejecutar(
            "SELECT inicio, ok, causa, rnti, ip, imsi, duracion_s, fases, evidencias FROM registros "
            "ORDER BY inicio DESC LIMIT ?", (limite,))
        return [
            {
                "inicio": f[0],
                "ok": bool(f[1]),
                "causa": f[2] or None,
                "rnti": f[3],
                "ip": f[4],
                "imsi": f[5],
                "duracion_s": f[6],
                "fases": [{"nombre": n, "segundos": s} for n, s in json.loads(f[7])],
                "evidencias": json.loads(f[8] or "[]"),
            }
            for f in filas
        ]

    # --- eventos (cambios de estado y auditoría de acciones) ---

    def evento(self, tipo: str, detalle: str, ue: str | None = None, resultado: str = "info", evidencias=()) -> None:
        self._ejecutar(
            "INSERT INTO eventos (ts, tipo, ue, detalle, resultado, evidencias) VALUES (?, ?, ?, ?, ?, ?)",
            (_iso(self._reloj()), tipo, ue, detalle, resultado, _json_evidencias(evidencias)),
        )

    def eventos(self, limite: int = 50) -> list[dict]:
        filas = self._ejecutar(
            "SELECT ts, tipo, ue, detalle, resultado, evidencias FROM eventos ORDER BY id DESC LIMIT ?", (limite,)
        )
        return [{"ts": f[0], "tipo": f[1], "ue": f[2], "detalle": f[3], "resultado": f[4],
                 "evidencias": json.loads(f[5] or "[]")} for f in filas]

    # --- UEs bloqueados ---

    def bloquear(self, imsi: str, rnti: str | None, motivo: str) -> None:
        self._ejecutar(
            "INSERT OR REPLACE INTO bloqueados VALUES (?, ?, ?, ?)", (imsi, rnti, _iso(self._reloj()), motivo)
        )

    def liberar(self, imsi: str) -> None:
        self._ejecutar("DELETE FROM bloqueados WHERE imsi = ?", (imsi,))

    def bloqueados(self) -> list[dict]:
        filas = self._ejecutar("SELECT imsi, rnti, ts, motivo FROM bloqueados ORDER BY ts")
        return [{"imsi": f[0], "rnti": f[1], "ts": f[2], "motivo": f[3]} for f in filas]

    def esta_bloqueado(self, imsi: str | None) -> bool:
        return bool(imsi) and bool(self._ejecutar("SELECT 1 FROM bloqueados WHERE imsi = ?", (imsi,)))
