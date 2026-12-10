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
| `archivo.py` | Sesiones guardadas por `lab.sh` (solo lectura): sus registros pasan al historial y sus ficheros se leen desde la pantalla |
| `lab.sh` | Arranca, para y consulta todo el laboratorio, y guarda los logs de cada sesión |
| `laboratorio.py` | Control del laboratorio, simulador y acciones; solo con sudo y el control activado |
| `secuencia.py` | Secuencia de arranque (T24): cada paso con su marca de tiempo, su duración y el total |
| `ajustes.py` | Rutas y opciones (`NEMOTEL_*`): las busca en los sitios habituales y dice qué falta |
| `datos/` | La base de datos del historial (no se sube al repositorio) |

## Configuración (nativo o máquina virtual)

Las rutas, el usuario, los ejecutables y los nombres de contenedores salen de `nemotel.env` (copia
de `nemotel.env.example`, en la raíz del repositorio), que cargan `scripts/arrancar.sh` y `lab.sh`.
Lo que no se fija se busca solo (`ajustes.py`): `~/ARM` o la carpeta personal, `~/Downloads`,
`~/Descargas` y las carpetas de compilación, siempre en la carpeta del usuario que lanzó `sudo`.
La guía completa, con los comandos para nativo y para VM, está en [`docs/INSTALAR.md`](../../../../docs/INSTALAR.md).

El panel «Configuración del laboratorio» (y `GET /api/seguridad_ue/configuracion`) enseña cada
ajuste, de dónde sale y, si falta, dónde se ha buscado y qué variable poner. Lo mismo en terminal:

```bash
backend/app/modules/seguridad_ue/lab.sh config
```

| Variable | Por defecto | Para qué |
|---|---|---|
| `NEMOTEL_USER` | quien lanzó `sudo`, o el actual | Dueño de las carpetas del laboratorio |
| `NEMOTEL_LAB_DIR` | `~/ARM` si existe, si no la carpeta personal | Carpeta con `Config/` y `Logs/` |
| `NEMOTEL_GNB_CONFIG`, `NEMOTEL_UE_CONFIG` | `<lab>/Config/` o `<lab>/` | `gnb_zmq.yaml` y `ue_zmq.conf` (de ahí salen el IMSI y el DNN) |
| `NEMOTEL_LAB_LOGS` | `<lab>/Logs` | Consolas del gNB y del UE |
| `NEMOTEL_UE_LOG` | el `filename` de `[log]` de `ue_zmq.conf`; `/tmp/ue.log` si no fija ninguno | Log de srsue |
| `NEMOTEL_GNB_LOG` | el `filename` de `log:` de `gnb_zmq.yaml`, o `/tmp/gnb.log` | Log del gNB |
| `NEMOTEL_LAB_ARCHIVO` | `<Logs>/old` | Sesiones guardadas |
| `NEMOTEL_OCUDU_DOCKER` | `~/ocudu/docker`, `~/Downloads/ocudu/docker` o `~/Descargas/ocudu/docker` | `docker compose up -d <servicio>` |
| `NEMOTEL_GNB_BIN`, `NEMOTEL_SRSUE_BIN` | el PATH (y `/usr/local/bin`) o `~/ocudu/build/…`, `~/srsRAN_4G/build/…` | Ejecutables |
| `NEMOTEL_CORE_CONTAINER`, `NEMOTEL_CORE_SERVICE` | `open5gs_5gc`, `5gc` | Contenedor y servicio de compose del core |
| `NEMOTEL_UI_COMPOSE` | `docker-compose.ui.yml` | Compose de Telegraf, InfluxDB y Grafana |
| `NEMOTEL_UE_NETNS` | `ue1` | Espacio de nombres del UE |
| `NEMOTEL_CORE_IP`, `NEMOTEL_HOST_IP`, `NEMOTEL_UE_SUBNET`, `NEMOTEL_UE_GATEWAY`, `NEMOTEL_METRICS_IP` | `10.53.1.2`, `10.53.1.1`, `10.45.0.0/16`, `10.45.1.1`, `172.19.1.1` | Direcciones del laboratorio |
| `NEMOTEL_SEGURIDAD_DB` | `datos/seguridad_ue.db` | Base de datos del historial |
| `NEMOTEL_SEGURIDAD_CONTROL` | `0` | `1` activa el control (con el portal lanzado con `sudo`) |

## Tres formas de arrancarlo

```bash
scripts/arrancar.sh --mock      # 1. datos de ejemplo: no necesita laboratorio
scripts/arrancar.sh             # 2. datos reales, solo lectura: el laboratorio ya en marcha
sudo scripts/arrancar.sh        # 3. datos reales y control (NEMOTEL_SEGURIDAD_CONTROL=1 en nemotel.env)
```

Después: `http://127.0.0.1:8000/#seguridad-ue`.

## lab.sh: el laboratorio con una orden

Se ejecuta como usuario normal (pide la contraseña de sudo una vez). Mejor enlazarlo que copiarlo,
para que siga leyendo el `nemotel.env` del repositorio:

```bash
ln -sf ~/nemotel/backend/app/modules/seguridad_ue/lab.sh ~/ARM/lab.sh
cd ~/ARM
./lab.sh config    # qué rutas, ejecutables y nombres usará, y dónde ha buscado lo que falta
./lab.sh start     # core, Grafana, ruta, espacio de nombres, gNB, UE, ruta del UE y NAT
./lab.sh status
./lab.sh stop      # lo para todo y guarda los logs de la sesión
./lab.sh core      # solo core y Grafana: el gNB y el UE los arranca NEMOTEL (modo 3)
```

Cada sesión se guarda comprimida en `<Logs>/old/<fecha_hora>/` (`ue.log`, el log del gNB, las dos
consolas y una copia de `ue_zmq.conf` y `gnb_zmq.yaml`); se conservan las 50 últimas
(`NEMOTEL_LAB_KEEP`). NEMOTEL lee esa carpeta: los registros de cada sesión pasan al historial aunque
NEMOTEL no estuviera abierto, y en «Sesiones guardadas» se pueden leer los ficheros, buscar en ellos
o ver solo los errores y avisos. Los nombres cortos de antes (`ARM=`, `OCUDU=`, `LOGS=`…) siguen
valiendo: `OCUDU=~/ocudu/docker ./lab.sh start`.

## Levantar todo y detener todo (T15)

Los botones de «Todo» en el panel «Laboratorio» hacen desde el portal lo mismo que `lab.sh start` y
`lab.sh stop`:

- **Levantar todo**: inicia el core si está parado (`docker compose up -d <servicio>` en la carpeta
  de OCUDU, y 10 s para que el AMF abra N2), la red de métricas de Grafana si el gNB la usa y no está
  (`docker compose -f docker-compose.ui.yml up -d`), la secuencia del UE (gNB recién arrancado, N2,
  UE, IP, túnel y ping), reinicia Telegraf para que Grafana vea el gNB nuevo y pone el NAT para que
  el UE salga a Internet. Lo que ya estaba en marcha no se toca. Todo queda en la secuencia de arranque.
- **Detener todo**: para el simulador, el UE y el gNB, guarda los logs de la sesión en
  `<Logs>/old/<fecha_hora>/` (mismo formato y misma marca `.last_saved` que `lab.sh`, así que nunca
  se guarda dos veces) y quita el NAT que puso «Levantar todo». El core y Grafana siguen en marcha,
  como supone el plan (el core se levanta a mano).
- **Detener todo y el core**: lo anterior y además `docker compose down` de Grafana y del core, la
  ruta a los UEs y el espacio de nombres, como `lab.sh stop`.

Los dos «Detener» piden una segunda pulsación.

## Secuencia de arranque (T24)

Al iniciar o reiniciar el gNB o el UE, el control apunta cada paso con su marca de tiempo: parar lo
anterior → lanzar el gNB → «gNB started» → N2 con el AMF (SCTP 38412) → ruta y espacio de nombres →
lanzar el UE → IP del UE → túnel (ruta por defecto por 10.45.1.1) → ping del UE al core. El panel
«Secuencia de arranque» la pinta como una lista con el tiempo de cada paso, cuándo terminó desde el
inicio y el total; se ve en vivo mientras se ejecuta y la última se conserva hasta el siguiente
intento, también tras reiniciar el backend (tabla `secuencias` del historial). Si falla, el paso que
falló queda en rojo con su motivo y los siguientes como «pendiente». Debajo, los arranques
anteriores con su total y la media de los correctos (`GET /secuencias`). Cada paso también va al log
del portal (`nemotel.seguridad_ue`).

## Seguridad de las acciones

- Solo funcionan con datos reales, `NEMOTEL_SEGURIDAD_CONTROL=1` y el backend con `sudo`.
  Sin eso, la pantalla explica por qué y el módulo solo detecta y recomienda.
- Las rutas con efecto solo se aceptan desde el propio equipo (`127.0.0.1`, `localhost`), con la
  cabecera `X-Nemotel: 1`, que otra web abierta en el navegador no puede enviar, y con el token de
  acciones (`X-Nemotel-Token`, riesgo R7), que otro programa del equipo no conoce. Al arrancar, el
  portal escribe en la terminal el enlace `http://127.0.0.1:8000/#token=…`; abriéndolo, la interfaz
  guarda el token y lo envía en cada acción (`app/core/seguridad.py`, `frontend/js/shared/token.js`).
- Cada acción se ejecuta al pulsar su botón (la aprobación del operador); parar y bloquear piden
  una segunda pulsación. Todo queda en el historial con su resultado.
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
./.venv/bin/pytest tests/test_seguridad_ue.py tests/test_seguridad_ue_real.py tests/test_seguridad_ue_ajustes.py
```

El equipo se simula en las pruebas: no necesitan laboratorio, sudo ni red.
