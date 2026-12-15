# Módulo Seguridad UE

Detecta UEs maliciosos con reglas (exceso de subida, tormenta de señalización, fallos de
registro), explica por qué se marcó cada uno y recomienda qué hacer. Con el laboratorio en
marcha ejecuta las acciones sobre el UE (limitar, bloquear, liberar) y el simulador de ataques,
todo con historial y con la **evidencia** de cada dato.

Arrancar y parar el laboratorio es del módulo Laboratorio (`scripts/lab.sh`, Salud → «Control del
laboratorio»), con su secuencia de arranque (T24). Las sesiones guardadas se leen en la pestaña Logs.

## Qué hace cada fichero

| Fichero | Para qué |
|---|---|
| `schemas.py` | El contrato de la API |
| `reglas.py` | Las reglas, el riesgo, la clasificación y la recomendación |
| `collectors/mock.py` | Datos de ejemplo (`NEMOTEL_SOURCE=mock`) |
| `collectors/gnb_ues.py` | Tráfico por UE del WebSocket de métricas del gNB |
| `collectors/registros_ue.py` | Intentos de registro leídos de `ue.log` (patrones del portal de Edison) |
| `collectors/real.py` | Junta lo anterior en la fuente real (`NEMOTEL_SOURCE=real`) |
| `historial.py` | SQLite: registros del UE, eventos (auditoría) y UEs bloqueados, con sus evidencias |
| `archivo.py` | Sesiones guardadas por `scripts/lab.sh` (solo lectura): sus registros pasan al historial |
| `acciones.py` | Limitar, bloquear y liberar el UE, y el simulador |
| `lab_terminal.py` | Esas acciones sin sudo en el portal: abre `scripts/lab.sh` en una terminal y espera a que acabe |
| `simulador_terminal.py` | El simulador sin sudo en el portal: abre `scripts/simular.sh` en una terminal y lee su progreso |
| `ajustes.py` | Rutas y opciones (`NEMOTEL_*`): las busca en los sitios habituales y dice qué falta |
| `datos/` | La base de datos del historial (no se sube al repositorio) |

## Configuración (nativo o máquina virtual)

Las rutas, el usuario, los ejecutables y los nombres de contenedores salen de `nemotel.env` (copia
de `nemotel.env.example`, en la raíz del repositorio), que cargan `scripts/arrancar.sh` y `lab.sh`.
Lo que no se fija se busca solo (`ajustes.py`): `~/ARM` o la carpeta personal, `~/Downloads`,
`~/Descargas` y las carpetas de compilación, siempre en la carpeta del usuario que lanzó `sudo`.
La guía completa, con los comandos para nativo y para VM, está en [`docs/INSTALAR.md`](../../../../docs/INSTALAR.md).

El panel «Configuración del laboratorio» (y `GET /api/seguridad_ue/configuracion`) enseña cada
ajuste, de dónde sale y, si falta, dónde se ha buscado y qué variable poner.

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
| `NEMOTEL_SEGURIDAD_CONTROL` | `0` | Solo si el portal corre con `sudo`: `1` le deja actuar directamente, sin abrir terminales |

## Trazabilidad: la evidencia de cada dato

Cada dato que enseña el módulo dice de dónde sale (`app/core/evidencia.py`), y la pantalla lo abre con
el botón «Evidencia»:

| Dato | Evidencia |
|---|---|
| Exceso de subida | La última muestra del WebSocket de métricas del gNB para ese UE (`ul_brate`, `dl_brate`), con su hora |
| Tormenta de señalización, fallos de registro | Las líneas de `ue.log` contadas en el último minuto, con fichero, número de línea y hora |
| Intento de registro (historial) | La línea de cada hito: Registration Request, acceso aleatorio, RRC, sesión PDU o el fallo |
| Cambio de clasificación (historial) | Las evidencias de los factores que lo provocaron |
| Acción ejecutada (historial) | Lo que la motivó y cada orden ejecutada (`tc`, `scripts/lab.sh parar_ue`…) con su salida y su código |
| Simulación | La orden de iperf3 y su resultado |

Se guardan al ocurrir, así que valen aunque el log se sobrescriba. Si la línea sigue en su fichero, el
visor enseña además las de alrededor (`GET /api/logs/fragmento`) y un enlace a la pestaña Logs.

## Seguridad de las acciones

- Solo funcionan con datos reales, y el portal no necesita `sudo`: cada acción abre en el equipo una terminal que
  pide la contraseña siempre (nunca pasa por la API). Limitar, bloquear y liberar usan `scripts/lab.sh`; el
  simulador, `scripts/simular.sh`, y «Parar» lo detiene sin volver a pedirla.
- Si se cancela la contraseña no cambia nada: el UE no queda marcado como bloqueado ni como liberado.
- Sin `sudo` no se puede mirar la interfaz del UE, así que `lab.sh` apunta qué proceso srsue limitó
  (`limite_<ue>` en la carpeta de control); el límite desaparece con ese proceso.
- Si el portal ya corre con `sudo` y `NEMOTEL_SEGURIDAD_CONTROL=1`, las ejecuta directamente.
- Las rutas con efecto solo se aceptan desde el propio equipo (`127.0.0.1`, `localhost`), con la
  cabecera `X-Nemotel: 1`, que otra web abierta en el navegador no puede enviar, y con el token de
  acciones (`X-Nemotel-Token`, riesgo R7), que otro programa del equipo no conoce. Al arrancar, el
  portal escribe en la terminal el enlace `http://127.0.0.1:8000/#token=…`; abriéndolo, la interfaz
  guarda el token y lo envía en cada acción (`app/core/seguridad.py`, `frontend/js/shared/token.js`).
- Cada acción se ejecuta al pulsar su botón (la aprobación del operador); parar y bloquear piden
  una segunda pulsación. Todo queda en el historial con su resultado.
- `POST /acciones/{accion}?ue=…` solo ejecuta la acción que las reglas recomiendan ahora (si ha cambiado,
  responde 409). Con `&forzar=true` acepta también otra: la usa el Asistente cuando el operador la confirma
  expresamente tras avisarle, y queda en el historial como «forzado por el operador».
- Solo se actúa sobre el UE que lanza el laboratorio (el de `ue_zmq.conf`). Limitar pone una cola
  de 1 Mb/s en su subida (`tc` en `tun_srsue`); bloquear lo para con `scripts/lab.sh parar_ue` y lo
  deja marcado hasta liberarlo; liberar lo vuelve a iniciar con `scripts/lab.sh iniciar_ue` (con ZMQ,
  reinicia el gNB si hace falta). Así solo hay una forma de arrancar el UE, con su secuencia.

Cuando exista el servicio compartido de acciones (`docs/MODULOS.md`, sección 10), las acciones
pasarán por él.

## Pruebas

```bash
./.venv/bin/pytest tests/test_seguridad_ue.py tests/test_seguridad_ue_real.py tests/test_seguridad_ue_ajustes.py tests/test_simular_sh.py
```

El equipo se simula en las pruebas: no necesitan laboratorio, sudo ni red.
