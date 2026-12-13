# Módulo Seguridad UE

Detecta UEs maliciosos con reglas (exceso de subida, tormenta de señalización, fallos de
registro), explica por qué se marcó cada uno y recomienda qué hacer. Con el laboratorio en
marcha también lo controla: la secuencia del portal de Edison, su simulador de ataques y las
acciones sobre el UE (limitar, bloquear, liberar), todo con historial.

## Qué hace cada fichero

| Fichero | Para qué |
|---|---|
| `schemas.py` | El contrato de la API |
| `reglas.py` | Las reglas, el riesgo, la clasificación y la recomendación |
| `collectors/mock.py` | Datos de ejemplo (`NEMOTEL_SOURCE=mock`) |
| `collectors/gnb_ues.py` | Tráfico por UE del WebSocket de métricas del gNB |
| `collectors/registros_ue.py` | Intentos de registro leídos de `ue.log` (patrones del portal de Edison) |
| `collectors/real.py` | Junta lo anterior en la fuente real (`NEMOTEL_SOURCE=real`) |
| `historial.py` | SQLite: registros del UE, eventos (auditoría) y UEs bloqueados |
| `laboratorio.py` | Control del laboratorio, simulador y acciones; solo con sudo y el control activado |
| `ajustes.py` | Rutas y opciones (`NEMOTEL_*`) |
| `datos/` | La base de datos del historial (no se sube al repositorio) |

## Tres formas de arrancarlo

Desde `backend/`, con el entorno virtual creado (`docs/MODULOS.md`, sección 3):

```bash
# 1. Datos de ejemplo: no necesita laboratorio
NEMOTEL_SOURCE=mock ./.venv/bin/uvicorn app.main:app --port 8000

# 2. Datos reales, solo lectura: el laboratorio ya en marcha (core, gNB y UE)
NEMOTEL_SOURCE=real NEMOTEL_LAB_DIR="$HOME/ARM" ./.venv/bin/uvicorn app.main:app --port 8000

# 3. Datos reales y control del laboratorio (arrancar o parar, simulador, acciones)
sudo env NEMOTEL_SOURCE=real NEMOTEL_SEGURIDAD_CONTROL=1 NEMOTEL_LAB_DIR="$HOME/ARM" \
  NEMOTEL_OCUDU_DOCKER="$HOME/Downloads/ocudu/docker" ./.venv/bin/uvicorn app.main:app --port 8000
```

Después: `http://127.0.0.1:8000/#seguridad-ue`. `NEMOTEL_LAB_DIR` es la carpeta que tiene
`Config/` (con `gnb_zmq.yaml` y `ue_zmq.conf`) y `Logs/`. `$HOME` se expande antes de `sudo`,
así que apunta a vuestra carpeta personal y no a la de root.

| Variable | Por defecto | Para qué |
|---|---|---|
| `NEMOTEL_GNB_CONFIG` | `$NEMOTEL_LAB_DIR/Config/gnb_zmq.yaml` | Configuración del gNB |
| `NEMOTEL_UE_CONFIG` | `$NEMOTEL_LAB_DIR/Config/ue_zmq.conf` | Configuración del UE (de ahí salen el IMSI y el DNN) |
| `NEMOTEL_UE_LOG` | el `filename` de `[log]` de `ue_zmq.conf`, o `Logs/ue.log` | Log de srsue |
| `NEMOTEL_OCUDU_DOCKER` | `~/ocudu/docker`, `~/Downloads/ocudu/docker` o `~/Descargas/ocudu/docker` | Para `docker compose up -d 5gc` |
| `NEMOTEL_GNB_BIN`, `NEMOTEL_SRSUE_BIN` | `gnb`, `srsue` | Ejecutables, si `sudo which gnb srsue` no los encuentra |
| `NEMOTEL_SEGURIDAD_DB` | `datos/seguridad_ue.db` | Base de datos del historial |

## Seguridad de las acciones

- Solo funcionan con datos reales, `NEMOTEL_SEGURIDAD_CONTROL=1` y el backend con `sudo`.
  Sin eso, la pantalla explica por qué y el módulo solo detecta y recomienda.
- Las rutas con efecto solo se aceptan desde el propio equipo (`127.0.0.1`, `localhost`) y con la
  cabecera `X-Nemotel: 1`, que otra web abierta en el navegador no puede enviar.
- Cada acción se ejecuta al pulsar su botón (la aprobación del operador); parar y bloquear piden
  una segunda pulsación. Todo queda en el historial con su resultado.
- `POST /acciones/{accion}?ue=…` solo ejecuta la acción que las reglas recomiendan ahora (si ha cambiado,
  responde 409). Con `&forzar=true` acepta también otra: la usa el Asistente cuando el operador la confirma
  expresamente tras avisarle, y queda en el historial como «forzado por el operador».
- Solo se actúa sobre el UE que lanza el laboratorio (el de `ue_zmq.conf`). Limitar pone una cola
  de 1 Mb/s en su subida (`tc` en `tun_srsue`); bloquear lo para y no deja iniciarlo hasta liberarlo.
- Con ZMQ el UE solo se registra contra un gNB recién arrancado, así que «Iniciar UE» reinicia el
  gNB si hace falta (también uno arrancado a mano en otra terminal).
- El gNB y el UE lanzados desde aquí escriben su consola en `Logs/gnb_consola.log` y
  `Logs/ue_consola.log`. Si se para el backend, pueden pararse con él: páralos antes desde la pantalla.

Cuando exista el servicio compartido de acciones (`docs/MODULOS.md`, sección 10), las acciones
pasarán por él.

## Pruebas

```bash
./.venv/bin/pytest tests/test_seguridad_ue.py tests/test_seguridad_ue_real.py
```

El equipo se simula en las pruebas: no necesitan laboratorio, sudo ni red.
