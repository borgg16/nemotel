# Cómo desarrollar un módulo de NEMOTEL

## 1. La idea

Un módulo es una pestaña de la aplicación. Se compone de tres cosas:

| Parte | Dónde vive |
|---|---|
| Backend: la API del módulo | `backend/app/modules/<nombre>/` |
| Frontend: la pantalla | `frontend/js/modules/<id>/` |
| Rama de trabajo | `feat/<id>` |

Cada módulo toca **solo sus carpetas**. El backend descubre solo los módulos que tengan un `router.py`, y el frontend los carga cuando se visita su pestaña, así que casi nunca se editan los mismos ficheros.

## 2. Reparto

| Pestaña | Id en el frontend | Carpeta del backend | Rama | Responsable |
|---|---|---|---|---|
| Resumen | `resumen` | `resumen` | `feat/resumen` | Jacob |
| Salud (con el control del laboratorio) | `salud` | `salud`, `laboratorio` | `salud` | Borja |
| Seguridad UE | `seguridad-ue` | `seguridad_ue` | `feat/seguridad-ue-*` | Jacob |
| Logs | `logs` | `logs` | `logs` | Borja |
| Asistente | `asistente` | `asistente` | `feat/asistente` | Raúl |

Lo común a varios módulos vive en `backend/app/core/`: el estado (`estado.py`), la protección de las rutas
con efecto (`seguridad.py`), las evidencias (`evidencia.py`), las carpetas del laboratorio (`rutas.py`) y la
única conexión al WebSocket de métricas del gNB (`gnb_ws.py`, a la que se suscribe cada módulo).

> [!IMPORTANT]
> Una carpeta de Python no puede llevar guion. El módulo de Seguridad UE usa `seguridad-ue` como id en el frontend y `seguridad_ue` como carpeta del backend. La API se monta con el nombre de la carpeta del backend, así que el frontend debe pedir `/api/seguridad_ue/...`.

## 3. Preparar el entorno

Hace falta Python 3.12 con el paquete `python3.12-venv` y Git. **No hace falta Node.**

```bash
git clone https://github.com/borgg16/nemotel.git && cd nemotel
```

```bash
cd backend && python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
```

```bash
pytest
```

Debe terminar con todas las pruebas en verde. Después, el servidor:

```bash
uvicorn app.main:app --reload
```

Y abrir `http://127.0.0.1:8000/` (interfaz) o `http://127.0.0.1:8000/docs` (documentación de la API).

## 4. Crear tu módulo, paso a paso

Ejemplo con el módulo `logs`. Desde la raíz del repositorio:

**Backend**

```bash
git switch -c feat/logs
```

```bash
cp -r backend/app/modules/_plantilla backend/app/modules/logs
```

```bash
cp backend/tests/test_plantilla.py backend/tests/test_logs.py
```

Después: borrar el `README.md` de la copia, renombrar lo que sea de ejemplo (`Elemento`, `Listado`…) y cambiar en `test_logs.py` las importaciones y la ruta `/api/plantilla` por las vuestras. Las rutas aparecen solas en `/docs` bajo `/api/logs/...`.

**Frontend**

```bash
cp -r frontend/js/modules/_plantilla frontend/js/modules/logs
```

Dentro de `frontend/js/modules/logs/index.js`: cambiar `ID` (para la API, el nombre de la carpeta del backend) y dibujar vuestra pantalla. Luego, añadir **una línea** a `frontend/js/modules/registry.js` (la pestaña ya existe con su vista «en desarrollo»; sustituid esa línea o dejadla apuntando a vuestra carpeta).

Si necesitáis estilos propios, crear `frontend/css/logs.css` y declararlo en el módulo: `styles: ["css/logs.css"]`. **No se edita `index.html`.**

La pantalla de referencia de cada módulo está en `design/stitch/` (`logs_de_red`, `seguridad_ue`, `asistente_de_configuraci_n`). `DESIGN.md` es la guía visual estricta.

## 5. Orden de trabajo: contrato primero

Es el método que se usó en Salud y permite que el frontend avance sin esperar al laboratorio.

1. **Contrato** (`schemas.py`): definir la forma de lo que devuelve la API. Lo que pueda no existir es opcional.
2. **Datos de ejemplo** (`collectors/mock.py`): con valores realistas y coherentes entre sí. Todos los valores llevan `source="mock"`.
3. **Rutas y pruebas** (`router.py` y `tests/test_<módulo>.py`).
4. **Frontend** sobre los datos de ejemplo, con los componentes de `frontend/js/shared/`.
5. **Pull request** a `main`.
6. **Datos reales**, cuando existan, junto al `mock`, devolviendo los mismos modelos. El router solo cambia la línea `from .collectors import mock as fuente`.

## 6. Qué se puede tocar y qué no

| Zona | Quién la toca |
|---|---|
| `backend/app/modules/<tu módulo>/`, `backend/tests/test_<tu módulo>.py` | Tú |
| `frontend/js/modules/<tu id>/`, `frontend/css/<tu id>.css` | Tú |
| `backend/app/modules/_plantilla/`, `frontend/js/modules/_plantilla/` | Quien mantiene la base |
| `backend/app/core/`, `backend/app/main.py` | Quien mantiene la base |
| `frontend/js/core/`, `shared/`, `shell/` y los CSS comunes (`tokens`, `base`, `shell`, `components`) | Quien mantiene la base |
| `design/`, `docs/`, `.github/` | Quien mantiene la base |
| `frontend/js/modules/registry.js` | Una línea por módulo; cualquiera |
| `backend/requirements.txt` | Añadir al final, ver la sección 9 |

Si necesitáis algo de una zona de la base, **abrid una issue** en lugar de editarla.

## 7. Estados y colores

Importad los estados de `app.core.estado`: `ok`, `warning`, `serious`, `critical`, `nodata` y `na`. No defináis otros. La interfaz los pinta siempre con icono y texto (`badge()` de `frontend/js/core/status.js`).

- Un dato que debería responder y no lo hace es `nodata`, **nunca** `ok`.
- El estado lo calcula el backend; el frontend solo lo pinta.
- No se importa código de otros módulos (`app.modules.salud`…). Lo que se comparte va en `core/`.

## 8. Ramas y pull requests

```bash
git fetch origin && git merge origin/main
```

Haced esto a menudo (al menos una vez por semana) para que el salto final sea pequeño.

```bash
git push -u origin feat/logs
```

Después, abrir un pull request hacia `main` en GitHub. La plantilla del pull request trae una lista de comprobación. Las pruebas se ejecutan solas (flujo «Pruebas») y deben pasar.

## 9. Dependencias nuevas

Añadidlas al **final** de `backend/requirements.txt`, bajo un comentario con el nombre de vuestro módulo, y avisad en el pull request. Si dos compañeros añaden líneas al final, git pide resolver un conflicto trivial.

## 10. Servicio compartido de acciones (propuesta, a decidir)

Seguridad UE (bloquear un UE) y Asistente (aplicar un cambio de configuración) ejecutan acciones con efecto real. Para que ninguno invente la suya, se propone **un único servicio** en `backend/app/core/` que mantiene quien lleva la base. **Todavía no existe**: esto es una propuesta para acordar entre todos.

| Campo de una acción | Significado |
|---|---|
| `id`, `modulo`, `titulo` | Identificador, módulo que la pide y descripción corta |
| `parametros` | Qué se va a cambiar (valor actual → valor nuevo) |
| `riesgo` | Estimación: bajo, medio o alto |
| `estado` | `propuesta` → `aprobada` o `rechazada` → `aplicada`, `fallida` o `revertida` |
| `solicitada_por`, `ts`, `resultado` | Quién, cuándo y qué ocurrió |
| `revertible` | Si se puede deshacer |

Rutas previstas: `POST /api/acciones` (proponer), `POST /api/acciones/{id}/aprobar`, `/rechazar` y `/revertir`, y `GET /api/acciones` (registro de auditoría).

Reglas: nada con efecto real se ejecuta sin aprobación explícita (salvo el modo automático de Seguridad UE, que debe ser visible y reversible), y toda acción queda registrada.

Mientras no exista, lo que ya es común está en `backend/app/core/seguridad.py`: `proteger(request)`, que acepta una ruta con efecto solo desde este equipo y con la cabecera `X-Nemotel: 1`. La usan Seguridad UE y Asistente. El Asistente ejecuta las acciones sobre el laboratorio y los UEs a través de las rutas de Seguridad UE, sin duplicarlas; los cambios de configuración (con diff, copia y revertir, y los mismos campos y estados de esta sección) los aplica él mismo hasta que exista el servicio común.

## 11. Decisiones abiertas por módulo

| Módulo | Primera tarea | Preguntas por resolver |
|---|---|---|
| Logs | Hecho: contrato de evento, agrupación de repetidos, lectura incremental, capturas con `tshark` y filtros rápidos (informe §4.40) | Resuelto: los logs salen de `~/arm/Logs`, de `docker logs` del core y de los PCAP; el gNB se lee de forma incremental. Pendiente: ¿dónde se guardan las soluciones anotadas (ficha de solución)? |
| Seguridad UE | Contrato de UE con puntuación de riesgo, estado y acciones | ¿Qué datos de tráfico por UE existen para entrenar el modelo? ¿Cómo se bloquea un UE en el gNB? ¿Modo avisar, semiautomático o automático? |
| Asistente | Hecho: chat en streaming y tarjetas de acción (`backend/app/modules/asistente/README.md`) | Decidido: LangGraph con un continuo Edge-Cloud (Cloud → Fog → Edge; Edge con `qwen3.5:9b` en local), lista cerrada de herramientas, aprobación del operador y verificación del efecto. Hecho también: cambios de configuración con diff y revertir, de una lista cerrada de parámetros (dentro del Asistente; pendiente de llevar al servicio común) |

Seguridad UE y Asistente dependen además del servicio compartido de acciones (sección 10).

## 12. Idiomas (español e inglés)

La interfaz se escribe en español, como hasta ahora. El inglés sale de un diccionario
`frontend/js/i18n/en.js` con líneas «texto en español → texto en inglés»; el traductor
(`frontend/js/core/traductor.js`) traduce lo que pinta cada módulo, y también lo que llega de la API,
en cuanto aparece. El botón ES/EN de la cabecera cambia el idioma y el navegador lo recuerda.

- **Un texto nuevo**: escríbelo en español en tu módulo y añade su línea a `en.js`. Si tiene partes
  variables, con llaves: `"Riesgo {n}": "Risk {n}"`. Un texto con « · » se traduce por partes.
- **Lo que no se debe traducir** (logs, datos, lo que escribe el asistente): dentro de un elemento con
  `data-sin-traducir`.
- **Ver lo que falta**: `python3 scripts/textos_sin_traducir.py`.
- **Otro idioma**: copia `en.js` como `fr.js`, tradúcelo y añade una línea a `IDIOMAS` en `core/i18n.js`.
- En código nuevo puedes pedir el texto directamente: `t("Riesgo {n}", { n: 85 })`. Para números y
  fechas, `locale()` en lugar de `"es-ES"`.

## 13. Proteger `main` en GitHub

Lo hace quien administra el repositorio, una sola vez, en **Settings → Branches → Add branch ruleset** (o «Add rule») para `main`:

1. Exigir un pull request antes de fusionar.
2. Exigir al menos una aprobación.
3. Activar «Require review from Code Owners» (usa `.github/CODEOWNERS`).
4. Exigir que pase la comprobación **`pytest`** (es el trabajo del flujo «Pruebas», definido en `.github/workflows/pruebas.yml`). Solo aparece en la lista después de que el flujo se haya ejecutado una vez, así que hay que abrir antes un primer pull request o subir un cambio a `main`.

Sin estos ajustes, `CODEOWNERS` y el flujo de pruebas avisan pero no impiden nada.

En `.github/CODEOWNERS`, sustituid los marcadores `@usuario` de cada módulo por el usuario de GitHub de su responsable.

## 14. Problemas conocidos

- **`python3 -m venv` falla con «ensurepip is not available»:** instalar el paquete del sistema con `sudo apt install python3.12-venv`, borrar la carpeta `.venv` a medias y repetir.
- **Un comando de git dice que no encuentra un fichero:** estáis en otra carpeta. Los comandos de git se lanzan desde la raíz del repositorio, o con rutas relativas a donde estéis.
- **Aviso `StarletteDeprecationWarning` sobre `httpx` en las pruebas:** es un aviso conocido, no un error.
- **Las tipografías de la interfaz tienen otro aspecto sin internet:** Inter y JetBrains Mono se piden a Google Fonts; sin conexión se usan las del sistema.
