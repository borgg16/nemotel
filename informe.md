---
titulo: NEMOTEL · Informe del proyecto (unificado)
fecha: 2026-12-02
tags: [nemotel, backend, fastapi, 5g, salud]
estado: todo integrado en la rama proyecto-unificado (siete módulos, 781 pruebas); solo el PR #1 en main
actualizado: 2026-12-13
---

# NEMOTEL · Informe del proyecto

> [!note] Informe unificado
> Fusión de `informe.md` de todas las ramas de GitHub (2026-12-13): base `feat/resumen` (que ya incluye `logs`, `salud`, `feat/token-acciones`, `feat/evidencias`, `feat/idiomas`, `feat/laboratorio-secuencia` y `feat/seguridad-ue-trazabilidad`), más `feat/asistente`, `docs/informe-seguridad-ue` y `feat/salud-ips`. El único conflicto (registro de avance: entradas de Logs frente a las del Asistente) se resolvió conservando ambas.
> Desde el 2026-12-13 este informe vive en la rama **`proyecto-unificado`**, que reúne el código de todas las ramas (sección 4.51), junto a `resumen-por-bloques.md`.

> [!abstract] Resumen
> NEMOTEL es una consola web de control para una red 5G privada de laboratorio (gNB OCUDU + core Open5GS + UEs srsue con radio ZeroMQ). Tiene seis módulos sobre un núcleo común: **Resumen**, **Salud** (estado en tiempo real con Prometheus, el WebSocket del gNB, el core y `/proc`), **Laboratorio** (arrancar y parar con la contraseña de `sudo` en una terminal), **Logs** (registros y capturas con filtros rápidos y evidencias), **Seguridad UE** (detección por reglas explicables, limitar y bloquear) y **Asistente** (agente LangGraph + Ollama que propone acciones con aprobación humana), además de la pestaña **Mapa**. Todo está unido en la rama `proyecto-unificado` (sección 4.51). Este informe explica la estructura (sección 3), cada pieza (sección 4), la API (8.7), el estado de las ramas (4.41 y 6), lo pendiente (11), Seguridad UE (13) y el registro de avance con las pruebas (14): 781 pruebas pasan en `proyecto-unificado`.

> [!info] Estado a 2026-12-13
> Hechos, con pruebas y **unidos en la rama `proyecto-unificado`**: **Resumen, Salud (con IPs y puertos, T21), Laboratorio, Logs, Seguridad UE, Asistente (con el continuo Edge-Cloud y la tarjeta de estado) y Mapa (T23, T35)**, interfaz en español e inglés y token de acciones. **779 pruebas** pasan (94 % de cobertura) tras la verificación con ECC y sus correcciones (sección 4.51); la arquitectura completa está analizada con Archify (sección 4.52), y el código refactorizado, la interfaz revisada (WCAG 2.2) y el README reescrito como guía (sección 4.53); cada pestaña se divide en subpestañas para no enseñarlo todo de golpe (sección 4.54), y cinco usuarios simulados la han probado con datos de ejemplo y con el laboratorio real, con sus hallazgos corregidos (sección 4.55; **781 pruebas**). Pendiente: llevar `proyecto-unificado` a `main`, probar el Asistente con Ollama real y las acciones de Seguridad UE con `sudo` en el laboratorio, validar en la VM (T32) y montar la radio para varios UEs. Detalle en las secciones 4.51 y 11.

> [!info] Estado a 2026-12-02 (histórico)
> Hecho y verificado: fases 0 a 6 de Salud; probado con el laboratorio real (core, gNB y un UE). Pendiente: probar la tabla de UEs con tráfico real, subir el historial reescrito a GitHub (`git push --force-with-lease origin main`), proteger `main`, rellenar CODEOWNERS y repartir las pestañas Logs, Seguridad UE y Asistente (sección 11).

## 1. Contexto y objetivo

La propuesta de trabajo de ARM plantea una interfaz gráfica de control que unifique cuatro funciones, cada una en su pestaña:

| Pestaña | Qué hace | Rama de trabajo |
|---|---|---|
| Salud | Estado en tiempo real de la infraestructura (CPU, RAM, disco, conectividad) con detalle por gNB, Core y proceso | `main` |
| Logs | Detecta errores del sistema, muestra su historial y la solución que anotó el administrador | `feat/logs` |
| Seguridad UE | Detecta UEs maliciosos (p. ej. DDoS) con aprendizaje automático y puede limitarlos o bloquearlos | `feat/seguridad-ue` |
| Asistente | Chatbot con un agente que aplica cambios de configuración en lenguaje natural | `feat/asistente` |

> [!info] Cómo quedó (2026-12-13)
> La tabla anterior es la propuesta inicial. El resultado tiene **seis pestañas** (más Mapa en su rama) y un módulo de control sin pestaña propia:
>
> | Pestaña / módulo | Qué hace | Ruta de la API | Dónde está | Secciones |
> |---|---|---|---|---|
> | Resumen | Qué está en marcha, plan de direcciones N2/N3/N6, última conexión y avisos | `/api/resumen` | `feat/resumen` | 4.47 |
> | Salud | Estado en tiempo real, umbrales, tráfico de los UEs, IPs y puertos, y panel de control del laboratorio | `/api/salud` | `proyecto-unificado` | 4.9-4.39, 4.49 |
> | Laboratorio (sin pestaña: panel en Salud) | Arrancar, parar y reiniciar con la contraseña de `sudo` en una terminal | `/api/laboratorio` | `feat/resumen` | 4.37-4.39, 4.43 |
> | Seguridad UE | Detección por **reglas explicables** (no aprendizaje automático), evidencias, limitar y bloquear | `/api/seguridad_ue` | `main` (PR #1) y `feat/resumen` | 13, 4.45 |
> | Logs | Registros y capturas con filtros rápidos, evidencias y sesiones guardadas | `/api/logs` | `feat/resumen` | 4.40, 4.42 |
> | Asistente | Agente LangGraph + Ollama (continuo Edge-Cloud) que consulta y **propone** acciones con aprobación | `/api/asistente` | `proyecto-unificado` | 14 (registro de 03-12 a 09-12) |
> | Mapa | Plano del laboratorio con el UE en movimiento simulado | `/api/mapa` | `proyecto-unificado` | 4.49 |

El primer módulo en construirse es **Salud**, y es el que da forma a la base común del proyecto.

> [!note] Criterio de diseño
> Cada pestaña es un módulo independiente. El equipo puede repartirse el trabajo en ramas distintas sin pisarse, porque cada módulo vive en su propia carpeta y se descubre solo.

## 2. Arquitectura prevista para Salud

```mermaid
flowchart TD
    A[srsRAN / OCUDU gNB] -- JSON por WebSocket --> B[Backend NEMOTEL]
    C[Open5GS Core] -- /metrics HTTP --> P[Prometheus]
    D[Host y contenedores] -- node_exporter / process-exporter --> P
    P -- consultas PromQL --> B
    B -- API REST (sondeo cada 1 s) --> F[Frontend]
```

> [!note] Cómo quedó en la práctica
> El frontend consulta `GET /api/salud/snapshot` cada segundo en lugar de recibir un empuje por WebSocket (decisión de la Fase 5, sección 4.28). El core se lee con `docker exec` porque sus métricas solo existen dentro del contenedor.

Ideas clave:

- **Dos vías de datos.** Las cifras en vivo llegan por el WebSocket del gNB y por consultas de último valor; las gráficas históricas se piden a Prometheus.
- **El estado se calcula en el servidor.** El backend decide si cada métrica está bien, en aviso o en crítico. Así hay una sola fuente de verdad y el frontend solo pinta.
- **"Sin datos" no es "Correcto".** Si una sonda deja de responder, pasa a gris, nunca a verde.

## 3. Estructura del proyecto

> [!info] Actualizada el 2026-12-13
> Árbol sacado con `git ls-tree` de la rama **`feat/resumen`**, la que más trabajo reúne. Lo que solo existe en otras ramas lleva una marca: **[asistente]** = solo en `feat/asistente`, **[mapa]** = solo en `feat/mapa`, **[ips]** = solo en `feat/salud-ips`. **[obsoleto]** = sigue en esas ramas, pero `feat/resumen` ya lo quitó. **En `proyecto-unificado` está todo lo marcado con [asistente], [mapa] e [ips], y nada de lo [obsoleto]** (sección 4.51). Se omiten los `__init__.py` y los ficheros de las pantallas de Stitch.

### 3.1 Vista por capas

```mermaid
flowchart TB
    subgraph FE["frontend/ · interfaz (HTML, CSS y JS sin compilar)"]
        SH["shell/<br/>cabecera, barra lateral, atajos, avisos"]
        MOD_FE["modules/<br/>resumen · salud · seguridad-ue · logs · asistente"]
        SHA["shared/<br/>componentes, evidencia, token"]
        CFE["core/<br/>api, stream, store, i18n, traductor…"]
        SH & MOD_FE --> SHA --> CFE
    end
    subgraph BE["backend/app/ · API FastAPI"]
        MAIN["main.py<br/>descubre y monta los módulos"]
        MOD_BE["modules/<br/>salud · seguridad_ue · logs · laboratorio · asistente · resumen"]
        CBE["core/<br/>config, estado, seguridad, evidencia, gnb_ws, rutas"]
        MAIN --> MOD_BE --> CBE
    end
    subgraph OPS["Operación"]
        SC["scripts/<br/>arrancar, parar, lab.sh, nemotel-env"]
        DEP["deploy/<br/>Prometheus y exporters"]
        ENV["nemotel.env<br/>(copia de nemotel.env.example)"]
    end
    subgraph DOC["Documentación"]
        D1["docs/ · README · CONTRIBUTING · informe.md"]
        D2["architecture/ · diagramas Archify"]
        D3["design/ · Stitch y logotipo"]
    end
    CFE -- "REST /api/…" --> MAIN
    MOD_BE -- "abre terminal" --> SC
    SC & MOD_BE -. "leen" .-> ENV
    MOD_BE -- "PromQL" --> DEP
```

**Regla de dependencias:** los módulos importan del núcleo (`core/`), nunca unos de otros. Hay una excepción pendiente: el Asistente importa esquemas de Seguridad UE (sección 4.34).

### 3.2 Árbol completo

```
nemotel/
├─ README.md                         ← portada: qué es, pestañas, arranque
├─ CONTRIBUTING.md                   ← normas de equipo (ramas, módulos, zonas compartidas)
├─ informe.md                        ← este informe
├─ nemotel.env.example               ← plantilla de configuración del laboratorio (nativo o VM); la copia nemotel.env no se sube
├─ .gitignore
├─ .github/
│  ├─ CODEOWNERS                     ← quién revisa cada zona
│  ├─ pull_request_template.md       ← lista de comprobación de los pull requests
│  └─ workflows/pruebas.yml          ← integración continua: pytest en cada push a main y cada PR
│
├─ backend/                          ← API FastAPI (Python 3.12)
│  ├─ requirements.txt               ← comunes + bloque por módulo (asistente: langgraph, langchain-*)
│  ├─ pytest.ini
│  ├─ app/
│  │  ├─ main.py                     ← punto de entrada: /api/health, monta cada módulo en /api/<carpeta>, sirve frontend/
│  │  ├─ core/                       ← compartido por todos los módulos
│  │  │  ├─ config.py                ← ajustes NEMOTEL_* validados al arrancar
│  │  │  ├─ estado.py                ← los seis estados (ok, warning, serious, critical, nodata, na)
│  │  │  ├─ seguridad.py             ← proteger(): origen y Host locales, cabecera X-Nemotel y token de acciones
│  │  │  ├─ evidencia.py             ← modelo Evidencia (línea de log, muestra de métricas u orden con su salida)
│  │  │  ├─ gnb_ws.py                ← un solo cliente del WebSocket de métricas del gNB para todo el portal
│  │  │  └─ rutas.py                 ← carpetas del laboratorio (mismas variables que scripts/lab.sh)
│  │  └─ modules/                    ← cada carpeta con router.py es un módulo (las que empiezan por _ no se montan)
│  │     ├─ _plantilla/              ← módulo mínimo para copiar: schemas, router, collectors/mock, README
│  │     ├─ salud/                   ← /api/salud
│  │     │  ├─ router.py, schemas.py
│  │     │  ├─ umbrales.yaml, umbrales.py   ← límites de aviso/crítico y sondas «no aplica»
│  │     │  ├─ evaluador.py          ← evaluar, peor y recuento de estados
│  │     │  └─ collectors/
│  │     │     ├─ mock.py            ← datos de ejemplo coherentes
│  │     │     ├─ real.py            ← monta cada lectura con las cuatro fuentes
│  │     │     ├─ prometheus.py      ← cliente PromQL
│  │     │     ├─ gnb_ws.py          ← procesa las métricas del gNB (la conexión es la de core/gnb_ws.py)
│  │     │     ├─ core_metricas.py   ← métricas del SMF con docker exec
│  │     │     ├─ proceso.py         ← PID, política y uptime desde /proc
│  │     │     └─ direcciones.py     ← IPs y puertos de cada componente (T21) [ips]
│  │     ├─ laboratorio/             ← /api/laboratorio: arrancar, parar y reiniciar (sin root)
│  │     │  ├─ router.py, schemas.py
│  │     │  ├─ lectura.py            ← estado sin privilegios (docker inspect, pgrep, ss)
│  │     │  ├─ terminal.py           ← abre la terminal que ejecuta scripts/lab.sh
│  │     │  ├─ progreso.py           ← lee estado.json y la secuencia que escribe lab.sh
│  │     │  └─ ues.py                ← descubre los UEs (un ue_zmq*.conf = un UE)
│  │     ├─ logs/                    ← /api/logs: registros y capturas, solo lectura
│  │     │  ├─ router.py, schemas.py
│  │     │  ├─ fuentes.py            ← descubre registros y capturas desde la configuración del laboratorio
│  │     │  ├─ parsers.py            ← intérpretes de srsRAN/OCUDU, Open5GS, consolas y control
│  │     │  ├─ lectura.py, incremental.py   ← lectura sin cargar el fichero entero; solo lo nuevo
│  │     │  ├─ motor.py              ← juntar, filtrar, contar y agrupar (común a real y ejemplo)
│  │     │  ├─ filtros.py            ← los filtros rápidos (registros + Wireshark)
│  │     │  ├─ capturas.py           ← tshark con los ajustes de Wireshark de la instalación
│  │     │  ├─ portal.py             ← log del propio portal (nemotel_portal.log)
│  │     │  ├─ sesiones.py           ← sesiones guardadas en Logs/old/
│  │     │  └─ collectors/mock.py, real.py
│  │     ├─ seguridad_ue/            ← /api/seguridad_ue: detección y acciones sobre UEs
│  │     │  ├─ router.py, schemas.py, ajustes.py
│  │     │  ├─ reglas.py             ← reglas explicables y puntuación de riesgo
│  │     │  ├─ acciones.py           ← limitar, bloquear, liberar y simulador de ataques
│  │     │  ├─ historial.py          ← SQLite: intentos, eventos, bloqueados, evidencias
│  │     │  ├─ archivo.py            ← importa al historial las sesiones guardadas
│  │     │  ├─ laboratorio.py        ← control antiguo del laboratorio [obsoleto: en asistente y mapa]
│  │     │  ├─ datos/                ← bases de datos locales (ignoradas por git)
│  │     │  └─ collectors/mock.py, real.py, gnb_ues.py, registros_ue.py
│  │     ├─ asistente/               ← /api/asistente: agente LangGraph + Ollama
│  │     │  ├─ router.py, schemas.py, ajustes.py
│  │     │  ├─ agente.py             ← grafo: filtro, modelo, herramientas y aprobación
│  │     │  ├─ herramientas.py       ← lo que puede consultar y proponer el modelo
│  │     │  ├─ prompt.py, pensamiento.py   ← prompt de sistema y limpieza de <think>
│  │     │  ├─ auditoria.py          ← SQLite de propuestas y decisiones
│  │     │  ├─ continuum.py          ← niveles Cloud, Fog y Edge de Ollama [asistente]
│  │     │  └─ datos/
│  │     ├─ resumen/                 ← /api/resumen: plan de direcciones e interfaces
│  │     │  └─ router.py, schemas.py
│  │     └─ mapa/                    ← /api/mapa: plano y UE simulado (T23, T35) [mapa]
│  │        └─ router.py, schemas.py, escenario.py, escenario.yaml, README.md
│  └─ tests/                         ← 779 pruebas en proyecto-unificado (711 en feat/resumen)
│     ├─ conftest.py, fakes_salud.py, fixtures/gnb_ws_muestra.json
│     ├─ js/markdown.test.mjs        ← prueba del intérprete de Markdown del Asistente (con gjs)
│     ├─ js/estado.test.mjs          ← [asistente]
│     ├─ Salud: test_salud_{meta,schemas,bloques,mock,rutas}.py, test_evaluador.py, test_real.py,
│     │         test_recolectores.py, test_rutas_salud_real.py, test_fixture_gnb.py,
│     │         test_salud_direcciones.py [ips]
│     ├─ Laboratorio: test_laboratorio.py, test_lab_sh.py
│     ├─ Logs: test_logs.py, test_logs_evidencias.py
│     ├─ Seguridad UE: test_seguridad_ue.py, test_seguridad_ue_real.py, test_seguridad_ue_ajustes.py
│     ├─ Asistente: test_asistente.py, test_asistente_agente.py, test_asistente_markdown.py,
│     │             test_asistente_continuum.py [asistente]
│     ├─ Resumen e idiomas: test_resumen.py, test_idiomas.py, test_gnb_ws_comun.py
│     ├─ Seguridad común: test_token.py
│     ├─ Mapa: test_mapa.py [mapa]
│     └─ Base: test_frontend.py, test_plantilla.py, test_kit_de_arranque.py
│
├─ frontend/                         ← la sirve el propio backend desde /
│  ├─ index.html, README.md
│  ├─ assets/                        ← logotipo NEMO / NEMOTEL (SVG)
│  ├─ css/                           ← tokens, base, shell, components y uno por módulo:
│  │                                    salud, seguridad-ue, logs, asistente, resumen, mapa [mapa]
│  └─ js/
│     ├─ main.js                     ← arranque, recoge el token, enrutado por #pestaña?parámetros
│     ├─ config.js
│     ├─ core/                       ← api, stream, store, dom, icons, format, status, theme, styles,
│     │                                 i18n (idioma) y traductor (traduce lo que se pinta)
│     ├─ i18n/en.js                  ← diccionario español → inglés
│     ├─ shared/                     ← bar, controls, panel, state-message, pendiente,
│     │                                 evidencia (botón y visor) y token (cabeceras de acción)
│     ├─ shell/                      ← header, sidebar, shortcuts, toast y estado (cabecera al día en todas las pestañas)
│     └─ modules/
│        ├─ registry.js              ← pestañas: Resumen, Salud, Seguridad UE, Logs, Asistente (+ Mapa [mapa])
│        ├─ _plantilla/index.js
│        ├─ resumen/index.js
│        ├─ salud/                   ← index, banner, cards, sparkline, process, checks, ues, footer,
│        │                              control (panel del laboratorio) y secuencia (pasos con tiempos)
│        ├─ seguridad-ue/            ← index, chart y laboratorio (estado de solo lectura)
│        ├─ logs/                    ← index, registros, capturas, sesiones y comun
│        ├─ asistente/               ← index, api, markdown, propuesta y estado (tarjeta) [asistente]
│        └─ mapa/index.js            ← [mapa]
│
├─ scripts/
│  ├─ arrancar.sh                    ← pila de monitorización + API (--mock para datos de ejemplo); al arrancar, la API escribe el enlace con el token
│  ├─ parar.sh                       ← para la pila de monitorización
│  ├─ lab.sh                         ← acciones del laboratorio con sudo, secuencia con evidencias, sesiones guardadas
│  ├─ nemotel-env.sh                 ← cargador común de nemotel.env (lo lee como texto, sin ejecutarlo)
│  └─ textos_sin_traducir.py         ← lista los textos que faltan en en.js
│
├─ deploy/                           ← pila de monitorización (Docker Compose)
│  ├─ compose.monitoring.yml         ← Prometheus, node_exporter y process-exporter (--recheck)
│  ├─ prometheus/prometheus.yml      ← cada 5 s, 24 h, ventana de 2 h para muestras fuera de orden
│  ├─ process-exporter/config.yml    ← grupos gnb, srsue, 5gc, mongod y una función de red por grupo
│  └─ verificar_fase2.sh
│
├─ docs/
│  ├─ MODULOS.md                     ← guía para desarrollar un módulo (incluye cómo añadir textos e idiomas)
│  └─ INSTALAR.md                    ← instalación en nativo y en máquina virtual
│
├─ architecture/                     ← diagramas Archify (se abren con doble clic)
│  ├─ nemotel-arquitectura.html      ← vista general
│  ├─ nemotel-{salud,seguridad-ue,asistente,logs}.html   ← vistas de detalle
│  ├─ *.architecture.json            ← fuentes editables de los cinco diagramas
│  └─ analizar.sh                    ← abre el análisis de código (Code Analysis)
│
└─ design/                           ← referencia visual
   ├─ stitch/                        ← DESIGN.md (5g_noc_precision_console) y 4 pantallas: salud_del_sistema,
   │                                    logs_de_red, seguridad_ue, asistente_de_configuraci_n
   └─ logo/                          ← SVG del logotipo (assets/) y componentes React (react/)
```

### 3.3 Qué cambió respecto al árbol original (2026-12-02)

| Antes | Ahora |
|---|---|
| Un solo módulo real (`salud`) y vistas «en desarrollo» | Seis módulos montados (`salud`, `laboratorio`, `logs`, `seguridad_ue`, `asistente`, `resumen`) y `mapa` en su rama |
| `core/` con `config.py` y `estado.py` | Además `seguridad.py`, `evidencia.py`, `gnb_ws.py` y `rutas.py` |
| `scripts/` con arrancar y parar | Además `lab.sh`, `nemotel-env.sh` y `textos_sin_traducir.py` |
| Sin configuración del laboratorio | `nemotel.env.example` y `docs/INSTALAR.md` |
| Sin diagramas | `architecture/` con cinco diagramas Archify |
| Interfaz solo en español | `core/i18n.js`, `core/traductor.js` e `i18n/en.js` |
| 13 ficheros de pruebas | 27 ficheros de pruebas de Python en `feat/resumen` (711 pruebas), más los de las otras ramas |

## 4. Qué hace cada fichero

### 4.1 Raíz del repositorio

- **`README.md`**: portada. Qué es NEMOTEL, la tabla de pestañas, la estructura, el arranque con un solo comando (`scripts/arrancar.sh`) y cómo probar el backend.
- **`CONTRIBUTING.md`**: normas de equipo. Ramas por funcionalidad, `main` protegida, cómo se organizan los módulos y qué carpetas son compartidas (`core/` y `design/`).
- **`nemotel.env.example`** (añadido después): plantilla con las rutas, el usuario, los ejecutables y las direcciones del laboratorio. Se copia a `nemotel.env`, que git no guarda (sección 4.43).
- **`architecture/`** (añadido después): diagramas Archify (sección 4.34).
- **`.gitignore`**: ficheros que git no guarda. Los importantes son `.venv/` (entorno de Python, se regenera), `__pycache__/` (temporales), `.env` y `nemotel.env` (configuración local, nunca deben subirse), `node_modules/`, los ficheros locales de asistentes (`.claude/`, `CLAUDE.md`) y el trabajo temporal de Archify (`.archify/`).

### 4.2 `backend/app/main.py` · el punto de entrada

Hace tres cosas:

1. **Crea la aplicación** con `FastAPI(...)`. FastAPI es el framework que convierte funciones de Python en rutas web.
2. **Define `/api/health`**, que responde `{"status": "ok"}`. Sirve para comprobar que el servidor está vivo.
3. **Descubre los módulos automáticamente.** La función `_montar_modulos()` recorre `app/modules/` y, por cada carpeta que tenga un `router.py`, monta sus rutas bajo `/api/<nombre-de-la-carpeta>`. Cuando un compañero cree `modules/logs/router.py`, sus rutas aparecerán sin tocar `main.py`.

> [!tip] Detalle del código
> Si una carpeta no tiene `router.py`, se ignora (módulo en preparación). Pero si el `router.py` existe y falla por dentro, el error se muestra. Así no se esconden fallos reales.

### 4.3 `backend/app/core/config.py` · los ajustes

Una clase `Settings` con estos valores (todos se pueden cambiar sin tocar código):

| Ajuste | Variable de entorno | Por defecto |
|---|---|---|
| Nombre del laboratorio | `NEMOTEL_LAB_NAME` | `ARM-LAB` |
| Nombre del nodo | `NEMOTEL_NODE_NAME` | `lab-arm-edge01` |
| PLMN | `NEMOTEL_PLMN` | `00101` |
| Lista de gNB | `NEMOTEL_GNBS` | `gnb0` |
| Intervalo de telemetría (ms) | `NEMOTEL_TELEMETRY_INTERVAL_MS` | `1000` |
| Fuente de datos | `NEMOTEL_SOURCE` | `mock` (`real` para el laboratorio; otro valor se rechaza con un mensaje claro) |
| Dirección de Prometheus | `NEMOTEL_PROMETHEUS_URL` | `http://127.0.0.1:9091` |
| WebSocket del gNB | `NEMOTEL_GNB_WS_URL` | `ws://172.19.1.1:8001` |
| Proceso del gNB | `NEMOTEL_GNB_PROCESS` | `gnb` |
| Frescura máxima de los datos del gNB (s) | `NEMOTEL_GNB_STALE_S` | `5` |
| Contenedor del core | `NEMOTEL_CORE_CONTAINER` | `open5gs_5gc` |
| Versión del core / banda | `NEMOTEL_CORE_VERSION`, `NEMOTEL_BAND` | `v2.7.6`, `n3` |

Por ejemplo, `NEMOTEL_GNBS=gnb0,gnb1` declara dos gNB y `NEMOTEL_SOURCE=real` activa los datos reales. La función `get_settings()` devuelve los ajustes leídos.

> [!tip] Validación
> Un valor de `NEMOTEL_SOURCE` que no sea `mock` o `real` falla al crear los ajustes, con el nombre de la variable y el valor recibido, en lugar de comportarse de forma impredecible.

### 4.4 `backend/app/modules/salud/router.py` · el primer módulo (versión inicial)

> [!note] Ampliado después
> Esta es la primera versión, con solo `/meta`. El router actual y todas sus rutas están en las secciones 4.15 y 4.28.

- `router = APIRouter()` es el conjunto de rutas del módulo.
- `class Meta(BaseModel)` describe la forma de la respuesta con **Pydantic**, que valida los datos: si algo no encaja con esa forma, falla en lugar de enviar basura.
- `@router.get("/meta")` registra la ruta. `main.py` le añade el prefijo, así que la dirección final es **`/api/salud/meta`**.
- La función `meta()` lee los ajustes y devuelve un `Meta`; FastAPI lo convierte a JSON.

### 4.5 Los ficheros `__init__.py`

Hay seis y están vacíos a propósito. Indican a Python que esa carpeta es un paquete. Sin ellos fallarían las importaciones entre carpetas y el descubrimiento automático de módulos.

### 4.6 `backend/requirements.txt`

| Librería | Para qué sirve | ¿Se usa ya? |
|---|---|---|
| `fastapi` | Framework web | Sí |
| `uvicorn` | Servidor que ejecuta la aplicación | Sí |
| `pydantic` | Validar y describir datos | Sí |
| `pytest` | Ejecutar las pruebas | Sí |
| `httpx` | Peticiones web; lo exigen las pruebas y consulta Prometheus | Sí |
| `websockets` | Cliente del WebSocket del gNB | Sí (fase 4) |
| `psutil` | Leer información de procesos del sistema | Sí (fase 4) |
| `pyyaml` | Leer el fichero de umbrales | Sí (fase 3) |
| `langgraph`, `langchain-core`, `langchain-ollama` | Agente del Asistente sobre un modelo local en Ollama (bloque del módulo `asistente`) | Sí (Asistente) |

> [!note] Dependencias
> Las tres que se incluyeron por adelantado (`websockets`, `psutil`, `pyyaml`) ya se usan. Debajo hay un marcador para que cada módulo añada las suyas.

### 4.7 `backend/pytest.ini` y `backend/tests/test_salud_meta.py`

- El test usa `TestClient`, que ejecuta la aplicación dentro de la propia prueba, sin arrancar el servidor. Comprueba que `/api/health` responde `ok` y que `/api/salud/meta` devuelve PLMN `00101`, un solo gNB (`gnb0`) y 1000 ms de intervalo.
- `pytest.ini` indica dónde están las pruebas (`tests`) y que `backend/` es la raíz de importación, para que funcione `from app.main import app`.

### 4.8 `design/` y `frontend/`

- **`design/stitch/`**: lo descargado de Stitch. `5g_noc_precision_console/DESIGN.md` es la guía visual estricta (colores, tipografías Inter y JetBrains Mono, rejilla de 4 px, radios, estados). Las carpetas por pantalla (`salud_del_sistema`, `logs_de_red`, `seguridad_ue`, `asistente_de_configuraci_n`) contienen el HTML y una captura.
- **`design/logo/`**: SVG del logo NEMO/NEMOTEL en versión clara y oscura, y componentes React. Su README avisa de que el texto NEMOTEL depende de la fuente Inter.
- **`frontend/`**: la interfaz ya está construida (secciones 4.19 a 4.24) y la sirve el propio backend.

> [!note] Incoherencia de marca
> El diseño de Stitch muestra "5G NOC" y "CORE 5G SA", mientras que el logo es NEMO/NEMOTEL. El frontend usa el logo.

### 4.9 `backend/app/modules/salud/schemas.py` · el contrato de datos (Fase 1.1)

Define **la forma** de lo que devolverá la API de Salud. Se escribe antes de conectar datos reales porque, una vez fijada la forma, el frontend y el backend se pueden construir en paralelo y el frontend puede trabajar con datos de ejemplo.

```python
class Estado(str, Enum):
    ok = "ok"              # correcto
    warning = "warning"    # aviso
    serious = "serious"    # grave (fallo funcional, caída de enlace)
    critical = "critical"  # crítico
    nodata = "nodata"      # debería responder y no lo hace
    na = "na"              # no aplica en este laboratorio


class Umbrales(BaseModel):
    warn: float | None = None
    crit: float | None = None


class Metrica(BaseModel):
    value: float | str | None
    unit: str | None = None
    state: Estado
    thresholds: Umbrales | None = None
    ts: datetime
    source: str
```

| Pieza | Para qué sirve |
|---|---|
| `Estado` | Lista cerrada de valores permitidos. Un estado que no exista (`"verde"`, `"raro"`) se rechaza |
| `Umbrales` | Límite de aviso y límite crítico; ambos opcionales porque algunas sondas no tienen límites numéricos |
| `Metrica` | Unidad básica de la pantalla: valor, unidad, estado, umbrales, marca de tiempo y origen del dato |

> [!note] Decisiones de diseño
> - **Actualización:** `Estado` se movió a `backend/app/core/estado.py` (sección 4.25) y `schemas.py` lo importa de allí; el comportamiento es idéntico.
> - Los seis estados salen del diseño: los cuatro de telemetría (correcto, aviso, grave, crítico) más `nodata` y `na`, que se distinguen a propósito.
> - `serious` (grave) no sale de un umbral numérico: se asignará a mano en casos como una caída de enlace. Los umbrales solo producirán `warning` y `critical`.
> - `value` admite número, texto (por ejemplo "Señal fijada (Lock)") o nada.
> - Resuelto en la Fase 3 (sentido «alto» con `>=`, sentido «bajo» con `<=`; ver 4.28). Planteamiento original: algunos umbrales son "por encima de" (uso de RAM) y otros "por debajo de" (espacio libre en disco). El modelo actual todavía no distingue el sentido.

### 4.10 `backend/tests/test_salud_schemas.py` · pruebas del contrato

| Prueba | Qué comprueba |
|---|---|
| `test_estados_son_exactamente_los_seis_del_diseno` | La lista de estados es exactamente `ok`, `warning`, `serious`, `critical`, `nodata`, `na` |
| `test_metrica_valida_se_serializa_a_json` | Una métrica válida se convierte a JSON con estado, valor, umbrales y fecha esperados |
| `test_estado_inventado_se_rechaza` | Un estado como `"raro"` provoca un error de validación que menciona `state` |
| `test_el_estado_se_acepta_como_texto_valido` | El texto `"critical"` se convierte en el estado `Estado.critical` |
| `test_el_valor_admite_numero_texto_o_nada` (×3) | `value` acepta `26.4`, un texto y `None` |
| `test_umbrales_son_opcionales` | Sin umbrales ni unidad, ambos quedan en `None` |

### 4.11 Modelos de los bloques de la pantalla (Fase 1.2)

Se añaden a `schemas.py` los modelos que corresponden a cada zona de la pantalla de Salud del diseño. Cada uno se apoya en `Metrica`, así que todos comparten la misma forma de valor, estado y origen.

| Modelo | Zona de la pantalla | Contenido principal |
|---|---|---|
| `Indicador` | Cualquier celda con una cifra | Una `Metrica` con `id` y `label` («RAM residente», «CPU carga»…) |
| `Punto` y `Serie` | Mini-gráficas (sparklines) | Título, resumen corto («Estable», «Óptimo») y lista de puntos con fecha y valor |
| `ResumenGlobal` | Aviso global superior | Estado, titular, detalle, subsistemas evaluados, total y recuento por estado |
| `Tarjeta` | Las cuatro tarjetas | `id` (`gnb`, `core`, `ues`, `host`), título, subtítulo, estado, indicadores y tendencia opcional |
| `Overview` | Respuesta de `GET /api/salud/overview` | Fecha, `global_status` y las tarjetas |
| `Proceso` | Inspección de proceso | Nombre, PID, hilos, política de planificación e indicadores (memoria, E/S, uptime, reinicios) |
| `Comprobacion` y `TablaComprobaciones` | Tabla de comprobaciones de salud | Filas (un `Indicador` con `detail`), número de sondas y nota |
| `UEConectado` y `TablaUEs` | Tabla de UEs | RNTI, IMSI opcional, SNR, BLER, MCS, bajada y subida, estado y motivo; totales de tráfico |

**Cómo se anidan los modelos** (de fuera hacia dentro):

```
Overview                                   ← respuesta de /overview
├─ ts
├─ global_status: ResumenGlobal            (state, headline, detail, evaluated, total, counts)
└─ cards: [Tarjeta × 4]
   ├─ id, title, subtitle, state
   ├─ indicators: [Indicador]              ← Indicador = Metrica + id + label
   └─ trend: Serie
      └─ points: [Punto(ts, value)]

Proceso                                    ← respuesta de /process/{nombre}
└─ indicators: [Indicador]

TablaComprobaciones                        ← respuesta de /comprobaciones
└─ rows: [Comprobacion]                    ← Comprobacion = Indicador + detail

TablaUEs                                   ← respuesta de /ues
└─ ues: [UEConectado]
```

> [!note] Decisiones de diseño
> - `Tarjeta.id` solo admite `gnb`, `core`, `ues` y `host` (tipo `Literal`): un identificador desconocido se rechaza.
> - El campo del aviso global se llama `global_status` porque `global` es una palabra reservada de Python.
> - En el recuento (`counts`), los estados se serializan como texto: `{"ok": 12, "warning": 1, "nodata": 1}`.
> - Los datos que pueden no estar disponibles son opcionales (`imsi`, `pid`, `hilos`, `policy`, `trend`), de modo que su ausencia no rompe la respuesta.
> - `Comprobacion` hereda de `Indicador`, que a su vez hereda de `Metrica`: una sonda «No aplica» o «Sin datos» usa los estados `na` y `nodata` ya definidos.

### 4.12 `backend/tests/test_salud_bloques.py` · pruebas de los bloques

| Prueba | Qué comprueba |
|---|---|
| `test_overview_se_serializa_con_cuatro_tarjetas` | `Overview` produce JSON con las tarjetas `gnb`, `core`, `ues` y `host`, y la serie de tendencia con 3 puntos |
| `test_el_recuento_global_usa_los_estados_como_texto` | `counts` sale como `{"ok": 12, "warning": 1, "nodata": 1}` |
| `test_tarjeta_con_id_desconocido_se_rechaza` | Un `id` como `router` da error de validación |
| `test_indicador_exige_etiqueta` | Un indicador sin `label` se rechaza |
| `test_punto_sin_valor_se_rechaza` | Un punto de serie sin `value` se rechaza |
| `test_proceso_admite_datos_que_no_se_pueden_leer` | `pid`, `threads` y `policy` pueden ser `None` |
| `test_comprobaciones_con_sonda_no_aplicable_y_sin_datos` | Filas con estados `na` y `nodata`, y su `detail` |
| `test_tabla_de_ues_admite_un_ue_sin_imsi` | Un UE sin IMSI es válido y el RNTI se serializa |
| `test_ue_con_snr_bajo_lleva_su_motivo` | Un UE en aviso conserva su `reason` |

### 4.13 `backend/app/modules/salud/collectors/mock.py` · datos de ejemplo (Fase 1.3)

Fuente de datos de ejemplo para desarrollar el frontend sin el laboratorio. En la Fase 4 los recolectores reales se añadieron en la misma carpeta `collectors/` y devuelven los mismos modelos; esta fuente sigue siendo la predeterminada (`NEMOTEL_SOURCE=mock`).

| Función | Devuelve | Para qué ruta |
|---|---|---|
| `overview(ahora=None)` | `Overview`: aviso global y las cuatro tarjetas con sus tendencias | `GET /api/salud/overview` |
| `proceso(nombre, ahora=None)` | `Proceso` (solo existe `gnb`; otro nombre lanza `KeyError`) | `GET /api/salud/process/{nombre}` |
| `comprobaciones(ahora=None)` | `TablaComprobaciones` con 6 sondas | Tabla de comprobaciones |
| `ues(ahora=None)` | `TablaUEs` con 3 UEs | `GET /api/salud/ues` |

Todas aceptan `ahora` para fijar la fecha en las pruebas. Todos los valores llevan `source="mock"`.

**Ajustes sobre la captura del diseño**, para que los datos sean coherentes entre sí:

- **RAM del gNB al 87 %** (aviso, con límites 80 % y 90 %), en lugar del 91 % de la captura, que con esos límites sería crítico.
- **Totales calculados a partir de la tabla de UEs.** El bitrate total de bajada sale 47,2 Mb/s (28,9 + 14,1 + 4,2) y el BLER medio 0,63 %. La captura mostraba 84,2 Mb/s y 0,02 %, que no cuadraban con su propia tabla.
- **Etiquetas del laboratorio:** `OCUDU CU-DU`, Open5GS `v2.7.6`, banda `n3` y `SISO` (la captura decía OAI, n78 y MIMO 2x2).
- **Recuento global:** 14 subsistemas, con 11 correctos, 2 avisos (RAM del gNB y SNR del UE 4603) y 1 sin datos (sonda RRU). La captura decía «1 Aviso», pero mostraba dos elementos en aviso.
- La memoria residente del proceso (6,96 GB) no lleva umbrales propios: su estado de aviso viene del porcentaje de RAM, no del valor en GB.

### 4.14 `backend/tests/test_salud_mock.py` · pruebas de coherencia

| Prueba | Qué comprueba |
|---|---|
| `test_overview_tiene_las_cuatro_tarjetas_en_orden` | Tarjetas `gnb`, `core`, `ues` y `host` |
| `test_el_recuento_global_cuadra_con_los_subsistemas_evaluados` | `11 + 2 + 1 = 14 = evaluados = total` |
| `test_la_ram_del_gnb_es_87_y_coincide_en_todas_las_pantallas` | Tarjeta, tabla de comprobaciones y titular dicen lo mismo |
| `test_los_estados_con_umbrales_siguen_la_regla_provisional` | Ningún dato de ejemplo contradice su umbral (>= crítico, >= aviso, si no correcto) |
| `test_los_totales_de_la_tarjeta_salen_de_la_tabla_de_ues` | Bitrate, BLER medio y número de UEs cuadran con la tabla |
| `test_el_ue_4603_esta_en_aviso_con_su_motivo` | `0x4603` en aviso con «SNR bajo» |
| `test_comprobaciones_incluyen_una_sonda_sin_datos` | 6 sondas y la RRU en `nodata` sin valor |
| `test_proceso_gnb_tiene_los_datos_de_inspeccion` | PID 1849, 24 hilos, política y 5 indicadores |
| `test_un_proceso_desconocido_lanza_keyerror` | Un proceso que no existe da `KeyError` |
| `test_las_series_acaban_en_la_fecha_indicada` | Las series terminan en `ahora` y están ordenadas en el tiempo |
| `test_la_tendencia_de_ram_sube_14_puntos` | La tendencia va de 73 a 87 con resumen «+14 pp» |
| `test_todo_el_mock_viene_marcado_como_mock` | Todos los indicadores tienen `source="mock"` |
| `test_el_overview_sobrevive_a_ida_y_vuelta_por_json` | Convertir a JSON y volver a validar da el mismo objeto |

> [!tip] Por qué esta prueba de la regla de umbrales
> Evita que se repita el problema de la captura: un dato de ejemplo que contradice sus propios umbrales. Si alguien cambia el mock y deja un estado incoherente, la prueba falla.

### 4.15 `backend/app/modules/salud/router.py` · las rutas de Salud (Fase 1.4)

Se amplía el router del módulo Salud con las rutas que sirven los datos de ejemplo. El prefijo `/api/salud` lo añade `main.py`.

| Ruta | Función | Modelo de respuesta | Comportamiento |
|---|---|---|---|
| `GET /api/salud/meta` | `meta()` | `Meta` | Ya existía: nodo, PLMN, gNB e intervalo |
| `GET /api/salud/overview` | `overview()` | `Overview` | Aviso global y las cuatro tarjetas |
| `GET /api/salud/process/{nombre}` | `process(nombre)` | `Proceso` | Inspección de un proceso; si no existe, responde `404` con `{"detail": "Proceso '<nombre>' no encontrado"}` |
| `GET /api/salud/ues` | `ues()` | `TablaUEs` | Tabla de UEs con totales |
| `GET /api/salud/comprobaciones` | `comprobaciones()` | `TablaComprobaciones` | Las sondas de salud |
| `GET /api/salud/snapshot?ventana=` | `snapshot()` | `Snapshot` | Todos los bloques de una misma lectura, con `errors` por bloque (añadida en la Fase 4) |
| `POST /api/salud/sync` | `sync()` | JSON | Descarta lo guardado y vuelve a leer las fuentes (Fase 4) |

`overview` y `snapshot` aceptan `ventana` = `live`, `15m`, `1h` o `24h`; cualquier otro valor responde `422`.

Conceptos que aparecen en el código:

- **`response_model`:** le dice a FastAPI qué forma debe tener la respuesta. FastAPI la valida y la documenta en `/docs`.
- **`from .collectors import mock as fuente`:** el router no sabe de dónde vienen los datos, solo habla con `fuente`. En la Fase 4 se añadió la fuente real: el router elige `mock` o `real` según `NEMOTEL_SOURCE`, sin cambiar las rutas.
- **`KeyError` convertido en `404`:** `fuente.proceso()` lanza `KeyError` si el nombre no existe, y el router lo traduce a un error HTTP con un mensaje claro.
- Se añadió `/comprobaciones`, que no estaba en la lista inicial de rutas, porque la tabla de sondas es un bloque propio de la pantalla.

### 4.16 `backend/tests/test_salud_rutas.py` · pruebas de las rutas (Fase 1.5)

| Prueba | Qué comprueba |
|---|---|
| `test_overview_devuelve_el_aviso_global_y_las_cuatro_tarjetas` | Tarjetas en orden, estado global `warning`, recuento 11/2/1 y titular |
| `test_overview_incluye_indicadores_con_estado_y_umbrales` | La RAM del gNB: 87, `warning`, umbrales 80/90 y `source` `mock` |
| `test_process_gnb_devuelve_la_inspeccion` | PID, hilos y política de planificación |
| `test_process_desconocido_responde_404_con_mensaje` | `404` y el mensaje exacto |
| `test_ues_devuelve_la_tabla_con_totales` | 3 UEs y totales 47,2 / 7,1 Mb/s |
| `test_comprobaciones_devuelve_seis_sondas_con_una_sin_datos` | 6 sondas y una en `nodata` |
| `test_las_cifras_cuadran_entre_rutas` | El bitrate de la tarjeta de UEs coincide con el total de `/ues` |
| `test_las_rutas_aparecen_en_la_documentacion_automatica` | Las cinco rutas figuran en `/openapi.json` |

### 4.17 `deploy/` · pila de monitorización (Fase 2)

Prometheus guarda las métricas a lo largo del tiempo; `node_exporter` y `process-exporter` son los programas que le entregan los datos del equipo y de cada proceso. Se levantan los tres con un solo fichero de Docker Compose.

| Fichero | Para qué sirve |
|---|---|
| `compose.monitoring.yml` | Define los tres contenedores, sus puertos y volúmenes |
| `prometheus/prometheus.yml` | Dice a Prometheus a quién preguntar y cada cuánto |
| `process-exporter/config.yml` | Dice qué procesos medir: `gnb`, `srsue`, el core (el proceso padre `5gc` y cada función de red) y `mongod` |
| `verificar_fase2.sh` | Script que comprueba, con un resultado claro, que todo funciona |

```mermaid
flowchart LR
    NE[node_exporter<br/>CPU, RAM, disco, red del host] --> P[Prometheus<br/>retención 24 h]
    PE[process-exporter<br/>gnb, srsue, open5gs-*] --> P
    P --> API[Backend NEMOTEL<br/>Fase 4]
```

**Decisiones de configuración**

| Decisión | Motivo |
|---|---|
| Retención de **24 h** (`--storage.tsdb.retention.time=24h`) | Es la que indica el pie de la pantalla de Salud |
| Consulta cada **5 s** (tiempo máximo de respuesta 4 s) | Más estable que 1 s para tendencias e histórico; las cifras en vivo a 1 s llegarán del gNB en las Fases 4 y 5 |
| Prometheus en el puerto **9091** del equipo | Evita choques con otros servicios que usen el 9090 |
| Todos los puertos publicados solo en `127.0.0.1` | No quedan expuestos a la red |
| `node_exporter` con `network_mode: host` | Así las métricas de red son las del equipo y no las de un contenedor; Prometheus lo alcanza por `host.docker.internal` |
| `process-exporter` con `pid: host` y `SYS_PTRACE` | Ve los procesos del equipo, incluidos los del contenedor del core, y puede leer la E/S del gNB, que corre como root |
| Versiones de imagen fijadas | Resultados reproducibles; ver el aviso más abajo |

> [!warning] Etiquetas de imagen: una estaba mal y se corrigió
> Las etiquetas se habían fijado de memoria. El 2026-12-02 se comprobó con `docker manifest inspect` (consulta los metadatos en Docker Hub, sin descargar las imágenes): `prom/prometheus:v2.55.1` y `prom/node-exporter:v1.8.2` **existen** (con variante `linux/amd64`), pero `ncabatoff/process-exporter:0.8.4` **no existe** y la pila habría fallado al arrancar. Se cambió a `0.8.7`, que sí existe y publica `linux/amd64`, `linux/arm` y `linux/arm64`. Las etiquetas `0.8.2` a `0.8.6` y `v0.8.4` tampoco existen.
>
> Sigue sin comprobarse que los contenedores arranquen.

> [!warning] Cómo corre el core: un proceso padre `5gc` y un proceso por función de red
> El compose de `ocudu` arranca el core con `command: 5gc -c open5gs-5gc.yml`. La configuración inicial de `process-exporter` buscaba `open5gs-amfd`, `open5gs-smfd`, `open5gs-upfd`… como procesos separados, y eso resultó ser **correcto**.
>
> Hubo un error intermedio que conviene dejar registrado: al leer el compose y la imagen (2026-12-02, antes de arrancar el laboratorio) se **dedujo mal** que el core era «un único proceso llamado `5gc`», y la configuración se cambió en esa dirección, con la conclusión (también equivocada) de que no se podría medir cada función por separado. Al arrancar el laboratorio de verdad, `ps` mostró que `5gc` es un proceso **padre que lanza cada función de red como proceso hijo**: 11 procesos (`open5gs-nrfd`, `-scpd`, `-amfd`, `-smfd`, `-upfd`, `-ausfd`, `-udmd`, `-pcfd`, `-nssfd`, `-bsfd` y `-udrd`), cada uno con su nombre.
>
> Configuración final: grupos `gnb`, `srsue`, `5gc` (el padre y sus ayudantes del arranque, como el script de entrada y la webui), `mongod` y uno por cada función de red. El script de verificación espera `gnb`, `srsue`, `5gc`, `mongod`, `open5gs-amfd`, `open5gs-smfd` y `open5gs-upfd`.
>
> Consecuencia para el diseño: **sí se puede** mostrar CPU y memoria por función del core (por ejemplo, SMF y UPF para el «Uso SMF/UPF plano»). Lo que `process-exporter` no da son las cifras propias de Open5GS, como las sesiones PDU y los UEs registrados.

**Consultas previstas para la pantalla** (provisionales, se confirmarán en la Fase 4 con datos reales):

| Dato de la pantalla | Consulta (PromQL) |
|---|---|
| CPU del gNB (% de un núcleo; puede pasar de 100) | `100 * sum(rate(namedprocess_namegroup_cpu_seconds_total{groupname="gnb"}[30s]))` |
| CPU del gNB (% del equipo) | `100 * sum(rate(namedprocess_namegroup_cpu_seconds_total{groupname="gnb"}[30s])) / on() count(count(node_cpu_seconds_total{mode="idle"}) by (cpu))` |
| RAM residente del gNB (bytes) | `namedprocess_namegroup_memory_bytes{groupname="gnb",memtype="resident"}` |
| RAM del gNB (% del equipo) | `100 * namedprocess_namegroup_memory_bytes{groupname="gnb",memtype="resident"} / on() node_memory_MemTotal_bytes` (el `on()` es imprescindible: ver 4.26) |
| Hilos del proceso | `namedprocess_namegroup_num_threads{groupname="gnb"}` |
| Uptime del proceso (s) | `time() - namedprocess_namegroup_oldest_start_time_seconds{groupname="gnb"}` |
| Reinicios en 24 h | `changes(namedprocess_namegroup_oldest_start_time_seconds{groupname="gnb"}[24h])` |
| Escritura a disco (logs, PCAP) | `rate(namedprocess_namegroup_write_bytes_total{groupname="gnb"}[30s])` |
| CPU del equipo (%) | `100 * (1 - avg(rate(node_cpu_seconds_total{mode="idle"}[30s])))` |
| RAM del equipo (%) | `100 * (1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)` |
| Disco usado (%) | `100 * (1 - node_filesystem_avail_bytes{mountpoint="/"} / node_filesystem_size_bytes{mountpoint="/"})` |

**El script `verificar_fase2.sh`** comprueba cinco cosas y termina con código 0 (todo bien) o 1 (algún fallo):

1. Prometheus responde.
2. Los tres orígenes (`prometheus`, `node`, `processes`) están activos (`up = 1`).
3. La retención es de 24 h.
4. `node_exporter` mide el equipo (muestra la RAM total).
5. Se ven los procesos del laboratorio (`gnb`, `srsue`, `5gc`, `mongod` y las funciones `open5gs-amfd`, `open5gs-smfd` y `open5gs-upfd`). Si alguno no se ve, da un **aviso** y no un fallo, porque puede que el laboratorio no esté arrancado.

**Cómo se arranca y se comprueba** (con el laboratorio en marcha):

```bash
docker compose -f deploy/compose.monitoring.yml up -d
```

```bash
./deploy/verificar_fase2.sh
```

### 4.18 Qué se ha probado de la Fase 2 y qué no

| Comprobación | Resultado |
|---|---|
| Sintaxis del script (`bash -n`) | Correcta |
| Validación del fichero de Compose (`docker compose config`) | Correcta |
| Lectura de los tres ficheros YAML | Correcta |
| Script contra un Prometheus que no responde | `[FALLO]` claro y código de salida 1 |
| Script contra un Prometheus **simulado** en buen estado | Todo `[OK]`, tres `[AVISO]` por procesos que el simulador no ofrece, código 0 |
| Script contra un Prometheus **simulado** en mal estado | Tres `[FALLO]` (job caído, retención incorrecta, sin procesos), código 1 |
| Arranque de los contenedores reales y medida de los procesos del laboratorio | **Hecho el 2026-12-02** (ver la sección 4.26) |

> [!note] Alcance de la prueba
> El simulador solo comprueba que el script interpreta bien las respuestas de la API de Prometheus. No demuestra que los exporters vean vuestros procesos. Esa demostración se hizo después con el laboratorio real (sección 4.26).

### 4.19 Cambios del backend para poder servir la interfaz

| Cambio                                              | Para qué                                                                                          |
| --------------------------------------------------- | ------------------------------------------------------------------------------------------------- |
| `Meta` gana `lab_name` («ARM-LAB») y `version`      | La cabecera y la barra lateral los muestran sin escribirlos a mano en el frontend                 |
| `Indicador` gana `note` (opcional)                  | El diseño pone una línea de apoyo bajo algunas cifras («Sin pérdida IQ», «0 reinicios fortuitos») |
| `main.py` sirve la carpeta `frontend/` desde `/`    | La interfaz y la API comparten servidor: no hace falta CORS ni Node, basta con `uvicorn`          |
| Ruta comodín `/api/{ruta}` que responde 404 en JSON | Un error de la API sigue siendo JSON y no el texto de error de la interfaz                        |
| `APP_VERSION` en `config.py`                        | Una sola fuente para la versión                                                                   |

`/docs` y `/openapi.json` no cambian: las rutas de la API se registran antes de montar la interfaz.

### 4.20 Frontend de Salud: decisiones de partida

**Sin compilador ni Node.** La interfaz es HTML, CSS y JavaScript con módulos ES nativos, y la sirve el propio backend. Motivos: Node no está instalado en el equipo, no añade dependencias, se puede explicar entera y se prueba abriendo el navegador. Contrapartida: no hay TypeScript, ni empaquetado, ni pruebas de JavaScript con un ejecutor; si el proyecto crece se puede migrar a Vite sin cambiar la estructura de carpetas.

**Diseño estricto.** `css/tokens.css` reproduce las variables de `DESIGN.md` (superficies, tintas, colores de entidad y de estado, radios) con tema oscuro por defecto y claro opcional. Reglas aplicadas: rejilla de 4 px, cero sombras y degradados, bordes de 1 px, insignias de estado con icono y texto, cifras tabulares, tipografía Inter y JetBrains Mono, tablas de filas de 36 px y cabeceras de 32 px.

**Dos ajustes de contraste respecto al diseño**, para cumplir WCAG AA en texto pequeño:

- En el tema claro, el texto atenuado usa `#6b6a65` en lugar de `#898781` (el original da 3,5:1).
- El texto de los estados usa versiones más oscuras en el tema claro y un rojo más claro en el oscuro. Los rellenos, bordes e iconos de estado son exactamente los del diseño.

**Otras decisiones:**

- Los iconos son SVG escritos a mano en `core/icons.js`: no dependen de ninguna fuente externa. Las tipografías Inter y JetBrains Mono se piden a Google Fonts; sin internet se usan las del sistema.
- El LED de «En vivo» es un cuadrado de 8 px con esquinas de 2 px, como indica el diseño para los indicadores lógicos.
- Los controles que no pueden funcionar («Ajustes», «Detalle físico PHY») están desactivados (las ventanas de 15 min, 1 h y 24 h se activaron en la Fase 5 y «Personalizado» se eliminó) y lo dicen, en vez de aparentar que hacen algo.
- Un chip «Datos de ejemplo» aparece en la cabecera mientras algún dato venga de la fuente `mock`, para que nadie confunda los datos de ejemplo con los del laboratorio.

### 4.21 Qué hace cada fichero del frontend

| Fichero | Función |
|---|---|
| `index.html` | Esqueleto: barra lateral, cabecera, zona de contenido y enlace «Saltar al contenido» |
| `js/main.js` | Arranca todo y carga cada módulo cuando se visita su pestaña (`#salud`, `#logs`…) |
| `js/config.js` | Ajustes: dirección de la API, URL de Grafana, retención de 24 h, proceso a inspeccionar |
| `js/core/api.js` | Único fichero que conoce las rutas de la API; traduce los fallos a mensajes comprensibles |
| `js/core/stream.js` | Decide cuándo se piden datos (cada segundo), gestiona pausa, reintentos y estados de conexión |
| `js/core/store.js` | Tablón común: el módulo publica y la cabecera y la barra lateral leen; solo avisa de lo que cambia |
| `js/core/dom.js` | Construye el DOM con `textContent`: ningún dato de la API puede inyectar HTML |
| `js/core/icons.js` | Los iconos SVG |
| `js/core/format.js` | Números con coma decimal, unidades con espacio fino, «hace 2 s», fechas UTC |
| `js/core/status.js` | Los seis estados del contrato y la insignia (icono + texto) |
| `js/core/theme.js` | Tema claro/oscuro guardado en el navegador |
| `js/core/styles.js` | Carga las hojas de estilo que declara un módulo (`styles`), sin duplicarlas (sección 4.25) |
| `js/shared/` | Barra de progreso con marcas de umbral, cabecera de panel, mensajes de estado, selector de gNB y botón de pausa |
| `js/shell/header.js` | Cabecera de tres filas: marca y aviso global, pestañas, filtros |
| `js/shell/sidebar.js` | Logotipo, topología con el estado de cada entidad y datos del equipo |
| `js/shell/shortcuts.js` | Atajos: Espacio (pausa), `g` + letra (cambiar de pestaña), `?` (ayuda) |
| `js/modules/registry.js` | Lista de pestañas: una línea por módulo |
| `js/modules/salud/index.js` | Orquesta la pantalla: pide datos, los pinta y publica en el store |
| `js/modules/salud/*.js` | `banner`, `cards`, `sparkline`, `process`, `checks`, `ues` y `footer`: cada uno dibuja un bloque |
| *Añadidos después:* | |
| `js/modules/salud/control.js`, `secuencia.js` | Panel «Control del laboratorio» y pasos de la secuencia de arranque con tiempos y evidencias (4.38, 4.43) |
| `js/core/i18n.js`, `traductor.js`, `js/i18n/en.js` | Idioma, traducción de lo que se pinta y diccionario español → inglés (4.46) |
| `js/shared/evidencia.js`, `token.js` | Botón y visor «Evidencia»; token de acciones en las cabeceras (4.42, 4.44) |
| `js/shared/pendiente.js`, `js/shell/toast.js`, `js/shell/estado.js` | Vista «en desarrollo», avisos emergentes y cabecera al día en todas las pestañas (4.47) |
| `js/modules/resumen/`, `logs/`, `seguridad-ue/`, `asistente/` | Pantallas de los demás módulos (4.40, 4.47, 13 y registro del Asistente) |
| `js/modules/mapa/index.js` | Pestaña Mapa (4.49); unida en `proyecto-unificado` |

### 4.22 Cómo se conecta todo: el ciclo de un segundo

```mermaid
flowchart TD
    API["API /api/salud/..."] -->|fetch cada 1 s| STREAM[core/stream.js]
    STREAM -->|evento data| SALUD[modules/salud/index.js]
    SALUD -->|pinta| VISTA["banner, cards, process, checks, ues"]
    SALUD -->|publica aviso, topología, conexión, meta| STORE[core/store.js]
    STORE --> HEADER[shell/header.js]
    STORE --> SIDEBAR[shell/sidebar.js]
    HEADER -->|pausa, gNB, tema| STORE
    STORE -->|paused| SALUD
```

1. `stream.js` llama a `load()` del módulo Salud, que pide a la API `meta`, `overview`, `ues`, `comprobaciones` y `process/gnb` a la vez. Solo `overview` es imprescindible: si otra falla, solo esa sección muestra un error.
2. Con la respuesta, el módulo calcula una huella de los datos sin las marcas de tiempo. Si no cambió nada, no repinta (así no parpadea ni se pierde el foco).
3. Si cambió, redibuja los bloques y publica en el store el aviso global, la topología, si hay datos de ejemplo y la hora de la última respuesta.
4. La cabecera y la barra lateral, suscritas al store, actualizan solo lo que cambió.
5. Si el usuario pulsa Espacio o un botón de pausa, el cambio va al store y el módulo detiene el `Stream`. «Forzar sincronización» pide los datos al instante.
6. Al cambiar de pestaña, `unmount()` detiene el `Stream` y las suscripciones.

### 4.23 Cómo reacciona la interfaz según la situación

| Situación | Qué se ve |
|---|---|
| Primera carga | Cuatro esqueletos de tarjeta (solo la primera vez) |
| Funcionando | LED verde «En vivo», «Actualizado hace N s», aviso global con el peor estado |
| Pausa (Espacio o botón) | LED ámbar «Pausado»; la cuenta atrás dice «PAUSADO»; ambos botones cambian a «Reanudar» |
| Fallo puntual de la API | «Reconectando…» y el contenido se atenúa, conservando lo último recibido |
| 3 fallos seguidos | Aviso gris «Sin conexión · la API no responde» (nunca un verde o un aviso heredado) y se oculta «Actualizado» |
| Nunca llegaron datos | En lugar de esqueletos eternos, un mensaje que dice qué pasa, cómo arrancar el servidor y un botón «Reintentar» |
| Falla una sola sección | Esa sección muestra «No se pudo cargar…» y el resto sigue funcionando |
| Estado desconocido que envíe la API | Se trata como «Sin datos», nunca como «Correcto» |
| Sonda sin valor y sin datos | La fila muestra «Inaccesible» con insignia «Sin datos» |
| Sin UEs conectados | Mensaje «No hay UEs conectados en la celda» con qué esperar |

### 4.24 Pruebas del frontend y qué no está comprobado

**Pruebas automáticas** (`backend/tests/test_frontend.py`, sin Node): la interfaz se sirve con su tipo de fichero; `/docs`, `/openapi.json` y la API siguen funcionando; una ruta `/api/...` inexistente da 404 en JSON; todos los `import` de la interfaz apuntan a ficheros que existen (sustituye a un compilador); cada módulo del registro tiene su `index.js`; y ningún fichero inserta HTML con datos (solo `icons.js` asigna `innerHTML`, con constantes). **Resultado: `50 passed`** en toda la batería.

**Comprobado a mano en el navegador integrado** (ventana de 1255×678, sin errores en la consola):

| Comprobación | Resultado |
|---|---|
| Cuatro tarjetas con los mismos datos que devuelve la API | Correcto |
| Aviso global, recuento «14/14 subsistemas · 2 Avisos · 1 Sin datos» y hora UTC del último dato | Correcto |
| Baldosas del proceso, tabla de comprobaciones y tabla de UEs | Correctas |
| Vista «Gráficas» de UEs, con cada barra descrita para lectores de pantalla | Correcta |
| Pausa con la tecla Espacio y con los botones; cuenta atrás «PAUSADO»; reanudar | Correcto |
| Tema claro: cambia, se guarda y cambia el logotipo | Correcto |
| Cambio a `#logs` (vista «en desarrollo») y vuelta a `#salud` | Correcto |
| Parada del servidor: aviso gris «Sin conexión», contenido atenuado | Correcto |

**Fallos encontrados y corregidos durante las pruebas:** la mini-gráfica del Core exageraba una variación de 2 puntos con un zigzag que contradecía la etiqueta «Estable» (ahora la escala nunca es menor que el 25 % del valor medio); los nombres de la barra lateral se cortaban con «…» (ahora se parten en dos líneas); la insignia del UE 4603 mostraba solo «SNR bajo» sin la palabra del estado (ahora «Aviso · SNR bajo»); y una prueba daba un falso positivo por la palabra «innerHTML» en un comentario.

> [!warning] Sin comprobar
> - Firefox, Safari y otros navegadores.
> - Anchos por debajo de 1024 px y móvil (el CSS está escrito, pero no se ha visto).
> - Lector de pantalla y recorrido completo con el teclado.
> - Comparación píxel a píxel con las capturas del diseño.
> - Las tipografías Inter y JetBrains Mono (no se confirmó si se cargaron).
> - Comportamiento con datos reales que cambian cada segundo: probado después con el laboratorio real (sección 14), salvo la tabla de UEs con tráfico.
> - No hay pruebas de JavaScript con un ejecutor, porque falta Node.

### 4.25 Kit de arranque para que los compañeros desarrollen los módulos

> [!abstract] Para qué sirve
> Salud ya está construida y sirve de modelo. El kit deja listo todo lo necesario para que cada compañero desarrolle su pestaña (Logs, Seguridad UE, Asistente) en su propia rama, sin pisarse y sin tener que adivinar cómo se hace: plantillas que funcionan, una guía paso a paso, revisores automáticos, pruebas automáticas en GitHub y una lista de comprobación para cada pull request.

#### Qué contiene

| Pieza | Ruta | Para qué sirve |
|---|---|---|
| Plantilla de módulo del backend | `backend/app/modules/_plantilla/` | Un módulo mínimo que funciona (contrato, datos de ejemplo y rutas), listo para copiar |
| Pruebas de esa plantilla | `backend/tests/test_plantilla.py` | Mantienen la plantilla válida y sirven de modelo para las pruebas de cada módulo |
| Plantilla de módulo del frontend | `frontend/js/modules/_plantilla/index.js` | Una pantalla mínima que pide `/api/<id>/listado` y la dibuja con los componentes comunes |
| Estados comunes | `backend/app/core/estado.py` | Los seis estados, importables por cualquier módulo |
| Estilos por módulo | `frontend/js/core/styles.js` | Cada módulo declara sus hojas de estilo sin editar `index.html` |
| Guía del equipo | `docs/MODULOS.md` | El paso a paso completo: 13 secciones (hoy 14: se añadió «Idiomas», sección 4.46) |
| Revisores por zona | `.github/CODEOWNERS` | GitHub pide la revisión de quien mantiene la base cuando se tocan zonas compartidas |
| Integración continua | `.github/workflows/pruebas.yml` | Ejecuta `pytest` en GitHub con cada subida a `main` y cada pull request |
| Lista de comprobación | `.github/pull_request_template.md` | Aparece sola al abrir un pull request |
| Dependencias por módulo | marcador al final de `backend/requirements.txt` | Cada módulo añade las suyas en un sitio acordado |
| Comprobaciones del kit | `backend/tests/test_kit_de_arranque.py` | Vigilan que lo que prometen la guía, CODEOWNERS y el flujo exista de verdad |

#### El camino de un compañero

```mermaid
flowchart LR
    A["Clonar y ejecutar pytest"] --> B["Crear la rama feat/id"]
    B --> C["Copiar _plantilla<br/>(backend y frontend)"]
    C --> D["Contrato, datos de ejemplo,<br/>rutas y pruebas"]
    D --> E["Pantalla sobre<br/>los datos de ejemplo"]
    E --> F["Pull request a main"]
    F --> G["GitHub ejecuta pytest<br/>y pide revisión"]
    G --> H["Fusión en main"]
```

#### Las dos plantillas

**Backend (`_plantilla/`).** Contiene `schemas.py` (el contrato: `Elemento` y `Listado`), `collectors/mock.py` (tres elementos de ejemplo con estados distintos y una función `elemento()` que lanza `KeyError` si no existe), `router.py` (dos rutas, `/listado` y `/elementos/{id}` con 404 y mensaje claro) y un `README.md` con los pasos y las reglas.

Su carpeta empieza por `_`, y `main.py` ignora las carpetas que empiezan así, por eso no se monta como módulo real. Para usarla basta con copiarla con el nombre del módulo:

```bash
cp -r backend/app/modules/_plantilla backend/app/modules/logs
```

**Frontend (`_plantilla/index.js`).** Exporta `mount` y `unmount` como exige el contrato de módulos, crea un `Stream` que pide `/api/<ID>/listado` cada 2 s, dibuja una tabla con la insignia de estado de cada fila y trata el caso vacío y el de error con los mensajes comunes. No está en `registry.js`, así que no aparece como pestaña. En el comentario de cabecera explica cómo copiarla y qué cambiar.

> [!warning] Diferencia entre el id del frontend y la carpeta del backend
> Una carpeta de Python no admite guion, así que el módulo de Seguridad UE tiene `seguridad-ue` como id en el frontend y `seguridad_ue` como carpeta del backend. La API se monta con el nombre de la carpeta del backend, y el frontend debe pedir `/api/seguridad_ue/...`. Está avisado en `docs/MODULOS.md` (sección 2).

#### Tres cambios en el núcleo que hizo falta hacer

1. **`Estado` pasa a `app/core/estado.py`.** Antes vivía dentro del módulo Salud. Si no se movía, Seguridad UE o Logs habrían tenido que importar de Salud o definir sus propios estados, y el color de un «Aviso» podría significar cosas distintas en cada pestaña. Ahora los módulos importan del núcleo (dirección de dependencia correcta: módulos → núcleo). `salud/schemas.py` lo importa de allí, así que nada de lo existente cambia ni se rompió ninguna prueba.
2. **`main.py` ignora las carpetas que empiezan por `_`.** Es lo que permite tener `_plantilla` dentro de `modules/` sin que se publique como API.
3. **Los estilos de cada módulo los carga el propio módulo.** Antes `index.html` enlazaba `css/salud.css`, así que cada compañero habría tenido que editar `index.html` para añadir el suyo, y ese fichero se habría llenado de conflictos de git. Ahora un módulo declara `styles: ["css/logs.css"]` en su `index.js`, y `main.js` las carga con `core/styles.js` antes de dibujar el módulo. No duplica una hoja que ya está cargada, y si una hoja falla avisa por consola y la vista sigue funcionando. Salud ya usa este mecanismo.

#### La guía `docs/MODULOS.md`

| Sección | Qué cuenta |
|---|---|
| 1. La idea | Un módulo son tres cosas: carpeta del backend, carpeta del frontend y una rama |
| 2. Reparto | Tabla de pestañas, ids, ramas y responsables (por asignar), con el aviso de los guiones |
| 3. Preparar el entorno | Clonar, crear el entorno de Python, `pytest` y el servidor. No hace falta Node |
| 4. Crear tu módulo | Los comandos exactos para copiar las dos plantillas y adaptarlas |
| 5. Orden de trabajo | Contrato, datos de ejemplo, rutas y pruebas, frontend, pull request, datos reales |
| 6. Qué se puede tocar | Tabla de zonas: propias, compartidas y de una línea |
| 7. Estados y colores | Importar de `core/estado`; un dato que no responde es `nodata`, nunca `ok` |
| 8. Ramas y pull requests | Actualizar desde `main` a menudo y abrir el pull request |
| 9. Dependencias nuevas | Al final de `requirements.txt`, bajo un comentario con el módulo |
| 10. Servicio de acciones | **Propuesta** de un servicio único para acciones con efecto real (campos, estados y rutas), pendiente de acordar |
| 11. Decisiones abiertas | Primera tarea y preguntas por resolver de Logs, Seguridad UE y Asistente |
| 12. Proteger `main` | Los ajustes de GitHub que hacen obligatorios los revisores y las pruebas |
| 13. Problemas conocidos | `ensurepip`, git desde otra carpeta, aviso de `httpx` y tipografías sin internet |

#### Revisores: `.github/CODEOWNERS`

Asigna a quien mantiene la base (`@borgg16`, el propietario del repositorio) las zonas compartidas: `backend/app/core/`, `main.py`, `requirements.txt`, las plantillas, `frontend/js/core|shared|shell/`, `registry.js`, los CSS comunes, `index.html`, `design/`, `docs/` y `.github/`. Las carpetas de cada módulo quedan como líneas comentadas con el marcador `@usuario`, para rellenar cuando se sepa quién se encarga de cada pestaña. No se escribió ningún usuario inventado.

> [!warning] Solo avisa si no se activa la protección de `main`
> CODEOWNERS pide la revisión automáticamente, pero solo es obligatoria si en GitHub (Settings → Branches) se activa «Require review from Code Owners». Esos pasos están en `docs/MODULOS.md` (sección 12) y los tiene que dar quien administra el repositorio.

#### Integración continua: `.github/workflows/pruebas.yml`

```yaml
name: Pruebas
on:
  push:
    branches: [main]
  pull_request:
jobs:
  pytest:
    name: pytest
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
          cache: pip
          cache-dependency-path: backend/requirements.txt
      - run: pip install -r backend/requirements.txt
      - working-directory: backend
        run: pytest
```

| Elemento | Qué hace |
|---|---|
| `on: push (main)` y `on: pull_request` | Se ejecuta en cada subida a `main` y en cada pull request, así que ninguna fusión llega sin pasar por las pruebas |
| `runs-on: ubuntu-latest` | Un Linux limpio de GitHub, con el mismo Python 3.12 del laboratorio |
| `actions/checkout@v4` | Descarga el código |
| `actions/setup-python@v5` con `cache: pip` | Instala Python 3.12 y reutiliza las dependencias entre ejecuciones para ir más rápido |
| `pip install -r backend/requirements.txt` | Instala las dependencias del proyecto |
| `working-directory: backend` y `pytest` | Ejecuta toda la batería, incluidas las comprobaciones estáticas de la interfaz |

Es una comprobación mínima: no hay análisis de estilo del código, ni pruebas de JavaScript con un ejecutor, ni despliegue. El nombre de la comprobación que hay que exigir en la protección de `main` es **`pytest`** (el trabajo del flujo «Pruebas»).

#### Plantilla de pull request: `.github/pull_request_template.md`

Aparece sola al abrir un pull request. Pide qué cambia y a qué módulo pertenece, y trae una lista de comprobación: `pytest` pasa en local; solo se tocaron carpetas propias; el contrato está definido y lo opcional es opcional; hay datos de ejemplo coherentes con `source="mock"`; hay pruebas de las rutas con el caso 404; un dato que no responde es `nodata`; el frontend usa los componentes comunes; los estilos están declarados en `styles` sin editar `index.html`; las dependencias nuevas van al final de `requirements.txt`; y la pantalla se probó en el navegador. Además pide explicar cualquier zona compartida que se haya tocado y cómo probar el cambio.

#### Pruebas del kit

| Fichero | Pruebas | Qué vigila |
|---|---|---|
| `test_plantilla.py` | 6 | La plantilla funciona: listado, 404 con mensaje, detalle opcional, fecha fija en el mock, estados del núcleo y que **no** se monta en la aplicación real |
| `test_kit_de_arranque.py` | 7 | Las rutas de CODEOWNERS existen; no hay responsables inventados; el flujo de pruebas es YAML válido y ejecuta `pytest` en `backend`; la plantilla de pull request trae su lista; la guía nombra ficheros que existen; cada módulo real tiene `router.py` y `schemas.py`; solo se montan los módulos que no empiezan por `_` |
| `test_frontend.py` (ampliado) | 3 más | Las hojas de estilo que cargan los módulos existen; `index.html` no enlaza los estilos de ningún módulo; la plantilla del frontend no está en el registro |

**Resultado: `66 passed`** (50 anteriores y 16 nuevas), con el aviso de `httpx` ya descrito.

**Comprobado además de las pruebas:**

- **Copia de la plantilla.** Se copió `_plantilla` como módulo nuevo y, sin tocar nada más, `/api/<módulo>/listado` respondió 200 con los tres elementos, el caso inexistente dio 404, la ruta apareció en `/docs`, y la plantilla original siguió sin montarse. La copia se borró después.
- **Estilos por módulo, en el navegador.** `css/salud.css` lo carga ahora `main.js`; la pantalla se ve igual, no hay hojas duplicadas al cambiar de pestaña y volver, y no hay errores en la consola.
- **Tres fallos de las propias pruebas, ya corregidos.** Dos comprobaciones tomaban por rutas reales las que citan los comentarios de la plantilla (`./logs/index.js`, `css/<id>.css`), y otra usaba un atributo que esta versión de FastAPI no expone en las rutas incluidas. Eran errores de las comprobaciones, no del código.

> [!warning] Sin comprobar
> - **El flujo de pruebas no se ha ejecutado nunca en GitHub.** Se validó como YAML y se comprobó su contenido, pero la primera ejecución real es pendiente. Solo entonces aparecerá la comprobación `pytest` entre las que se pueden exigir.
> - **CODEOWNERS no se ha validado en GitHub.** Se comprobó que todas las rutas existen, pero no que GitHub acepte el formato ni el usuario.
> - **La protección de `main` no está activada.** Hay que hacerla en GitHub (sección 12 de la guía).
> - **Un compañero real todavía no ha seguido la guía** (sigue pendiente). Solo se ha simulado la copia de la plantilla.
> - **El servicio de acciones solo es una propuesta.** No existe código; Seguridad UE y Asistente dependen de él.
> - **El kit está sin commit y sin subir a GitHub.** El commit del frontend (`dfb94a2`) sí está subido.

### 4.26 Verificación real de la Fase 2 con el laboratorio

Hasta aquí la pila de monitorización solo se había comprobado con un Prometheus simulado. El 2026-12-02 se probó con el laboratorio de verdad.

**Dónde se hizo.** En un equipo con Ubuntu 24.04 nativo (x86_64, 16 núcleos, 15 GB de RAM) que tiene instalado el laboratorio completo (`gnb`, `srsue`, los scripts `arm-*` y la imagen del core de Open5GS). **No era la distro WSL `ARM-Ubuntu`** que describe el `LEEME` del laboratorio, así que la duda de cómo se comporta la pila en WSL sigue abierta.

**Cómo se montó.**

1. El core de Open5GS se levantó con `docker compose up -d 5gc` desde `~/arm/ocudu/docker` (Docker no pide contraseña en este usuario); quedó sano en 25 s.
2. El gNB y el UE los lanzó el usuario con `arm-lab` en tmux, porque necesitan `sudo`. El gNB mostró al UE con RNTI 4601.
3. La pila se arrancó con `docker compose -f deploy/compose.monitoring.yml up -d`, que descargó las tres imágenes (`prom/prometheus:v2.55.1`, `prom/node-exporter:v1.8.2`, `ncabatoff/process-exporter:0.8.7`).

**Procesos que ve `process-exporter`** (comprobado con `ps` en el equipo y con el script):

| Grupo | Procesos | Observación |
|---|---|---|
| `gnb` | 1 | Corre como root |
| `srsue` | 1 | |
| `5gc` | 6 | El proceso padre del core y sus ayudantes del arranque (script de entrada y webui); 37 hilos y 220 MB en conjunto |
| `mongod` | 1 | Base de datos de suscriptores, dentro del contenedor del core (123 MB) |
| `open5gs-amfd`, `-smfd`, `-upfd`, `-nrfd`, `-scpd`, `-ausfd`, `-udmd`, `-pcfd`, `-nssfd`, `-bsfd`, `-udrd` | 1 cada uno | Las 11 funciones de red, cada una como proceso propio; `open5gs-smfd` tiene 37 hilos y 52 MB, `open5gs-amfd` 45 MB y `open5gs-upfd` 32 MB |

**Script de verificación:** los cinco bloques en `[OK]` y código de salida 0. En la primera pasada dio un falso fallo en la retención (ver más abajo).

**Consultas de la tabla 4.17 contra datos reales** (valores del momento de la prueba, con unos dos minutos de datos):

| Dato | Valor | Observación |
|---|---|---|
| CPU del gNB (% de un núcleo) | 193 a 195 | Casi dos núcleos ocupados |
| CPU del gNB (% del equipo) | 12,17 | Con 16 núcleos |
| RAM residente del gNB | 2.722 MB | |
| RAM del gNB (% del equipo) | 17,75 | Tras corregir la consulta (ver más abajo) |
| Hilos del gNB | 13 | |
| Uptime del gNB | 1 min 36 s | |
| Reinicios del gNB en 24 h | 0 | |
| Escritura del gNB | 0 KB/s | Aunque `gnb.log` crece (+16 KB en 1 s) |
| CPU del grupo `5gc` (padre y ayudantes) | 0,00 | Sin tráfico |
| RAM del grupo `5gc` | 220 MB | |
| RAM de las 11 funciones de red (suma) | 260 MB | Valor sumado a mano de la tabla de grupos; la consulta se escribiría con `sum(...{groupname=~"open5gs-.*"})` (sin probar) |
| CPU de `srsue` | 42,84 | |
| CPU del equipo (%) | 26,12 | |
| RAM del equipo (%) | 74,85 | |
| Disco usado (%) | 47,36 | `mountpoint="/"` funciona |

**Cuatro problemas que solo aparecieron al probar de verdad, ya corregidos:**

1. **La imagen `ncabatoff/process-exporter:0.8.4` no existe.** La pila no habría arrancado. Se cambió a `0.8.7` tras comprobar los metadatos con `docker manifest inspect`.
2. **Faltaba el proceso padre `5gc`, y una deducción mía fue errónea.** La configuración inicial ya buscaba las funciones de red (`open5gs-amfd`…), pero no el padre `5gc` ni `mongod`. Al leer el `docker-compose` deduje por error que el core era un solo proceso y reescribí la configuración en ese sentido; la prueba real lo desmintió (el core son el padre `5gc` más 11 procesos hijo). La configuración final lleva los dos: el grupo `5gc`, `mongod` y un grupo por función.
3. **El script daba un fallo falso en la retención.** Esperaba el texto `24h`, pero Prometheus informa de su retención normalizada como `1d`. El script acepta ahora las dos formas.
4. **La consulta del porcentaje de RAM del gNB no devolvía nada.** Las series del proceso y del equipo tienen etiquetas `job` e `instance` distintas, así que la división no las emparejaba. Con `/ on() node_memory_MemTotal_bytes` funciona. Es una lección general: toda consulta que combine métricas de `process-exporter` con métricas de `node_exporter` necesita `on()`.

**Lo que esto cambia para el diseño:**

- El «CPU carga %» de la tarjeta del gNB necesita una definición: los 64 % del diseño eran un dato de ejemplo, y el gNB real usa unos 1,9 núcleos (≈12 % del equipo).
- Las «E/S de escritura» del gNB no se pueden obtener con `process-exporter` tal como está: dan 0 aunque el proceso escribe en su log.
- El detalle por función de red del core (SMF, UPF…) **sí** está disponible: cada función es un proceso con su propio grupo. Lo que falta son las cifras de Open5GS (sesiones PDU, UEs registrados), que solo darían sus métricas propias.

> [!warning] Sin comprobar
> - Las métricas propias de Open5GS (`/metrics`) y el WebSocket del gNB: se inspeccionaron después (sección 4.27).
> - El comportamiento con tráfico real (no se ejecutó `iperf3`): el core estaba en reposo.
> - El histórico: solo había unos minutos de datos, así que no se probaron las ventanas de 15 min, 1 h y 24 h ni la retención efectiva.
> - La pila en la distro WSL `ARM-Ubuntu` (`pid: host`, el montaje `rslave` y `SYS_PTRACE` allí).
> - La estabilidad de la pila a lo largo de horas.

### 4.27 Qué datos reales hay para cada bloque de la pantalla de Salud

Con el laboratorio en marcha (2026-12-02) se inspeccionaron las tres fuentes de datos reales que alimentarán la pantalla: Prometheus (procesos y equipo), el WebSocket del gNB y las métricas del core.

**El WebSocket del gNB** (`ws://172.19.1.1:8001`, activo porque el gNB corre con `gnb_zmq.yaml`, que lleva `remote_control` y `metrics`):

- No emite nada al conectarse: hay que enviar `{"cmd": "metrics_subscribe"}` (orden de solo lectura). El primer mensaje es la confirmación y los siguientes son las métricas, periódicas.
- Llegan dos clases de mensaje: `du` y `cells`. Muestra real guardada en `backend/tests/fixtures/gnb_ws_muestra.json`.
- `cells[0].cell_metrics` trae datos de la celda (PCI, latencias, errores de PDCCH, uso de PUCCH…) y `cells[0].ue_list[]` trae un elemento por UE con `rnti`, `ue`, `cqi`, `dl_brate`, `ul_brate`, `dl_mcs`, `ul_mcs`, `dl_nof_ok`, `dl_nof_nok`, `ul_nof_ok`, `ul_nof_nok`, `pucch_snr_db`, `pusch_rsrp_db`, `ta_ns`, `bsr` y más.
- **El RNTI viene en decimal:** 17921 equivale a `0x4601`, el mismo UE «4601» del diseño.
- **No hay IMSI** en ningún campo.
- **El SNR sin medida llega como `-99.9`** (el UE estaba en reposo). Es un valor centinela, no un SNR: se tiene que tratar como «sin datos».
- El BLER no viene calculado: sale de `nof_nok / (nof_ok + nof_nok)`.

**Las métricas propias del core** (Open5GS):

- El `open5gs-5gc.yml` tiene bloque `metrics` en el **SMF** (`127.0.0.4:9090`) y en el **PCF** (`127.0.0.13:9090`). El AMF no lo tiene.
- Son direcciones de loopback **dentro del contenedor**: desde el equipo no responden (se probó `10.53.1.2`, `127.0.0.4` y `127.0.0.5`).
- Desde dentro del contenedor (`docker exec`) sí responden, con 29 y 12 series. Entre ellas: `ues_active`, `bearers_active`, `fivegs_smffunction_sm_sessionnbr`, `fivegs_smffunction_sm_pdusessioncreationsucc` y `fivegs_pcffunction_pa_sessionnbr`.
- «UEs registrados» no tiene métrica de AMF; `ues_active` del SMF (UEs con sesión) sería una aproximación.
- Para llegar a ellas hay tres caminos, sin decidir: ejecutar la consulta con `docker exec` desde el backend; un contenedor auxiliar que comparta la red del contenedor del core; o cambiar las direcciones en la configuración del core (es lo más invasivo, porque toca el laboratorio).

**Estado de cada bloque de la pantalla con datos reales:**

| Bloque | Fuente real | Estado |
|---|---|---|
| Aviso global y estado de cada elemento | Evaluador con umbrales (Fase 3) | Falta construirlo |
| gNB: RAM, CPU, hilos, uptime, reinicios, tendencia | Prometheus (`process-exporter`) | Datos disponibles y consultas probadas; falta el recolector |
| gNB: CPU «%» | Prometheus | Hay que definir la base (≈194 % de un núcleo, ≈12 % del equipo) |
| gNB: disco `/var` | Prometheus (`node_exporter`) | Disponible |
| Core: CPU y RAM por función de red | Prometheus (`process-exporter`, 11 grupos) | Disponible |
| Core: sesiones PDU | Métricas del SMF dentro del contenedor | Datos existen; falta el camino hasta ellos |
| Core: UEs registrados | `ues_active` del SMF (aproximación) | Datos existen; falta el camino |
| Core: sparkline SMF/UPF | Prometheus (CPU de `open5gs-smfd` y `-upfd`) | Disponible |
| UEs: en celda, bitrate, BLER medio | WebSocket del gNB (`ue_list`) | Datos capturados; falta el cliente con reconexión |
| Tabla de UEs: RNTI, SNR, BLER, MCS, bajada y subida | WebSocket del gNB | Disponible, salvo el IMSI |
| Tabla de UEs: IMSI | Ninguna conocida | Sin fuente |
| Host: CPU, RAM | Prometheus (`node_exporter`) | Disponible |
| Host: temperatura del SoC, enlace SFP+ | — | Sin comprobar en este equipo; probablemente «No aplica» |
| Inspección de proceso: PID, hilos, política RT | Prometheus + lectura de `/proc` | Hilos disponibles; PID y política exigen que el backend corra en el equipo |
| Inspección: E/S de lectura (SDR) | — | No aplica con radio ZeroMQ |
| Inspección: E/S de escritura | Prometheus | Da 0 aunque el log crece: no sirve tal cual |
| Comprobaciones: GPS/1PPS, RRU | — | No aplican en este laboratorio |
| Comprobaciones: latencia N3 (UPF) | — | Sin fuente; habría que medirla |
| Pie: retención de 24 h | Configuración de Prometheus | Disponible |
| Ventanas de 15 min, 1 h y 24 h | Prometheus (`query_range`) | Datos disponibles; falta la ruta del histórico |

**Qué falta para que la aplicación funcione con datos reales**, por fases (estimaciones mías, sin medir, para una persona con experiencia y con mi ayuda):

| Fase | Contenido | Estimación |
|---|---|---|
| 3 | Fichero de umbrales y evaluador de estados, con pruebas | 1 a 1,5 jornadas |
| 4 | Recolectores reales: cliente de Prometheus, cliente del WebSocket del gNB con reconexión, acceso a las métricas del core y marcas «No aplica» | 3 a 5 jornadas (la incertidumbre del JSON del gNB está resuelta) |
| 5 | Tiempo real por WebSocket hacia el navegador, «Forzar sincronización» y ruta de histórico | 1,5 a 2,5 jornadas |
| 6 | Contenedor, CORS, arranque con un solo comando | 1 a 2 jornadas |
| Frontend | Conectar las ventanas al histórico, retirar el chip «Datos de ejemplo», revisar tamaños pequeños y accesibilidad | 2 a 4 jornadas |

Un primer hito útil, más corto que todo lo anterior: Fases 3 y 4 parciales con la CPU y la RAM de los procesos, el equipo y la tabla de UEs reales, dejando lo demás como «No aplica» o con datos de ejemplo marcados.

### 4.28 Fases 3 a 6: del dato real a la pantalla

**Fase 3 · umbrales y evaluador (commit `5153dd1`).** Los límites de aviso y crítico viven en
`backend/app/modules/salud/umbrales.yaml` (RAM, CPU, disco y temperatura del host, RAM/CPU del gNB y del core,
SNR y BLER por UE). Un cargador valida el fichero y falla con un mensaje claro si algo no cuadra. El evaluador
(`evaluador.py`) son funciones puras: `evaluar(valor, límites)`, `peor(estados)` y `recuento(estados)`.
Reglas: sentido «alto» compara con `>=` y sentido «bajo» (SNR) con `<=`; el orden de gravedad es
`na < ok < nodata < warning < serious < critical`, de modo que **«sin datos» nunca cuenta como «correcto»** y
lo «no aplicable» (GPS 1PPS, RRU, N3/UPF, con su motivo en el YAML) no entra en el recuento.

**Fase 4 · datos reales (commit `b4c6489`).** `collectors/real.py` monta cada lectura con cuatro fuentes:
Prometheus (host, procesos), WebSocket del gNB (UEs, tráfico, SNR, BLER), métricas del SMF leídas con
`docker exec` (UEs registrados y sesiones PDU) y `/proc` con psutil (PID, hilos, política de planificación).
Todos los bloques de una respuesta salen de **una misma lectura**, guardada 1 s (`_CACHE`, por ventana).
Decisiones: IMSI queda vacío (el gNB no lo ofrece); la CPU del gNB y del core se expresa como % de toda la
máquina; Prometheus caído no significa gNB parado (se distinguen); un UE inactivo no es un fallo.
Hallazgo corregido: con 0 UEs el SMF no publica la serie de sesiones; se interpreta como 0, no como «sin datos»
(comprobado en vivo: `sesiones_pdu = 0.0`, estado correcto). La temperatura real del SoC llegó a 71 °C.
Nuevas rutas: `GET /api/salud/snapshot?ventana=live|15m|1h|24h` y `POST /api/salud/sync`; el fallo de un bloque
se reporta en `errors` sin tumbar el resto.

**Fase 5 · frontend (commit `e91c35c`).** La pantalla pide un único `snapshot` por segundo con la ventana del
store; los botones En vivo / 15 min / 1 h / 24 h están activos y refrescan al cambiar; «Sincronizar» hace POST
a `/sync` y avisa si falla; la tabla de UEs muestra «—» cuando no hay medida (antes `null` se pintaba como 0,0).
Se eliminó el botón deshabilitado «Personalizado…» (no existía backend para él). Verificado en el navegador:
estado global real, chip «Datos de ejemplo» oculto con fuente real, sin errores de consola.

**Fase 6 · arranque.** `scripts/arrancar.sh` (con `--mock`) levanta la pila de monitorización y la API;
`scripts/parar.sh` la detiene. El backend corre en el equipo y no en contenedor porque necesita `/proc` y Docker.

**Aplazado a propósito:** empuje por WebSocket (el sondeo de 1 s basta hoy y un snapshot único ya garantiza
coherencia) y contenedor para el backend.

**Pruebas:** 245 pasan. **Sin comprobar todavía:** la tabla de UEs con un UE real conectado al gNB (requiere
arrancar gNB y UE con `sudo`, el laboratorio estaba parado salvo el core).

**Corregido después:** con el gNB detenido, Prometheus seguía devolviendo 0 para RAM y CPU y salían como «0,0 correcto». Ahora, si el grupo no tiene procesos, esas medidas pasan a «sin datos» y la tarjeta sigue crítica por el proceso detenido (comprobado en vivo; 245 tests).

### 4.29 Monitorización incompleta en vivo: dos causas y su arreglo (2026-12-03)

**Síntoma.** Con el laboratorio en marcha, la pantalla solo mostraba bien el UE y las cifras del core (UEs registrados y sesiones). El gNB, el host y la CPU/RAM del core salían «sin datos», y el titular culpaba a «Uso de memoria gNB». Lo que funcionaba eran justo las fuentes que no pasan por Prometheus: el WebSocket del gNB y `docker exec` al core.

**Causa 1: salto atrás del reloj.** El equipo arrancó con el reloj unos 11 minutos adelantado. Docker levantó la pila antes de que NTP lo corrigiera (`systemd-timesyncd` sincronizó a las 20:15:58). Prometheus guardó muestras con hora «futura» y, tras la corrección, descartaba todas las nuevas por ser más antiguas que la última guardada (`Append failed … out of bounds`, más de 1200 descartes por minuto). Los tres objetivos aparecían «up», pero la consulta `up` devolvía una lista vacía. Por sí solo se habría arreglado unos 11 minutos después, cuando el reloj alcanzara a la última muestra.

- **Arreglo de raíz:** `deploy/prometheus/prometheus.yml` acepta muestras hasta 30 min más antiguas que la última (`storage.tsdb.out_of_order_time_window: 30m`). Se validó con `promtool check config`, se reinició Prometheus y volvió a ingerir al momento, sin borrar datos.
- **Arreglo en la aplicación:** nueva consulta `count(up)` y fila «Métricas del sistema (Prometheus)», la primera de la tabla, para que el titular señale la causa. Distingue tres casos: «Recibiendo», «no responde» y «responde pero no tiene muestras recientes (salto del reloj)». Además, sin muestras recientes, la temperatura ya no se da por «sin sensor», sino «sin datos».

**Causa 2: `process-exporter` no reclasifica procesos.** El gNB y el UE se lanzan desde tmux (`arm-lab`). El proceso nace como un script y luego hace `exec` a `gnb` con el mismo PID. `process-exporter` decide el grupo de cada PID la primera vez que lo ve y, por defecto, no vuelve a mirar su nombre, así que el gNB quedaba como «otro» para siempre: «Proceso gnb: Detenido» con el gNB en marcha. Explica también el `5gc` a 0 del día anterior (arranca mediante un script de entrada del contenedor).

- **Arreglo:** opción `--recheck` en `deploy/compose.monitoring.yml`.
- **Prueba:** un proceso que nace como `bash` y a los 6 s hace `exec` a un ejecutable llamado `gnb` (copia de `sleep`). Con `--recheck`, el grupo `gnb` pasó de 1 a 2 procesos tras el `exec` y volvió a 1 al terminar.

**Mejora del titular.** Cuando el peor estado está en una tarjeta y no en una fila, el titular decía «Servidor host fuera de rango». Ahora nombra el indicador y el umbral: «Servidor host: Temp. SoC a 93,4 °C · Umbral de crítico rebasado (aviso 75, crítico 85)».

**Resultado en vivo** (servidor de prueba en el puerto 8010):
- gNB: RAM 17,8 %, CPU 10,6 %, PID 4686.
- Core: 11/11 funciones, 1 UE y 1 sesión.
- Host: CPU 24 %, RAM 53 %.
- UE `0x4601` en celda.
- Chip «Datos de ejemplo» oculto.
- Estado global **crítico por una alerta real**: la temperatura del SoC entre 92 y 95 °C.
- Pruebas: 250 pasan (5 nuevas).

### 4.30 El UE con tráfico: cómo se prueba y qué se corrigió (2026-12-03)

**Cómo generar tráfico.** El UE vive en el espacio de red `ue1`, con la IP `10.45.1.2` en `tun_srsue`. El laboratorio trae `arm-test`, con tres modos:

| Orden | Qué hace | ¿`sudo`? |
|---|---|---|
| `ping -c 20 10.45.1.2` | Ping del equipo al UE: tráfico ligero en bajada y subida | No |
| `arm-test ping` | Pings en ambos sentidos (equipo, UPF, AMF y core hacia el UE y viceversa) | Sí |
| `arm-test iperf` | `iperf3` TCP 5 s y UDP 50 Mb/s 5 s del equipo al UE (servidor dentro de `ue1`) | Sí |
| `arm-test inet` | Activa NAT y hace ping a 8.8.8.8 desde el UE | Sí |

**Qué se ve en NEMOTEL.** En la tabla de UEs: SNR, BLER, MCS y bajada/subida del RNTI `0x4601`. En la tarjeta UEs: bitrate total y BLER medio. Sin tráfico, SNR y BLER salen «—» y el estado es «Sin tráfico».

**Prueba con ping** (8 paquetes, 0 % de pérdida, RTT medio 32 ms): BLER 0 %, MCS de bajada 27, unos 0,01–0,02 Mb/s.

**Fallo encontrado:** el SNR seguía vacío con tráfico. El código leía solo `pucch_snr_db` (canal de control), que con radio ZeroMQ llega siempre como −99,9. El mensaje real con tráfico traía `pusch_snr_db` = 2,81 dB (canal de datos de subida).

- **Arreglo:** `_snr()` en `collectors/real.py` usa primero el PUSCH y, si falta, el PUCCH. Cualquier valor ≤ −90 sigue siendo «sin medida».
- **Pruebas:** tres nuevas, 253 en total.
- **Verificado en vivo:** SNR 2,9–3,0 dB durante el ping.

**Consecuencia para los umbrales.** Con los límites del diseño (`ue.snr_db`: aviso por debajo de 15 dB, crítico por debajo de 8 dB), el UE sale **crítico, «SNR bajo»**, aunque el enlace funciona: BLER 0 % y MCS 27 de bajada (el MCS de subida es 6, coherente con un SNR de subida bajo). Esos límites están pensados para radio real; falta calibrarlos para ZeroMQ (sección 11).

### 4.31 Tráfico del UE en tiempo real: umbral del SNR, kb/s y caché del navegador (2026-12-03)

**Umbral del SNR calibrado para ZeroMQ.** Se midió el SNR de subida (PUSCH) durante 20 s de tráfico: 20 lecturas entre 2,9 y 3,4 dB (media 3,0, desviación 0,13), con BLER de subida 0 %. Sin canal real, el valor apenas varía, así que el umbral debe detectar una caída clara respecto a esa base.

- **Nuevo umbral en `umbrales.yaml`:** `ue.snr_db: {warn: 1, crit: -2, sentido: bajo}`, es decir, aviso unos 2 dB por debajo de la base y crítico unos 5 dB por debajo. El comentario del YAML guarda la medición y los valores del diseño para radio real (15 y 8).
- **Pruebas:** las de la lógica del SNR usan ahora los límites del diseño de forma explícita (`umbrales_diseno()`), para no depender de la calibración del laboratorio. Una prueba nueva fija que el SNR habitual (2,9–3,0 dB) sale «Correcto».

**Por qué «no se veía el tráfico».** Había tres causas superpuestas:

1. **El servidor del puerto 8000 tenía el código antiguo.** Arrancó a las 20:18, antes de los arreglos de las 20:24 y 20:31, y sin `--reload`. Hay que reiniciarlo para que cargue el código nuevo.
2. **El tráfico de un ping se redondeaba a cero.** El backend redondeaba a 2 decimales en Mb/s y el ping son unos pocos kb/s (2576 bit/s → 0,00 Mb/s); la tabla mostraba «0,0 Mb/s».
   - **Arreglo en el backend:** 4 decimales (resolución de 100 bit/s).
   - **Arreglo en el frontend:** `fmtRate()` en `core/format.js` muestra kb/s por debajo de 1 Mb/s («13 kb/s», «<1 kb/s»). Lo usan la tabla, las gráficas, el pie de UEs y la tarjeta.
3. **El navegador seguía usando el JavaScript antiguo.** Los ficheros de la interfaz se servían sin `Cache-Control`, así que el navegador decidía por su cuenta cuánto tiempo reutilizarlos; incluso tras reiniciar el servidor mostraba la versión vieja.
   - **Arreglo:** `main.py` sirve la interfaz con `Cache-Control: no-cache`, de modo que el navegador pregunta siempre y, si nada cambió, recibe un 304 sin contenido gracias al ETag.
   - **Ojo:** los navegadores que ya tenían la copia antigua necesitan **una** recarga completa (Ctrl+Shift+R); después no vuelve a pasar.

**Resultado en vivo** (ping al UE, servidor de prueba en el 8010): la tabla de UEs muestra 13–14 kb/s de bajada y 26 kb/s de subida, SNR 2,9–3,0 dB, BLER 0 %, MCS 27 y estado «Correcto», y se actualiza cada segundo. Pruebas: 261 pasan.

### 4.32 Gráfica «Bajada total» de la tarjeta UEs y chip «Datos de ejemplo» (2026-12-03)

**Síntoma.** La mini-gráfica de la tarjeta Dispositivos UE salía plana con el resumen «Con tráfico», mientras el bitrate actual marcaba «0 kb/s».

**Cuatro causas, todas corregidas:**

| Causa | Efecto | Arreglo |
|---|---|---|
| Los puntos se redondeaban a 2 decimales en Mb/s | El tráfico de un ping (kb/s) quedaba en 0 | Puntos con 4 decimales (resolución de 100 bit/s) |
| Para reducir ~900 muestras a 30 se tomaba una de cada N | Las ráfagas cortas desaparecían | Cada punto es el **máximo** de su intervalo de tiempo (`_serie_gnb` en `real.py`) |
| La escala mínima de la gráfica era de 1 unidad (pensada para %) | Todo lo inferior a 1 Mb/s se dibujaba plano | Para tráfico la escala va de 0 al pico (`zeroBased` en `sparkline.js`) |
| El resumen era «Con tráfico» si hubo algo en la ventana | Contradecía el «0 kb/s» actual | El resumen da el pico: «Pico 111 kb/s» o «Sin tráfico» |

**Contrato:** `Serie` tiene un campo nuevo opcional, `unit`. La tarjeta UEs envía `"Mb/s"`, y el frontend dibuja esa serie desde 0 y escribe sus valores en kb/s o Mb/s (también en la descripción para lectores de pantalla).

**Chip «Datos de ejemplo» siempre visible.** En la verificación apareció en la cabecera con la fuente real. La lógica era correcta (`hidden = true`), pero `.chip` usa `display: inline-flex`, que se impone al estilo del navegador para `[hidden]`; el chip llevaba visible desde el principio. Las comprobaciones anteriores (secciones 4.28 y 4.31) solo miraban el atributo, no si se veía, y por eso no lo detectaron. **Arreglo:** `[hidden] { display: none !important; }` en `base.css`, con su prueba.

**Verificado en vivo:**
- Dos ráfagas de ping: la gráfica mostró picos de unos 13 kb/s y unos 100 kb/s, con el resumen «Pico 111 kb/s».
- Con `iperf3` del usuario en marcha: 28,9 Mb/s de bajada, SNR 4,7 dB, resumen «Pico 28,9 Mb/s».
- El chip «Datos de ejemplo» ya no aparece con la fuente real.
- Pruebas: 270 pasan.

### 4.33 Revisión de la tarjeta gNB y de la inspección del proceso (2026-12-03)

Se contrastó cada cifra con el sistema operativo, con el gNB en marcha (PID 4686, 16 núcleos, 15 GB):

| Dato | NEMOTEL | Comprobación en el sistema | Resultado |
|---|---|---|---|
| RAM residente | 17,96 % (2,69 GB) | `VmRSS` 2 823 084 kB / `MemTotal` 15 708 444 kB = 17,97 % | Correcto |
| CPU carga | 10,74 % (≈1,7 núcleos) | `/proc/<pid>/stat` durante 10 s: 1,73 núcleos = 10,78 % de 16 | Correcto |
| Tendencia RAM (15 min) | 17,83 → 17,96 %, «+0,1 pp», línea casi plana | 31 puntos en 15 min; la RAM apenas varía | Correcto |
| Hilos y política | 13 hilos, `SCHED_OTHER` | `/proc/<pid>/status` y `ps -o cls` (TS, sin prioridad RT) | Correcto |
| Disco / | **51,04 %** | `df`: 48,39 % | **Corregido** |
| Uptime | 36 min 37 s | `ps -o etimes`: 2197 s | Correcto (pero fallaba con el gNB parado) |
| Reinicios en 24 h | **2** | Un solo arranque nuevo en la ventana | **Corregido** |

**Disco.** La consulta usaba `1 − disponible / tamaño`, que cuenta como «usado» el ~5 % que el sistema reserva para root. Ahora se calcula como `df`: usado / (usado + disponible), con usado = tamaño − libre.

**Reinicios y uptime.** Con el grupo sin procesos, `process-exporter` informa como hora de arranque el «tiempo cero» de Go (−62 135 596 800, el año 1). Prometheus guardaba la secuencia «arranque de las 10:15 → año 1 → arranque de las 20:17», y `changes()` la contaba como 2 reinicios. Además, con el gNB parado el uptime habría salido de miles de años.

- **Arreglo:** las consultas filtran con `> 0` (los reinicios, con una subconsulta `[24h:15s]`), y con el gNB parado el uptime queda «sin datos».
- **Comprobado contra el Prometheus real:** 1 reinicio, uptime igual a `ps` y disco igual a `df`.

**Textos.** «Reinicios fortuitos» pasa a «Reinicios (24 h)» con la nota «Incluye paradas manuales», porque no se puede distinguir una caída de una parada voluntaria. Además, «1 reinicio» va ahora en singular. Pruebas: 273 pasan.

### 4.34 Arquitectura del proyecto completo con Archify (2026-12-09)

**Qué hay en GitHub** (a 2026-12-09; el estado actual está en las secciones 4.41 y 6.1). El proyecto completo no está en una sola rama. Se comprobó con `git fetch`:

| Rama en GitHub | Contenido |
|---|---|
| `main` | Núcleo, plantillas y el módulo **Seguridad UE** (PR n.º 1 de un compañero, ya fusionado) |
| `salud` | Todo el trabajo de Salud de este informe (fases 3 a 6 y las correcciones posteriores) |
| `feat/asistente` | El módulo **Asistente** (agente LangGraph con un modelo local en Ollama) y `proteger()` movido al núcleo |

**Cómo se analizó.** Sin tocar ninguna rama, se clonó el repositorio en una carpeta temporal y se fusionaron allí las tres ramas. Solo chocó `informe.md`, que es documentación. El resultado, con 162 ficheros, fue el que se leyó y se analizó.

**Entregables en `architecture/`:**

| Fichero | Qué es |
|---|---|
| `nemotel-arquitectura.html` | **Vista general** (se abre con doble clic): 14 componentes, 19 relaciones y 3 tarjetas. Cada módulo enlaza con su detalle |
| `nemotel-salud.html` | **Detalle de Salud**: de la pestaña al router, la fuente real (o la de ejemplo) y cada origen de datos; evaluador y umbrales |
| `nemotel-seguridad-ue.html` | **Detalle de Seguridad UE**: fuentes de tráfico y registros, reglas de riesgo, modo, historial y control del laboratorio |
| `nemotel-asistente.html` | **Detalle del Asistente**: el grafo del agente (filtro, modelo, herramientas y aprobación), Ollama, la auditoría y la acción aprobada |
| `nemotel*.architecture.json` | Las cuatro fuentes (se pueden editar y regenerar) |
| `analizar.sh` | Abre la vista general con el botón **Code Analysis** (necesita un servidor local, por eso el script) |

Los cuatro diagramas suman **101 referencias a líneas de código** verificadas contra el commit analizado (34 + 23 + 24 + 20), citadas en el componente que origina cada relación. Se navega con los enlaces de los módulos y el botón «Volver al diagrama principal». Se quitó el pie promocional de Archify (`feedback_links: false`).

`.archify/`, la carpeta de trabajo de Archify, está en `.gitignore`. También lo está el informe estático de análisis (`nemotel-analisis-codigo.html`, 3 MB y con rutas locales): se regenera con el script.

**Cómo funciona el botón.** `analizar.sh` arranca `archify start` sobre la rama activa con el diagrama como mapa: cada componente apunta a ficheros, y el análisis relaciona el código con el diagrama. Al pulsar **Code Analysis** salen aros de hallazgos sobre cada módulo, un Atlas de ficheros y dependencias y un Atlas 3D. El script genera una copia temporal del JSON que apunta al commit actual y conserva solo las rutas de los ficheros, de modo que sigue funcionando aunque cambie el código; si faltan módulos en la rama, avisa en vez de fallar. La interfaz del análisis solo está en inglés o chino.

**Resultado del análisis** (adaptador Python: 45 ficheros, unas 5.900 líneas; los tests y el código generado quedan fuera):
- **12 hallazgos: 0 errores, 2 avisos y 10 informativos**, todos de complejidad de función, y ninguno fuera del diagrama. Los más altos: `observaciones` en `seguridad_ue/collectors/real.py` (31), `_correr` en `asistente/agente.py` (29), `accionar` en `seguridad_ue/router.py` (23), `compactar` en `asistente/herramientas.py` (18) y `_filas_ue` en `salud/collectors/real.py` (17).
- **No cubierto:** el frontend (41 ficheros de JavaScript, unas 3.900 líneas), porque cada análisis usa un solo lenguaje. Tampoco el YAML de Prometheus, que sale en gris («sin código asociado»).

**Hallazgos de estructura, leyendo el código:**
- `asistente/herramientas.py` importa de `seguridad_ue.schemas`, contra la regla de `docs/MODULOS.md` (no importar de otros módulos). Lo compartido debería ir en `core/`.
- Salud (`gnb_ws.py`) y Seguridad UE (`gnb_ues.py`) tienen cada uno su cliente del mismo WebSocket del gNB. El segundo lo reconoce en su documentación y propone moverlo a `core/`.
- El módulo de Seguridad UE es el único con efecto real sobre el laboratorio (`laboratorio.py`, con `sudo` y `NEMOTEL_SEGURIDAD_CONTROL=1`); el Asistente solo puede proponer y actúa llamando a las rutas de Seguridad UE al aprobar el operador.

**Navegación y análisis en vivo:** el servidor del análisis solo sirve su propia página, por lo que los enlaces a las vistas de detalle solo funcionan en las páginas guardadas; `analizar.sh` los quita de su copia temporal del JSON.

**Limitaciones:** los diagramas describen un estado fusionado que no existe como commit en GitHub (por eso las referencias van en modo `local-only`, sin enlaces web). Se revisaron a mano los cruces de líneas señalados por la comprobación automática (2 en la vista general y 1 en Seguridad UE) y no tapan ningún nodo; Seguridad UE es el diagrama más denso. Siguen sin dibujarse el frontend por dentro, los clientes de Salud y Seguridad UE del WebSocket por separado y el despliegue.

### 4.35 Refactor de las funciones más complejas (2026-12-09)

**Punto de partida.** El análisis de código (sección 4.34) marcó 12 hallazgos de complejidad de función (2 avisos y 10 informativos), repartidos en tres ramas. Cada arreglo se hizo **en la rama donde vive el código** y después se fusionó, sin ramas aparte:

| Rama | Qué se refactorizó | Commit |
|---|---|---|
| `salud` | `_filas_ue`, `_comprobaciones` y `_resumen_global` (Salud) | `7713b25` |
| `main` | `observaciones` y `accionar` (Seguridad UE) | `4ce1cb7` |
| `feat/asistente` | `_correr`, `_herramientas` y `compactar` (Asistente), y esas mismas funciones de Seguridad UE con `forzar` | `1abd852` |

Luego se fusionaron `main` y `feat/asistente` en `salud` (`75c405e` y `a8e9d5f`). Los únicos conflictos fueron `informe.md` (se conservaron las dos partes) y `accionar` en el router de Seguridad UE (se tomó la versión de la rama del Asistente, que es la completa, con `forzar`).

**Cómo se hizo.** Cada función se dividió en pasos con nombre, sin cambiar el comportamiento:
- `observaciones`: avisos, UE del laboratorio, UEs de la celda, laboratorio fuera de la celda y bloqueados ausentes.
- `accionar`: comprobación previa, evaluación del UE, admisión de la acción, motivo y aplicación.
- `_correr` (el agente): un traductor de eventos que guarda el texto retenido. Sus métodos son generadores para que cada evento salga en el mismo orden que antes.
- `_herramientas`: la revisión de la acción pedida y la ejecución de las lecturas, por separado.
- `compactar`: funciones para diccionarios, campos y listas.
- Salud: una función por UE, las filas del proceso y de las métricas del gNB, y el texto del umbral rebasado compartido entre filas y tarjetas.

**Resultado** (mismo análisis, 45 ficheros de Python):

| | Antes | Después |
|---|---|---|
| Hallazgos | 12 (2 avisos y 10 informativos) | **4 (0 avisos, 4 informativos)** |
| Complejidad máxima de una función | 31 (`observaciones`) | **16** |
| Pruebas | 429 correctas y 1 omitida | **462 correctas** |

**Un obstáculo que conviene recordar.** Las 33 pruebas del agente se omiten si no está instalado `langgraph`, así que en un entorno sin él no cubren `_correr` ni `_herramientas`. Para refactorizar con red de seguridad se instalaron en `backend/.venv` las tres dependencias que declara `requirements.txt` (`langgraph`, `langchain-core` y `langchain-ollama`), con permiso del usuario.

**Lo que queda** (4 hallazgos informativos, de complejidad 14 a 16): `_recomendacion` (Seguridad UE), `explicar_error` (agente), `revisar_accion_ue` (herramientas) e `intentos` (registros del UE).

**Estado de git tras el trabajo.** `main` local se alineó con `origin/main` (sus dos commits antiguos eran idénticos a los de `salud`, que conserva las versiones reescritas). Se creó la rama local `feat/asistente`, que sigue a la remota. Nada está subido: `main`, `feat/asistente` y `salud` llevan commits locales nuevos.

### 4.36 Verificación de Salud tras el refactor (2026-12-09)

**Alcance.** Comprobar que la pantalla de Salud funciona de punta a punta después de refactorizar (sección 4.35), con datos de ejemplo y con el laboratorio real. Ramas: `salud` con `main` y `feat/asistente` fusionadas.

| Prueba | Resultado |
|---|---|
| Pruebas automáticas (`pytest`) | **467 correctas** (las 33 del agente incluidas) |
| Rutas de Salud con datos de ejemplo: `health`, `meta`, `overview` (15 min y 24 h), `ues`, `comprobaciones`, `process/gnb`, `snapshot` (las cuatro ventanas), `sync` y una ventana inválida (422) | 15 de 15 correctas, sin errores en `errors` |
| Las mismas rutas con datos reales y el laboratorio completo en marcha | 15 de 15 correctas; estado global «Aviso» por la temperatura del SoC |
| Contraste con el sistema (laboratorio real) | RAM del gNB 17,6 % (coincide con `VmRSS`), disco 48,66 % (coincide con `df`), uptime del gNB 3 min 34 s (igual que `ps`) |
| Pantalla en el navegador (1440 px): cuatro tarjetas, cuatro gráficas, ventanas En vivo, 15 min, 1 h y 24 h, pausa con la barra espaciadora, «Sincronizar» (aviso «Sincronizado con las fuentes»), cambio de tema | Correcto, **sin errores de consola** y sin el chip «Datos de ejemplo» |

**Tres fallos encontrados y corregidos** (commit `765fc13`):

1. **Prometheus ciego otra vez tras arrancar el equipo.** El diario del sistema registró «Time jumped backwards» a las 13:04 y los contenedores habían arrancado a las 14:03: el reloj iba **una hora adelantado** al arrancar. La ventana de muestras fuera de orden de 30 minutos (sección 4.29) no bastaba y Prometheus descartaba todo («out of bounds»). **Arreglo:** ventana de **2 h** en `deploy/prometheus/prometheus.yml`; con ella volvió a ingerir datos al momento. **Causa probable de fondo:** el equipo tiene Windows y Linux (particiones NTFS) y Windows guarda el reloj de hardware en hora local; Linux lo lee como UTC y avanza una hora hasta que NTP lo corrige. Es una hipótesis, no está confirmada. Dos soluciones en el equipo (no se aplicó ninguna, requieren `sudo` o cambios en Windows): `sudo timedatectl set-local-rtc 1 --adjust-system-clock`, o poner en Windows `RealTimeIsUniversal=1` en el registro.
2. **Uptime del gNB negativo** («−1 h 2 m 27 s» en pantalla): la hora de arranque que guarda Prometheus también estaba adelantada. **Arreglo:** el uptime se calcula con `/proc` (uptime del equipo menos el arranque del proceso, en ticks), que no depende del reloj; si el gNB no fuera local, un valor negativo de Prometheus se descarta. Cuatro pruebas nuevas.
3. **El refactor no rompió nada**, y las pruebas del agente solo se ejecutan con `langgraph` instalado (sección 4.35).

**Observaciones que no son fallos de Salud:**
- **El UE no se registró** en esta prueba. Su registro muestra «Sending Registration Request» a las 12:53:50 y «Cell Selection - Completed with failure», y el gNB completó `NG Setup` a las 12:53:51: el UE arrancó **antes** de que el gNB estuviera listo. Causa: `arm-lab` espera tiempos fijos (12 s para el gNB y 20 s para el UE), y el gNB tarda unos 8 s. Con ZMQ el UE solo se engancha a un gNB recién arrancado y listo. Salud lo refleja bien («UEs en celda: 0»); habría que reiniciar el UE. Es el argumento principal de la sección 4.37.
- **Las gráficas de 1 h y 24 h** no aparecen en las tarjetas del gNB y del core si el proceso lleva menos que el paso de la consulta (2 y 48 min). Es lo esperado (no hay suficientes puntos).

**Sin verificar todavía:** la tabla de UEs y su tráfico con el UE registrado (hay que reiniciar el UE con `sudo`) y la retención de 24 h (solo hay datos desde el arranque).

**Informe propio de Salud.** Se pidió separar el informe de Salud si al subir había conflictos con el trabajo de los compañeros. Se simuló la fusión de `salud` con `origin/main` y con `origin/feat/asistente` (`git merge-tree`): **0 ficheros en conflicto**, así que se mantiene un único `informe.md`. El riesgo está en que varias ramas añadan entradas al final del registro de avance (ya chocó dos veces al fusionar). Si vuelve a ocurrir, se crearía `informe-salud.md` y cada compañero tendría el suyo.

### 4.37 Arrancar y parar el laboratorio desde la app (investigación, 2026-12-09)

**Petición.** Un botón dentro de la app para arrancar o parar el gNB o el core, accesible y seguro para el administrador de la red.

> [!info] Actualización
> Esta sección es la investigación. El administrador propuso una variante que no estaba entre las opciones (la **F**): que cada acción abra una terminal en el equipo y pida la contraseña de `sudo`. **Se implementó esa variante: ver la sección 4.38.**

#### Qué existe ya

El módulo Seguridad UE (de un compañero) ya trae un **panel «Control del laboratorio»** con iniciar, parar y reiniciar el core, el gNB y el UE, más «Preparar red» (`seguridad_ue/laboratorio.py` y `frontend/js/modules/seguridad-ue/laboratorio.js`). Lo que hace bien:

| Protección | Cómo |
|---|---|
| Secuencia correcta | Iniciar el UE reinicia el gNB si no es «nuevo» (con ZMQ el UE necesita un gNB recién arrancado); iniciar el gNB exige el core; parar el gNB para antes el UE |
| Espera a que esté listo | Espera «gNB started» y la asociación N2 con el AMF (`ss -Sn`, puerto 38412), hasta 90 s; después, la IP del UE |
| Parada ordenada | `SIGINT` (como Ctrl+C) y, si en 10 s no termina, `SIGKILL`; nunca Ctrl+Z |
| Una acción cada vez | Cerrojo: otra petición recibe 409 «hay otra acción en curso» |
| Lista cerrada de acciones | Un `Enum` (`AccionLab`); la API no acepta nada más |
| Triple puerta | Solo con datos reales, `NEMOTEL_SEGURIDAD_CONTROL=1` y el backend como root; si no, 403 con el motivo (hoy lo devuelve `GET /control`: «desactivado») |
| Origen y cabecera | `proteger()`: solo desde este equipo y con `X-Nemotel: 1` (frena el CSRF y el «DNS rebinding») |
| Auditoría | Cada acción queda en el historial SQLite, con su resultado |
| Interfaz | Botones con `aria-disabled` y su motivo; los que paran piden confirmar pulsando dos veces |

El panel muestra el estado (`core`, `gnb`, `n2`, `ue`, IP del UE) y el progreso (`mensaje`).

#### Qué falta o es arriesgado

1. **Está en otra pestaña.** El administrador ve «gNB detenido» en Salud y tiene que ir a Seguridad UE para arrancarlo.
2. **Exige ejecutar toda la API como root** (`sudo`). Cualquier fallo en cualquier módulo (la interfaz, el Asistente con su modelo, las dependencias) se ejecutaría con privilegios de root. Además los ficheros que crea root (bases de datos) dan problemas al volver a arrancar sin `sudo`.
3. **Sin autenticación ni roles.** `proteger()` solo comprueba el origen local y una cabecera: cualquier usuario o proceso local del equipo puede parar el gNB.
4. **Comandos con `shell=True` y cadenas con valores de configuración** (`f"cd {ruta} && docker compose up -d 5gc"`). Hoy esos valores vienen de variables de entorno de confianza, pero si algún día los pudiera tocar una pantalla de ajustes o el Asistente, sería una inyección de comandos.
5. **Parar no avisa de las consecuencias.** Parar el core desconecta el gNB y los UEs; la confirmación es solo «pulsa otra vez».
6. **Una parada voluntaria se ve como un fallo.** Salud pondría «Proceso gnb: Detenido» en crítico tras una parada del administrador (alerta falsa).
7. **El Asistente puede proponer estas acciones** (control del laboratorio). Siguen exigiendo la aprobación del operador y las mismas puertas, pero conviene que cualquier mejora de seguridad las cubra también.

#### Por qué hace falta root (hoy)

Los scripts `arm-*` usan `sudo` para `gnb`, `srsue`, `ip netns exec`, `tc` y `docker`. Qué se puede evitar:

- **Core (Docker):** el usuario ya está en el grupo `docker`, así que `docker compose` no necesita root (se comprobó el 2026-12-03 al reiniciar el core).
- **gNB:** no está claro qué exige root (¿prioridad de tiempo real, red, SCTP?). Habría que probar con capacidades (`setcap`) en lugar de root. Pendiente de investigar.
- **UE:** el espacio de red `ue1` (`ip netns exec`) y la interfaz `tun_srsue` sí necesitan privilegios de red.

#### Opciones para dar privilegios con seguridad

| Opción | Cómo | A favor | En contra | Esfuerzo |
|---|---|---|---|---|
| **A. Todo como root** (hoy) | `sudo uvicorn …` | Ya funciona | Máxima superficie de ataque; ficheros de root; solo para desarrollo | Ninguno |
| **B. `sudoers` con órdenes exactas** | `NOPASSWD` solo para scripts fijos (p. ej. `arm-gnb-start`) | Sencillo, sin demonio | Frágil con argumentos; difícil de mantener | Bajo |
| **C. Unidades de systemd + polkit** | `nemotel-core`, `nemotel-gnb` y `nemotel-ue` como servicios; una regla polkit permite al grupo `nemotel` arrancarlos y pararlos; el backend usa `systemctl start/stop` sin root | Mínimo privilegio; el orden y las dependencias los gestiona systemd (`Requires=`, `After=`); registros en `journalctl`; reinicio ordenado; estándar de Linux | Más piezas que instalar; requiere systemd (el equipo tiene la 255); la espera «gNB listo» va en `ExecStartPost` | Medio |
| **D. Ayudante privilegiado** | Un pequeño servicio de root escucha en un socket Unix (`0660 root:nemotel`) y solo acepta nombres de acción de una lista cerrada | Muy controlable; sirve sin systemd | Código nuevo que mantener y auditar | Medio-alto |
| **F. Terminal con contraseña de sudo** (elegida por el administrador) | La API no tiene privilegios; cada botón abre una terminal que ejecuta `scripts/lab.sh` y pide la contraseña de `sudo` siempre | Sin root en la API; la contraseña no pasa por la web; quien solo tiene la página no puede actuar; sin instalar nada en el sistema | Exige una sesión gráfica en el equipo del laboratorio; una persona debe estar delante para escribir la contraseña | Medio (hecho) |
| **E. gNB en un contenedor** | `docker` (grupo `docker`) con capacidades concretas | Aísla | El UE y `netns` siguen necesitando privilegios; mucha reconfiguración | Alto |

**Recomendación: C** (systemd + polkit) para el despliegue estable, y **mantener lo actual (A) solo en desarrollo**. Si no se quiere depender de systemd, **D** como alternativa.

#### Diseño propuesto

```mermaid
flowchart LR
    A[Administrador<br/>en el navegador] -- clic y confirmación --> B[Salud:<br/>tarjetas del gNB y del core]
    B -- POST /api/laboratorio/acciones<br/>X-Nemotel y credencial --> C[API FastAPI<br/>sin privilegios]
    C -- lista cerrada de acciones --> D[Servicio de control<br/>compartido en core/]
    D -- systemctl start / stop --> E[systemd + polkit]
    E --> F[nemotel-core]
    E --> G[nemotel-gnb]
    E --> H[nemotel-ue]
    D --> I[(Historial SQLite:<br/>quién, qué, cuándo, resultado)]
    C -- estado y progreso cada 1 s --> B
```

**Pasos, de menor a mayor esfuerzo:**

1. **Compartir el control (rápido).** Mover la lógica de `laboratorio.py` a un servicio común en `app/core/`, o a un módulo nuevo `/api/laboratorio` (la guía `docs/MODULOS.md`, sección 10, ya proponía un servicio de acciones compartido y prohíbe que un módulo importe de otro). Salud, Seguridad UE y el Asistente lo usarían. Sin cambiar permisos todavía.
2. **Botones en Salud.** En la tarjeta del gNB y del core: *Iniciar*, *Parar* y *Reiniciar*, más «Arrancar laboratorio» (core → gNB → UE) y «Parar todo» (UE → gNB → core). Habilitados según el estado (iniciar el gNB solo si el core está en marcha) y con el motivo cuando no se puedan usar.
3. **Mantenimiento.** Que el backend recuerde «parado por el operador» y Salud lo muestre como estado propio (no crítico) hasta que se vuelva a arrancar. Así se evita la alerta falsa y se resuelve el punto abierto de que «Reinicios» incluya paradas manuales.
4. **Quitar root de la API** (opción C o D) y sustituir `shell=True` por listas de argumentos.
5. **Autenticación.** Primero una credencial para operar (un token en el entorno o un PIN), después roles: *lectura* (ver), *operador* (arrancar y reiniciar) y *administrador* (parar el core).

**Criterios de seguridad que debe cumplir el botón:**

- Solo acciones de una lista cerrada, sin texto libre; nunca construir órdenes con cadenas.
- Solo desde este equipo, con `X-Nemotel` (ya existe) y, en el paso 5, con credencial y rol.
- Una acción cada vez, con tiempo máximo, y siempre reversible (parar ↔ iniciar).
- Confirmación con **consecuencias**: «se desconectarán N UEs» (Salud ya conoce el recuento) y, para el core, confirmación escrita o mantener pulsado.
- Toda acción auditada: acción, usuario, hora, resultado.
- Que el Asistente solo pueda proponerlas y las apruebe una persona (ya ocurre).

**Accesibilidad (para el administrador):** controles con etiqueta y motivo cuando estén deshabilitados (patrón `aria-disabled` que ya usa la app); el progreso de la secuencia en una región `aria-live`; confirmación con teclado y foco controlado; el estado nunca solo por color.

**Pruebas:** la lógica ya admite simular `sh` y `lanzar_proceso`, así que se puede probar sin laboratorio. Faltaría una prueba de extremo a extremo en el laboratorio (arrancar y parar de verdad) y probar el rechazo sin credencial.

#### Preguntas abiertas para el administrador

- ¿`gnb` necesita root de verdad? (probar con `setcap` o con una unidad de systemd)
- ¿Quién opera la red: una sola persona o varias? Decide si hacen falta roles ya.
- ¿El backend y el laboratorio estarán siempre en el mismo equipo? (todo lo anterior lo supone)
- ¿Se admite instalar unidades de systemd y una regla polkit en el equipo del laboratorio?

### 4.38 Arrancar, parar y reiniciar desde Salud con contraseña de sudo (implementado, 2026-12-09)

**Qué se pidió.** Que arrancar y parar el core, el gNB y el UE desde la app exija la contraseña de `sudo`, abriendo una terminal para que solo el administrador pueda hacerlo, y poder **reiniciar** una pieza o **toda la arquitectura** de forma rápida.

**Cómo funciona.**

```mermaid
sequenceDiagram
    actor A as Administrador
    participant W as Pantalla de Salud
    participant API as API (sin privilegios)
    participant T as Terminal del equipo
    participant S as scripts/lab.sh
    A->>W: pulsa «Reiniciar todo»
    W->>A: diálogo con las consecuencias
    A->>W: confirma
    W->>API: POST /api/laboratorio/acciones/reiniciar_todo
    API->>T: abre la terminal con lab.sh (lista de argumentos, sin shell)
    T->>S: ejecuta la acción
    S->>A: pide la contraseña de sudo (siempre)
    A->>S: la escribe (no pasa por la API)
    S->>S: core → gNB → UE con esperas reales
    S-->>API: estado.json: esperando_clave, en_curso, ok o error
    API-->>W: GET /estado cada 1 s mientras hay una acción
    W-->>A: progreso y resultado
```

**Las piezas:**

| Pieza | Qué hace |
|---|---|
| `scripts/lab.sh` | Ejecuta las acciones (12 al principio; 14 con varios UEs, sección 4.39). Pide la contraseña **siempre** (`sudo -k` antes y después, para que una contraseña recién usada no sirva para la siguiente acción). Escribe el progreso en `estado.json` y cada acción en `Logs/nemotel_control.log` con el usuario |
| `backend/app/modules/laboratorio/` | Módulo nuevo e independiente (no toca el de Seguridad UE). `lectura.py` lee el estado sin privilegios (`docker inspect`, `pgrep`, `ss`); `terminal.py` abre la terminal; `progreso.py` lee `estado.json`; `router.py` expone `GET /estado` y `POST /acciones/{accion}` |
| `frontend/js/modules/salud/control.js` | Panel «Control del laboratorio» en Salud, con diálogo de confirmación y seguimiento del progreso |
| `core/api.js` | `postAccion()` compartido: lleva la cabecera `X-Nemotel` y expone el motivo del error (`ApiError.detail`) |

**Las acciones** (lista cerrada): `iniciar`, `parar` y `reiniciar`, cada una para `core`, `gnb`, `ue` y `todo`, y `iniciar_ues` y `parar_ues` para todos los UEs (añadidas en la 4.39). La API, la interfaz y el script comparten esa lista, y hay pruebas que fallan si dejan de coincidir.

**Orden y reglas** (heredadas del control de Seguridad UE y de los scripts `arm-*`):
- **Iniciar todo:** core, gNB y UE. **Parar todo:** UE, gNB y core.
- El gNB espera «gNB started» y la asociación N2 con el AMF (hasta 90 s); el UE espera su dirección IP y crea su ruta.
- Con la radio ZeroMQ el UE solo se registra contra un gNB **recién arrancado**: iniciar el UE reinicia el gNB si ya había tenido un UE (o si no se sabe, p. ej. si lo lanzó `arm-lab`). Esto evita justo la carrera que se vio el 2026-12-09 (sección 4.36).
- **Reiniciar el core** para antes el UE y el gNB y vuelve a lanzar los que estaban en marcha; **reiniciar el gNB** vuelve a lanzar el UE si estaba en marcha.
- Parar es como Ctrl+C (`SIGINT`) y, si en 10 s no termina, `SIGKILL`; nunca Ctrl+Z.
- `gnb` y `srsue` corren en sesiones de `tmux` de root (`nemotel-gnb` y `nemotel-ue`): tienen su terminal y siguen vivos al cerrar la ventana. Para verlos: `sudo tmux attach -t nemotel-gnb`.

**Seguridad:**

| Medida | Cómo |
|---|---|
| Sin root en la API | Solo lee el estado y abre la terminal; no ejecuta nada con privilegios |
| Contraseña siempre | `sudo -k` y `sudo -v` al empezar; `sudo -k` al terminar. La contraseña la escribe una persona en la terminal y no pasa por la web ni la API |
| Sin la contraseña no pasa nada | Si se cierra la terminal o falla, el script sale sin hacer nada y la pantalla lo dice |
| Origen y cabecera | `proteger()`: solo desde este equipo, con `X-Nemotel: 1` y comprobando la cabecera `Host` (frena CSRF y «DNS rebinding») |
| Lista cerrada | La API acepta solo valores de `Accion`; el script vuelve a comprobarlos |
| Sin inyección de comandos | La terminal se lanza con una **lista de argumentos** (sin shell) y el script es el del repositorio, no viene de la petición |
| Una acción cada vez | `flock` en el script y comprobación en la API (409) |
| Solo con datos reales | Con datos de ejemplo responde 403 con el motivo |
| Estado privado | Carpeta `…/nemotel-control-<uid>` con permisos 0700 |
| Auditoría | Fecha, usuario, acción y resultado en `Logs/nemotel_control.log` |
| Terminal cerrada a medias | La API lo detecta (el proceso del script ya no existe) y lo marca como error |

**Interfaz** (pantalla de Salud, entre las tarjetas y la inspección del proceso):
- Una fila **«Toda la arquitectura»** (Iniciar todo, Parar todo, Reiniciar todo) y una por pieza: **Core**, **gNB** y **UE** (Iniciar, Parar, Reiniciar).
- Cada fila muestra el estado (siempre con texto, no solo color), «AMF: Conectado» en el gNB y «Parado desde la app» si la última acción lo paró (distingue una parada voluntaria de una caída).
- Los botones que no proceden quedan deshabilitados y **dicen por qué** («Necesita el core en marcha», «Ya está parado»).
- Las acciones que paran algo piden confirmación en un diálogo que **explica las consecuencias**, incluidos cuántos UEs se desconectarán, y avisa de que se abrirá una terminal con contraseña. El foco empieza en «Cancelar» y Esc cancela.
- Mientras se espera la contraseña o se ejecuta, todos los botones quedan bloqueados y una región `aria-live` anuncia el progreso («Esperando la contraseña de sudo…», cada paso y el resultado, con el usuario). Al terminar sale un aviso.
- El panel lee el estado cada 5 s en reposo y cada 1 s mientras hay una acción.

**Cómo se probó:**

| Prueba | Resultado |
|---|---|
| `scripts/lab.sh` con ejecutables falsos (`sudo`, `docker`, `tmux`, `pgrep`, `ip`…): orden de las operaciones, contraseña, cerrojo, estado | **25 pruebas** correctas |
| API: estado, apertura de la terminal, progreso, 403 (origen remoto, sin cabecera, «DNS rebinding», datos de ejemplo), 409, 422 | **32 pruebas** correctas |
| Interfaz (estáticas): API y cabecera, acciones idénticas a las de la API, diálogo accesible, motivos | 4 pruebas correctas |
| Suite completa | **528 pruebas** correctas |
| Pantalla en el navegador con un laboratorio **simulado** que ejecuta el `lab.sh` real con ejecutables falsos: «Reiniciar todo», «Parar UE» con la terminal cerrada a los 2 s | Correcto: espera de la contraseña, pasos, resultado, botones bloqueados, y «Se cerró la terminal sin introducir la contraseña: no se ha hecho nada» con el UE intacto |
| Laboratorio **real**, solo lectura: la API (sin privilegios) frente a `docker`, `pgrep` y `ss` | Coincide: core, gNB, UE y N2 en marcha. Una acción inválida en el script real sale con error sin tocar nada |

**Lo que NO se ha probado** (hay que hacerlo en el laboratorio, con tu contraseña):
- Arrancar, parar y reiniciar de verdad: no se ejecutó ninguna acción real, porque exige `sudo` y no se debe parar el laboratorio en marcha para una prueba.
- Que `gnome-terminal` se abra y acepte la contraseña desde el navegador (la apertura se probó con simulaciones del lanzador).
- Que `gnb` y `srsue` funcionen dentro de una sesión de `tmux` de root igual que bajo `arm-lab`.

**Limitaciones:**
- Hace falta una **sesión gráfica** en el equipo donde corre el backend y una terminal (`gnome-terminal`, `konsole`, `xfce4-terminal` o `xterm`). Si no hay, la API responde 503 con el comando para ejecutar a mano.
- Alguien debe estar delante del equipo para escribir la contraseña: es lo que se buscaba.
- ~~El panel de control de Seguridad UE sigue existiendo, aparte y ejecutando la API como root (`NEMOTEL_SEGURIDAD_CONTROL=1`). Hay dos paneles con lógica parecida; convendría unificarlos.~~ **Resuelto en `feat/resumen` (sección 4.45):** el control queda solo en el módulo Laboratorio.
- ~~El Asistente propone acciones sobre el control de Seguridad UE, no sobre este módulo.~~ **Resuelto en `feat/resumen` (sección 4.45):** propone con `/api/laboratorio/acciones`.
- La evaluación global de Salud sigue marcando «Proceso gnb: Detenido» como crítico tras una parada voluntaria (la pantalla de control sí dice «Parado desde la app»).

**Cómo se usa:** abrir Salud, bajar al panel «Control del laboratorio», pulsar la acción, confirmar en el diálogo y escribir la contraseña de `sudo` en la terminal que se abre. Con datos de ejemplo (`scripts/arrancar.sh --mock`) el panel sale deshabilitado con su motivo; con datos reales (`scripts/arrancar.sh`) funciona sin ejecutar la API como root.

### 4.39 Varios UEs (varios srsUE) en el control (2026-12-09)

**Petición.** El administrador creará **varios srsUE**. Hasta ahora el control asumía un solo UE: buscaba el proceso por el nombre `srsue` (así, «Parar UE» habría parado **todos**), tenía una sola configuración, un solo espacio de red (`ue1`) y una sola sesión de `tmux`.

**Cómo se modela un UE.** Cada configuración de srsue es un UE:

| Qué | Cómo |
|---|---|
| Descubrimiento | Las configuraciones que cuadran con `NEMOTEL_UE_CONFIGS` (un patrón) o, por defecto, `<laboratorio>/Config/ue_zmq*.conf` (hoy `~/arm/Config/ue_zmq*.conf`). El script y la API usan el mismo criterio |
| Identificador | El `netns` de la sección `[gw]` (`ue1`, `ue2`…): cada UE necesita el suyo. Se ignora una configuración sin `netns`, con uno repetido o con caracteres que no sean letras, números, `_` y `-` (se avisa; el valor raro se descarta entero, no recortado) |
| Cómo se reconoce el proceso | Por su **línea de órdenes completa** (`pgrep -f -x "srsue /ruta/ue_zmq_2.conf"`), no por el nombre. Parar un UE solo señala a ese proceso. Se comprobó en el laboratorio real que el `srsue` lanzado por `arm-lab` coincide con ese patrón, así que también se reconoce y se puede parar |
| Sesión de `tmux` y registro | `nemotel-ue-<id>` y `Logs/ue_<id>_consola.log` |
| Red | El `netns` de cada UE, la ruta a la subred de UEs (compartida) y, dentro del `netns`, una ruta por defecto cuya puerta de enlace se deduce de la IP del UE (`10.45.1.x` → `10.45.1.1`; el UPF tiene la `.1` de cada subred) |

**Las acciones.** `iniciar_ue`, `parar_ue` y `reiniciar_ue` llevan el UE (`lab.sh iniciar_ue ue2`, y en la API `POST /api/laboratorio/acciones/iniciar_ue?ue=ue2`); si solo hay un UE no hace falta, y con varios es obligatorio. Nuevas: `iniciar_ues` y `parar_ues` (todos). `iniciar_todo`, `parar_todo` y los reinicios del core y del gNB ya tratan todos los UEs: parar el gNB o el core para antes todos los UEs, y reiniciarlos vuelve a lanzar los que estaban en marcha.

**La regla del «gNB recién arrancado», con varios UEs.** Con ZMQ el UE solo se registra contra un gNB recién arrancado, pero reiniciar el gNB desconecta a los demás. Por eso:
- Con **ningún** otro UE en marcha se mantiene la regla de siempre (si el gNB ya tuvo un UE, se reinicia antes).
- Con **otros UEs en marcha NO se reinicia el gNB**: el UE entra en el gNB que hay, el mensaje lo dice («el gNB no se reinició para no desconectar a: ue1») y si no llega a registrarse el error lo recuerda. «Iniciar todos» arranca un gNB nuevo una vez y lanza los UEs uno detrás de otro.

**API.** `GET /estado` añade `ues` (cada UE con su `id`, su IMSI y si está en marcha; el campo `ue` pasa a significar «alguno en marcha») y `accion_ue`. Rechaza con 422: un UE que no existe, un identificador con caracteres raros, falta de `ue` cuando hay varios, y el parámetro `ue` en acciones que no son de un UE.

**Interfaz.** Con un solo UE, la fila «UE» de siempre. Con varios, un grupo **«Todos los UEs»** (Iniciar todos, Parar todos) y debajo una fila por UE con su IMSI («UE ue1», «UE ue2»…), cada una con Iniciar, Parar y Reiniciar. «Parado desde la app» solo sale en el UE parado. El diálogo explica la consecuencia propia de cada caso («Se parará solo el UE ue1… Los demás UEs no se tocan»; «Hay otros UEs en marcha: el gNB NO se reiniciará»). Las filas de los UEs se rehacen solo cuando cambia la lista, para no perder el foco.

**Cómo añadir un UE** (hay que hacerlo en el laboratorio; NEMOTEL lo detecta solo):
1. Copiar `~/arm/Config/ue_zmq.conf` a, por ejemplo, `ue_zmq_2.conf`.
2. Cambiar en ella el `imsi` y sus claves, y darlo de alta en la base de suscriptores del core (como en la guía del laboratorio).
3. Poner un `netns` propio (`netns = ue2`) en `[gw]`. `ip_devname` puede repetirse porque cada UE vive en su `netns`.
4. Darle sus propios puertos ZMQ en `device_args` (ver la limitación siguiente).
5. Recargar el panel: aparece una fila nueva.

**Limitación importante de la radio ZMQ (sin confirmar en la guía del laboratorio).** El gNB usa un único par de puertos (`tx 2000` y `rx 2001`) y cada UE refleja ese par: ZMQ es **punto a punto**. Para varios UEs contra un mismo gNB, lo que recuerdo de la documentación de srsRAN es que hace falta un *broker* (un intermediario de GNU Radio) que reparta las señales, con puertos distintos por UE. **GNU Radio no está instalado en este equipo y NEMOTEL no monta el broker**: solo arranca y para los procesos. Alternativas si no se quiere el broker: otro emulador de UEs o UEs reales con SDR. Es lo primero que habría que comprobar antes de contar con varios UEs registrados a la vez.

**Pruebas:**

| Prueba | Resultado |
|---|---|
| `scripts/lab.sh` con ejecutables falsos, ahora con tres UEs: descubrimiento, UE obligatorio, parar uno sin tocar a los demás, no reiniciar el gNB con otros UEs en marcha, iniciar y parar todos, orden de `iniciar_todo` y `parar_todo`, reinicio del gNB que relanza los UEs, valores raros | **46 pruebas** (antes 25) |
| API: descubrimiento, estado por UE, `?ue=`, rechazos (422), un solo UE, la terminal recibe el UE | **45 pruebas** (antes 32); se hicieron herméticas (no leen `~/arm`) |
| Interfaz: acciones idénticas a las de la API y las del script, `?ue=`, claves únicas por pieza y acción | 6 pruebas de control |
| Suite completa | **564 pruebas** correctas |
| Pantalla con un laboratorio simulado de 3 UEs (`lab.sh` real con ejecutables falsos): «Iniciar» `ue2` con `ue1` en marcha | Una sola orden con efecto (la sesión de `tmux` de `ue2`), **ninguna señal** al gNB ni a `ue1`; `ue2` con IP `10.45.1.3` |
| «Parar» `ue1` | Una sola señal, dirigida a su configuración; `ue2` y el gNB siguen en marcha; «Parado desde la app» solo en `ue1` |

Las pruebas encontraron un fallo real: con `netns = ue;3` el script y la API se quedaban con la parte válida («ue») en vez de rechazar el valor entero. Corregido.

**Lo que NO se ha probado:** arrancar dos `srsue` de verdad contra el gNB (falta el broker y no se ejecutó ninguna acción real); que un segundo UE llegue a registrarse.

**Limitaciones y pendiente:**
- Las acciones de **Seguridad UE** (limitar y bloquear) siguen aplicándose solo al UE del laboratorio; habría que asociar cada UE a su `netns` por IMSI.
- La evaluación global de Salud sigue sin distinguir una parada voluntaria de una caída.
- Los registros pasan a llamarse `ue_<id>_consola.log` (el panel de Seguridad UE usa el suyo).
- La línea de órdenes se compara como patrón de `pgrep -f -x`: los puntos de una ruta valen como comodines (inofensivo, pero no es una comparación literal).
- Añadir un UE más tarde no reinicia el gNB; si el broker lo exige, habrá que reiniciarlo a mano.

### 4.40 Módulo Logs: registros y capturas del laboratorio con filtros rápidos (2026-12-09)

**Petición.** Ver en NEMOTEL los registros de los bloques del laboratorio (sobre todo el gNB y el core) y decidir cómo revisar los UEs. Además, **filtros preparados de un solo clic**, basados en los filtros de Wireshark que se configuraron al instalar el laboratorio y en la información de los paquetes. El frontend se hizo con las skills de UI y UX, y el funcionamiento se verificó con las herramientas de ECC.

**Resumen.** Hay un módulo nuevo, `logs`, en solo lectura, con dos vistas que comparten los filtros rápidos:
- **Registros:** eventos del gNB, del core, de cada UE y de las acciones del operador. Se interpretan, se filtran por nivel, capa, fuente y texto, y los repetidos se agrupan.
- **Capturas · Wireshark:** los PCAP del gNB y de cada UE, decodificados con `tshark` con los mismos ajustes que Wireshark en la instalación. Muestra la tabla de paquetes y el árbol de protocolos (`tshark -V`).

Un clic en un filtro rápido («Registro del UE», «Sesión PDU»…) filtra a la vez las líneas de los registros y, en la captura, aplica el filtro de Wireshark del mismo procedimiento.

#### 4.40.1 De dónde salen los datos

`fuentes.py` lo descubre todo a partir de la configuración del laboratorio. Las rutas no están fijadas en el código:

| Fuente (id) | Bloque | Origen | Cómo se encuentra |
|---|---|---|---|
| `gnb` | gNB | `Logs/gnb.log` (srsRAN/OCUDU) | `log.filename` de `Config/gnb_zmq.yaml` |
| `gnb.consola` | gNB | `Logs/gnb_consola.log` | Registro de la sesión `tmux` del control (sección 4.38) |
| `core` | Core | `docker logs --tail` del contenedor de Open5GS | `NEMOTEL_CORE_CONTAINER` (por defecto `open5gs_5gc`) |
| `ue.<id>` | UE | El `[log] filename` de cada `ue_zmq*.conf` | Un UE por configuración, identificado por su `netns` (como en la sección 4.39) |
| `ue.<id>.consola` | UE | `Logs/ue_<id>_consola.log` | Registro de la consola de srsue |
| `control` | Control | `Logs/nemotel_control.log` | Las acciones de arranque y parada del operador |

| Captura (id) | Contenido | Cómo se encuentra |
|---|---|---|
| `gnb.mac` | MAC-NR del gNB (DLT 157) | `pcap.mac_enable` / `mac_filename` |
| `gnb.ngap` | NGAP entre el gNB y el AMF (DLT 152) | `pcap.ngap_enable` / `ngap_filename` |
| `ue.<id>.mac` | MAC-NR del UE | `[pcap] mac_nr_filename` |
| `ue.<id>.nas` | NAS 5GS del UE (DLT 148) | `[pcap] nas_filename` |

Variables para cambiar las rutas: `NEMOTEL_LAB_DIR`, `NEMOTEL_LAB_CONFIG`, `NEMOTEL_LAB_LOGS`, `NEMOTEL_GNB_CONFIG`, `NEMOTEL_UE_CONFIGS` y `NEMOTEL_CORE_CONTAINER`.

Una captura desactivada aparece como «desactivada» y una que aún no existe como «no existe», cada una con un mensaje que explica qué hacer. Si la configuración de un UE no da rutas, se buscan en la carpeta `Logs` del laboratorio y no en `/tmp`, para no leer un fichero que cualquier usuario del equipo podría haber creado.

#### 4.40.2 Formatos e intérpretes (`parsers.py`)

| Formato | Ejemplo | Qué se saca |
|---|---|---|
| srsRAN/OCUDU (gNB y UE) | `2026-12-09T17:06:15.300000 [RLC     ] [E] ue=0 DRB1 UL: Max number…` | Fecha UTC, capa, nivel (`D/I/W/E`) y el slot entre corchetes, que se separa del mensaje. Las líneas sin cabecera (el volcado de configuración) continúan el evento anterior |
| Open5GS (core) | `12/09 17:06:15.123: [amf] WARNING: … (../src/amf/x.c:12)` | Quita los colores ANSI y la referencia al código fuente. La fecha no trae año: se deduce, y si quedara en el futuro se toma el año anterior. `FATAL` es crítico |
| Consola de srsue y del gNB | `Attaching UE…`, `PDU Session Establishment successful. IP: 10.45.1.2` | Nivel deducido del texto. Las tablas de métricas pasan a `debug` |
| Control | `… usuario=lab accion=parar_ue resultado=ok …` | `resultado` distinto de `ok` es grave |

Niveles comunes, de `app.core.estado`: crítico, grave, aviso, info y depuración.

**Agrupar repetidos.** Dos líneas son la misma si coinciden en fuente, nivel, capa y mensaje una vez cambiados por `#` los números, los valores hexadecimales y los UUID. Así, «Retry registration with NRF» del core, que lleva el UUID de cada función, se agrupa en una sola fila con `×N`, la primera fecha y la última.

#### 4.40.3 Leer un registro que crece 15-20 MB por minuto (`incremental.py`)

El `gnb.log` real tiene **41,9 MB**, y casi todo son líneas de PHY, SCHED y MAC (una por slot). Leerlo entero en cada petición no es viable, así que se hace así:

1. **Lectura incremental:** la primera consulta lee la ventana final del fichero (48 MB si el ruido de radio está oculto, 8 MB si no). Las siguientes solo leen los bytes añadidos desde entonces. El id de cada evento es su posición en bytes (`gnb:1234567`), estable entre lecturas.
2. **El ruido se descarta al leer:** cuando «Ocultar ruido de radio» está activo, las cabeceras de PHY, SCHED, MAC, FAPI y OFH se apartan sin interpretarlas, con una comparación rápida de la capa, antes de la expresión regular.
3. **Detecta un fichero nuevo** si cambia el inodo, si el fichero encoge o si se reescribe en el mismo sitio (srsRAN lo hace al arrancar). Para el último caso guarda una huella de los primeros 64 bytes leídos.
4. **Límites de memoria:** 60.000 eventos por fichero y 200.000 en todo el módulo. Los estados menos usados se olvidan.
5. **Cerrojo:** FastAPI atiende las rutas síncronas en varios hilos. Dos pestañas que consultan a la vez no duplican líneas (hay una prueba con 8 hilos).

| Medida (laboratorio real) | Antes | Ahora |
|---|---|---|
| `GET /eventos` (todas las fuentes) | 1,8 s, y no llegaba al arranque del gNB | **0,16 s**, y la siguiente 0,14 s |
| Cuánto del gNB se lee | 8 MB | **41,9 MB** (el fichero entero) |
| Eventos tras filtrar (por defecto) | — | 455 grupos de 4 fuentes |

El core no tiene fichero: se piden las últimas `min(20000, max_bytes/150)` líneas a Docker, y la respuesta se guarda 2 s para que dos peticiones seguidas no lancen dos `docker logs`. Como `--tail` no da posiciones estables, el id de cada evento del core es un hash de la línea completa (fecha incluida) más un contador si hay líneas idénticas.

#### 4.40.4 Los ajustes de Wireshark de la instalación (`capturas.py`)

Al instalar el laboratorio se creó en Wireshark el perfil «5G». NEMOTEL pasa sus ajustes a `tshark` como opciones (`-o uat:user_dlts:…`, `--enable-heuristic`), así que no dependen del perfil del usuario que ejecuta la API:

| Ajuste | Valor | Para qué |
|---|---|---|
| DLT de usuario 148 | `nas-5gs` | Capturas NAS del UE |
| DLT de usuario 149 | `udp` | MAC-NR encapsulado en UDP |
| DLT de usuario 152 | `ngap` | Captura NGAP del gNB |
| DLT de usuario 157 | `mac-nr-framed` | Captura MAC del gNB y del UE |
| Heurísticos | `mac_nr_udp`, `rlc_nr_udp`, `pdcp_nr_udp` | Bajar de MAC a RLC, PDCP y RRC |
| `nas-5gs.null_decipher` | `TRUE` | El laboratorio usa cifrado nulo: el NAS se lee |
| Filtro reciente | `nr-rrc` | El que se usó en la instalación: es el filtro rápido «Señalización RRC» |

Detalles de `tshark` 4.6.9 que se tuvieron en cuenta:
- Los conjuntos llevan comas (`in {0x41, 0x42}`); sin comas el filtro se rechaza. Hay una prueba que lo comprueba en cada filtro.
- El código de salida 14 significa que el fichero se está escribiendo y acaba a medio paquete. La lista es válida y se avisa.
- El código 4 significa que el filtro no es válido; el mensaje de `tshark` llega a la pantalla.

El botón **«Copiar orden de Wireshark»** da la orden `wireshark … -r <captura> -Y <filtro>`, entrecomillada con `shlex.join`, para abrir la misma vista en Wireshark.

**Seguridad de `tshark`.** Se ejecuta sin shell, con una lista de argumentos, y el filtro es un solo argumento: un filtro malicioso solo puede ser un filtro mal escrito.
- Tiene un tiempo máximo de 20 s, y como mucho hay dos `tshark` a la vez.
- La salida se lee línea a línea y el proceso se para al pasar del límite de paquetes, así que una captura enorme no se guarda entera en memoria.
- No se admiten saltos de línea ni filtros de más de 400 caracteres.

#### 4.40.5 Los filtros rápidos (`filtros.py`)

Cada filtro tiene dos caras: la de los **registros** (niveles, capas y una expresión regular) y la de **Wireshark**. Si una de las dos no tiene sentido, se omite, y la interfaz solo enseña en cada vista los filtros que se aplican a ella. Resultados sobre el laboratorio real (`gnb_mac.pcap` con 37 paquetes; registros sin agrupar):

| Grupo | Filtro | Filtro de Wireshark | En los registros | Eventos | Paquetes |
|---|---|---|---|---|---|
| Diagnóstico | Errores y avisos | `_ws.malformed \|\| _ws.expert.severity >= warning` | Nivel aviso o más grave | 188 | 3 |
| Diagnóstico | Solo señalización | `nr-rrc \|\| nas-5gs \|\| ngap` | Quita el ruido de radio y deja RRC, NGAP, NAS y el core | 3.532 | 19 |
| Diagnóstico | Acciones del operador | — | Bloque control | 8 | — |
| Procedimientos | Registro del UE | `nas-5gs.mm.message_type in {0x41, 0x42, 0x43, 0x44}` | Registration request/accept/complete/reject, IMSI attach, InitialUEMessage, RRC Connected, GUTI | 29 | 4 |
| Procedimientos | Autenticación y seguridad | Mensajes NAS 0x56-0x5f y Security Mode de RRC | Authentication, Security Mode, AKA, integridad y cifrado (sin el ruido de radio) | 47 | 7 |
| Procedimientos | Sesión PDU | `nas-5gs.sm.message_type \|\| ngap.procedureCode == 29 \|\| ngap.procedureCode == 28` | PDU Session, sesiones del UPF, F-SEID, DNN e IP asignada | 48 | 2 |
| Procedimientos | Señalización RRC | `nr-rrc` | Capas RRC y RRC-NR | 71 | 19 |
| Procedimientos | NGAP · interfaz N2 | `ngap` | Capas NGAP, CU-CP y AMF, o texto de NGAP, N2, NG Setup o SCTP | 264 | 0 (la captura NGAP está vacía, ver limitaciones) |
| Radio | Acceso aleatorio | `mac-nr.rar \|\| nr-rrc.rrcSetupRequest_element` | PRACH, Random Access, RAR, RA-RNTI, Msg3 y RRC Setup Request | 5 | 2 |
| Radio | Capacidades y reconfiguración | UE capability, RRC Reconfiguration, medidas | Capabilities, Reconfiguration y Measurement Report | 18 | 4 |
| Radio | Solo subida (UL) | `mac-nr.direction == 0` | — | — | 17 |
| Radio | Solo bajada (DL) | `mac-nr.direction == 1` | — | — | 20 |

Al validar los resultados se encontró un fallo: «Registro del UE» aceptaba «Retry registration with NRF» (el registro de las funciones del core, no del UE) y «Attaching dl_teid» (un túnel). Se ajustó la expresión y hay una prueba para cada uno de esos casos.

Además de los filtros rápidos, en la vista de capturas se puede escribir cualquier filtro de Wireshark (la misma sintaxis que su barra). Si `tshark` lo rechaza, su error aparece bajo el campo, que queda marcado con `aria-invalid`.

#### 4.40.6 Cómo se revisan los UEs

Para los UEs no hay una sola fuente que lo cuente todo, así que se combinan tres:

1. **El panel «UEs según su consola»:** lee la consola de cada srsue y saca los **hitos** de conexión: `Attaching UE`, `Random Access Complete`, `RRC Connected`, `PDU Session Establishment successful` (con la IP), `RRC NR reconfiguration successful`, y los fallos (grave) y las liberaciones o desconexiones (aviso). Cada UE tiene un estado (Conectado, con aviso, sin datos), su IMSI, su IP y los pasos. Cada paso lleva un icono según su estado y el estado en texto para el lector de pantalla, no solo un color. Ahora dice: «ue1 · Conectado con IP 10.45.1.2».
2. **«Ver su registro»:** filtra la lista por el registro y la consola de ese UE.
3. **«Ver su captura»:** abre la captura MAC (o NAS) de ese UE en la vista de capturas.

Desde un evento, **«Seguir el rastro»** busca todo lo del mismo IMSI o RNTI en todas las fuentes, y **«Ver … en la captura»** salta a la captura con el mismo filtro rápido.

#### 4.40.7 Interfaz y redacción (UI y UX)

Se usaron las skills de UI y UX (`make-interfaces-feel-better`, `frontend-a11y` y `design:ux-copy`) con los tokens de `DESIGN.md`.

- **Cabecera:** título, pestañas «Registros» y «Capturas · Wireshark» (pestañas de WAI-ARIA con ←/→, Inicio y Fin), y chips «Datos de ejemplo» y «En pausa · Espacio para seguir». La pausa es la de la cabecera global; no se duplicó el botón. Al lado, el atajo `/ buscar`.
- **Filtros rápidos** en tres grupos (Diagnóstico, Procedimientos, Radio). El filtro activo muestra su descripción, su filtro de Wireshark en código y un botón «Quitar filtro».
- **Registros:**
  - Chips de nivel con recuento: el recuento no depende del nivel elegido, para ver cuántos graves hay aunque se miren solo los críticos.
  - Fuente y capa, «Agrupar repetidos», «Ocultar ruido de radio» y un buscador con espera de 300 ms.
  - Lista del más reciente al más antiguo, con hora (y fecha si no es de hoy), nivel, fuente, capa, mensaje y `×N`.
  - Panel de detalle con la línea original, «Copiar» y «Seguir el rastro».
  - Pie con lo leído de cada fuente («gNB: 41,9 MB desde 17:06»).
- **Capturas:** selector con el tamaño de cada captura, «Actualizar», «Copiar orden de Wireshark», campo de filtro con «Aplicar» y «Limpiar», tabla (Nº, Hora, Dir., RNTI, Protocolo, Información) con marca de los paquetes malformados o con aviso experto, y árbol de protocolos.
- **Refresco:** los registros cada 3 s (6 s con el ruido visible), las capturas cada 15 s solo si se ven, y las fuentes cada 10 s. Todo se para en pausa.
- **Responsive:** dos columnas por encima de 1.100 px y una por debajo. La fila de evento se reorganiza a 720 px. No hay desbordamiento horizontal ni a 375 px.

**Redacción.** Los mensajes de error siguen «qué ha pasado + por qué + qué hacer». Ejemplos:
- «La captura está vacía. … Los paquetes aparecen al parar el programa (desde Salud o con Ctrl+C en su terminal).»
- «Ningún evento cumple estos filtros. Los registros se han leído, pero ninguna línea coincide. Quita el filtro rápido, baja el nivel o cambia la búsqueda.» Lleva el botón «Quitar filtros».
- «tshark no está instalado (sudo apt install tshark)».
- «Filtro de Wireshark no válido: … Corrige el filtro: es la misma sintaxis que la barra de Wireshark.»

#### 4.40.8 API

Todas las rutas son `GET`, están en solo lectura y se sirven solo con una cabecera `Host` local (127.0.0.1, localhost o ::1), porque los registros contienen IMSI, IPs y configuración. Esto frena el «DNS rebinding» y reutiliza `HOSTS_LOCALES` de `core/seguridad.py`.

| Ruta | Parámetros | Devuelve |
|---|---|---|
| `/api/logs/fuentes` | — | Registros y capturas con su estado, tamaño y fecha, el resumen de cada UE y la versión de `tshark` |
| `/api/logs/filtros` | — | Los filtros rápidos con sus dos caras |
| `/api/logs/eventos` | `fuentes`, `filtro`, `nivel`, `capas`, `q` (≤ 200), `ocultar_ruido`, `agrupar`, `desde` (ISO 8601; solo lo escrito desde ese instante, sección 4.55), `limite` (1-2000), `profundidad_mb` (8, 16, 32, 48 o 64) | Eventos, recuento por nivel, capas presentes, coincidencias, si se truncó y qué se leyó de cada fuente |
| `/api/logs/paquetes` | `captura`, `filtro` o `wireshark` (≤ 400), `limite` (1-5000) | Paquetes, el filtro aplicado, aviso y la orden de Wireshark |
| `/api/logs/paquetes/{captura}/{numero}` | `numero` ≥ 1 | Árbol de protocolos (`tshark -V`) |

Errores: fuente, captura o paquete desconocido → 404 (con una excepción propia, `Desconocida`, para no confundirlo con un `KeyError` interno). Filtro rápido inexistente, filtro de la otra vista o filtro de Wireshark no válido → 422. Falta `tshark` o no se puede leer la captura → 503. Con `NEMOTEL_SOURCE=mock`, una historia coherente: arranque del gNB, registro del UE, sesión PDU y errores del core, pasada por los mismos intérpretes, y 37 paquetes tomados del `gnb_mac.pcap` real.

#### 4.40.9 Pruebas

`backend/tests/test_logs.py`: **73 pruebas**, herméticas. El laboratorio se simula en una carpeta temporal, y Docker y `tshark` se sustituyen por funciones falsas, salvo las que validan cada filtro rápido con el `tshark` real sobre un PCAP vacío (se saltan si no está instalado).

| Bloque | Qué se prueba |
|---|---|
| Intérpretes | Fecha, capa, nivel y slot del gNB; continuaciones; colores y año del core; `FATAL`; consola y tablas de métricas; control fallido |
| Agrupación | Repeticiones y primera fecha; UUID del core |
| Filtros | Ids únicos; `nr-rrc` de la instalación; comas en los conjuntos; cada filtro compila en `tshark`; un filtro mal escrito se rechaza; «Registro del UE» no confunde el NRF ni el túnel |
| Fuentes | Descubrimiento de 2 UEs con comentarios en línea; `netns` raro descartado entero; variables de rutas; YAML que no es un diccionario; rutas por defecto dentro de `Logs` |
| Lectura incremental | Solo lo nuevo; truncado; reescritura en el mismo sitio con el mismo tamaño (huella); ventana; 8 hilos a la vez sin duplicados |
| Docker | Salidas juntas, motivos legibles y la caché de 2 s |
| `tshark` | Paquete con dirección, RNTI y aviso; captura a medio escribir (código 14); filtro rechazado; sin `tshark`; orden entrecomillada; parada al pasar del límite (con un `tshark` falso que escribe 100.000 líneas) |
| Fuente real y rutas | Lectura real de gNB, UE, control y core; Docker caído no tumba lo demás; ids del core estables; 404, 422 y 403 con su motivo; captura vacía sin llamar a `tshark` |

**Suite completa: 637 pruebas correctas.**

#### 4.40.10 Verificación con las herramientas de ECC

Las herramientas de ECC (Everything Claude Code) se usaron en solo lectura desde una copia; no se ejecutó su instalador.

**`verification-loop`:**

| Fase | Resultado |
|---|---|
| Compilación (`compileall`, `node --check`) | Correcta |
| Tipos y lint (pyright, ruff, mypy) | **No instalados** en el entorno: fase no ejecutada |
| Pruebas | 628 correctas en la primera pasada y 637 tras las correcciones |
| Cobertura | `coverage` no está instalado |
| Búsqueda de secretos, `innerHTML` con datos y `shell=True` | Limpia |

**`browser-qa`** contra la API real (puerto 8010, `NEMOTEL_SOURCE=real`):
- 0 errores de consola, todas las peticiones `/api/logs` con 200, CLS 0 y carga en 138 ms.
- Funcionan:
  - Buscar un IMSI.
  - «Grave», que deja solo graves y críticos.
  - La lista vacía con «Quitar filtros».
  - Los atajos `/`, ←/→ e Inicio/Fin.
  - Un filtro de Wireshark mal escrito, que muestra el error de `tshark`.
  - `mac-nr.rar`, que da 1 paquete.
  - El mensaje de la captura NGAP vacía.
- Comprobado a 375 px, a 768 px y en escritorio, con los temas oscuro y claro.

**Revisiones de los agentes de ECC** y qué se hizo con cada hallazgo:

| Revisor | Hallazgo | Corrección |
|---|---|---|
| `security-reviewer` | Los registros (IMSI, IPs, configuración) se servían a cualquier `Host`: DNS rebinding | Dependencia del router que exige un `Host` local (403 si no) |
| `security-reviewer` | Rutas por defecto de los UEs en `/tmp` (otro usuario podría colocar un fichero) | Se buscan en `<laboratorio>/Logs` |
| `security-reviewer` | `tshark` sin límite de procesos ni de salida | Semáforo de 2, lectura en streaming y parada al pasar del límite |
| `security-reviewer` | `profundidad_mb` libre (1-64): cada valor creaba un estado de lectura | Solo 8, 16, 32, 48 o 64 |
| `fastapi-reviewer` / `python-reviewer` | Estado incremental sin cerrojo: dos peticiones a la vez podían duplicar líneas | Cerrojo en `incremental.leer` y en las cachés de `lectura` y `capturas` |
| `fastapi-reviewer` / `python-reviewer` | Reescritura en el mismo sitio sin detectar; orden de dos sentencias que dejaba `inicio` mal; el recorte no movía `inicio` | Huella de 64 bytes; las dos sentencias corregidas |
| `fastapi-reviewer` / `python-reviewer` | Sin límite global de eventos | 200.000 en total |
| `fastapi-reviewer` / `python-reviewer` | `KeyError` capturado como «desconocido» (escondería un fallo interno) | Excepción propia `Desconocida` |
| `fastapi-reviewer` / `python-reviewer` | Ids del core por índice (cambiaban al llegar líneas nuevas) | Hash de la línea |
| `fastapi-reviewer` / `python-reviewer` | `version()` lanzaba `tshark` en cada petición | Se calcula una vez |
| `fastapi-reviewer` / `python-reviewer` | `descartables()` se recalculaba por evento | Se calcula una vez |
| `fastapi-reviewer` / `python-reviewer` | YAML del gNB que no es un diccionario tumbaba `/fuentes` | Se ignora |
| `fastapi-reviewer` / `python-reviewer` | `Query` en un parámetro de ruta | `Path(ge=1)` |
| `fastapi-reviewer` / `python-reviewer` | `stat` sin capturar en una captura borrada | `ErrorCaptura` con el motivo (503) |
| `a11y-architect` | Los botones de filtros rápidos se recreaban en cada clic y el foco se perdía | Se crean una vez y solo cambia `aria-pressed` |
| `a11y-architect` | El refresco cada 3 s y 15 s rehacía la lista y la tabla: se perdían el foco y la posición | Solo se repintan si cambian los datos, y el foco se restaura por id o número |
| `a11y-architect` | La región «polite» anunciaba «Actualizando…» en cada refresco | Se escribe solo si el texto cambia; el refresco automático no anuncia nada |
| `a11y-architect` | Filas de paquetes con `tabindex`, `aria-label` y `aria-selected` en un `tr` | Un `<button>` en la celda Nº, la selección con `aria-current` y ↑/↓ entre botones |
| `a11y-architect` | Al elegir una fila, el foco saltaba al panel de detalle | Se queda en la lista |
| `a11y-architect` | Al saltar a la captura, el foco se quedaba en un botón oculto | Va al título «Paquetes» |
| `a11y-architect` | Hitos de los UEs distinguidos solo por color | Icono por estado y texto para el lector |
| `a11y-architect` | Selección de una fila crítica o grave poco visible | Contorno de 2 px |
| `a11y-architect` | Tinte del chip de nivel pulsado al 14 % (contraste justo en tema claro) | 8 % |
| `a11y-architect` | `<pre>` con nombre pero sin rol | `role="region"` |
| `a11y-architect` | Faltaban Inicio y Fin en las pestañas | Añadidos |
| `a11y-architect` | Buscador sin anillo de foco | `:focus-within` |
| `a11y-architect` | Atajo `/` sin indicar | Visible en la cabecera |

Después de las correcciones se volvió a comprobar en el navegador, a 768 px y con el tema claro:
- El foco sigue en el filtro rápido pulsado.
- Una fila de evento con el foco lo conserva tras el refresco.
- Fin lleva a «Capturas».
- ↓ pasa al paquete siguiente, y el clic lo marca con `aria-current` sin mover el foco.
- No hay desbordamiento horizontal ni errores de consola nuevos.

#### 4.40.11 Lo que enseñó el laboratorio real

El filtro «Errores y avisos» sacó, en un clic, problemas reales:
- **UPF:** «Invalid packet [IP version:6, Packet Length:48]» ×6. El UE manda IPv6 (probablemente *router solicitations*) y la sesión es solo IPv4. Es inofensivo, pero ensucia el registro.
- **Core:** un `FATAL` con `backtrace()` (×5) al reiniciar el core, a las 18:04:23.
- **Core:** «NGReset» con «Cause[Group:1 Cause:21]» ×3, el reinicio de la interfaz N2 cuando el gNB vuelve a conectar.
- **Core:** «UnRef NF EndPoint» y «NF has already been added», ruido del NRF al reiniciar las funciones.
- **gNB:** «CPUn scaling governor is not set to performance» ×16, uno por núcleo. Conviene poner el gobernador en `performance` para la radio en tiempo real.

#### 4.40.12 Limitaciones

- **Las capturas NGAP y NAS se quedan en 0 bytes hasta que se para el programa:** srsRAN las escribe al cerrar. La interfaz lo explica; la captura MAC sí se va escribiendo.
- **`ue.log` puede ser compartido:** si dos UEs tienen el mismo `filename`, sus líneas se mezclan. Cada UE debería tener el suyo.
- **Continuaciones partidas:** si un evento con líneas de continuación queda partido entre dos lecturas incrementales, las continuaciones de la segunda se pierden. Solo pasa con el volcado de configuración del arranque.
- **Sin lint ni cobertura:** pyright, ruff, mypy y coverage no están instalados; esas fases de ECC no se ejecutaron.
- **El core se lee de Docker**, no de un fichero: si Docker no responde, el core queda «sin datos» y lo demás sigue.
- ~~**La cabecera global** muestra «ESPERANDO DATOS» al abrir `#logs` directamente: solo Salud publica ese estado.~~ **Resuelto en `feat/resumen`** con `shell/estado.js` (sección 4.47).
- **Pendiente:** la «ficha de solución» del administrador (anotar la causa y la solución de un error que se repite), prevista en `docs/MODULOS.md`, no se ha hecho.

#### 4.40.13 Diagramas de arquitectura (Archify)

- **Vista general** (`architecture/nemotel-arquitectura.html`): se rehízo sobre el commit actual, `e8e417d`. Las 34 referencias antiguas se volvieron a comprobar y 5 se movieron a sus líneas nuevas tras el refactor. Se añadieron el módulo **Laboratorio** (`/api/laboratorio`, que abre una terminal con `scripts/lab.sh` y `sudo`) y el módulo **Logs** (`/api/logs`), con los ficheros del laboratorio. El nodo antiguo de control pasa a llamarse «Control desde Seguridad UE». Con 18 componentes, la disposición automática salía de 2.100 px de ancho; se colocaron en una rejilla de 5 columnas (1.240 px).
- **Detalle de Logs** (`architecture/nemotel-logs.html`, enlazado desde el nodo «Módulo Logs»):
  - De la pestaña al router con la comprobación de `Host`.
  - La fuente de ejemplo y la real.
  - Intérpretes, descubrimiento, lectura incremental, registros del core, motor y capturas.
  - Debajo, lo que se lee del laboratorio: configuración, registros, el core, los PCAP y `tshark`.
  - Tres tarjetas: filtros de un clic, el `gnb.log` de 42 MB y solo lectura.
- Comprobaciones de Archify superadas en los dos: esquema, referencias a código contra el commit, entrega, comprobación estricta y navegador. Se revisaron las capturas: los cruces de la vista general se resuelven sin tapar ningún nodo.
- `architecture/analizar.sh` comprueba ahora también que existan `laboratorio` y `logs`.

**Ficheros:**
- Backend: `backend/app/modules/logs/` (`schemas`, `filtros`, `parsers`, `lectura`, `incremental`, `fuentes`, `capturas`, `motor`, `router`, `collectors/real`, `collectors/mock`).
- Frontend: `frontend/js/modules/logs/` (`index`, `registros`, `capturas`, `comun`) y `frontend/css/logs.css`.
- Pruebas: `backend/tests/test_logs.py`.

### 4.41 Trabajo de las demás ramas: qué faltaba en el informe (revisión del 2026-12-13)

> [!info] Por qué esta sección
> El informe de cada rama solo contaba el trabajo de esa rama. Al revisar **todas** las ramas de `borgg16/nemotel` y del fork `Tortri/nemotel`, se comprobó que había trabajo que no aparecía en ningún informe: lo de los pull requests #2 a #15 posterior a la sección 13, la pestaña Resumen, los idiomas, las evidencias y las dos ramas que no se han integrado (Mapa e IPs en Salud). Las secciones 4.42 a 4.49 lo recogen, sacado de los commits, de los textos de los pull requests (rama auxiliar `pr-textos` del fork) y del código.

**Mapa de ramas y pull requests** (estado en GitHub el 2026-12-13):

| PR | Rama | Qué aporta | Tarea | Estado | ¿En `feat/resumen`? |
|---|---|---|---|---|---|
| #1 | `feat/seguridad-ue` | Módulo Seguridad UE: detección, datos reales y portal de Edison | T12, T16 | **Fusionado en `main`** | Sí |
| #2 | `feat/seguridad-ue-sesiones` | `lab.sh` y sesiones guardadas en `Logs/old/` | T25 | Cerrado | Sí |
| #3 | `feat/configuracion-lab` | `nemotel.env` para instalación nativa o VM, `docs/INSTALAR.md` | T32 | Cerrado | Sí |
| #4 | `feat/seguridad-ue-secuencia` | Secuencia de arranque con el tiempo de cada paso | T24 | Cerrado | Sí |
| #5 | `feat/levantar-todo` | «Levantar todo» y «Detener todo» | T15 | Cerrado | Sí |
| #6 | `feat/logs` | Pestaña Logs propia de Tortri (logs en vivo y sesiones) | T25 | Cerrado; **sustituido** por el #11 | No (superado) |
| #7 | `feat/mapa` | Pestaña Mapa: gNB fijo y UE en movimiento simulado | T23, T35 | Cerrado | **No** |
| #8 | `feat/token-acciones` | Token en las acciones con efecto | R7, T36 | Cerrado | Sí |
| #9 | `feat/salud-ips` | IPs y puertos de cada componente en las tarjetas de Salud | T21 | Cerrado | **No** |
| #10 | `docs/informe-seguridad-ue` | Sección 13 de este informe | — | Cerrado | No (incluida en este informe unificado) |
| #11 | `feat/evidencias` | Evidencias comunes, log del portal y sesiones en Logs | T25 | Cerrado | Sí |
| #12 | `feat/laboratorio-secuencia` | Secuencia con tiempos y evidencias en el módulo Laboratorio | T24 | Cerrado | Sí |
| #13 | `feat/seguridad-ue-trazabilidad` | Trazabilidad con evidencias; fuera el control duplicado | T16 | Cerrado | Sí |
| #14 | `feat/idiomas` | Interfaz en español e inglés | — | Cerrado | Sí |
| #15 | `feat/resumen` | Pestaña Resumen y un solo WebSocket del gNB | — | Cerrado | Es la rama |

> [!warning] Estado de integración real (antes de unificar)
> Así estaba antes de crear `proyecto-unificado` (sección 4.51), que ya lo reúne todo. Solo el PR #1 está fusionado en `main`. Lo demás vive en ramas: **`feat/resumen` es la que más reúne** (Salud, Logs, Laboratorio, Seguridad UE con trazabilidad, idiomas, Resumen y token), pero le faltan los dos últimos commits de `feat/asistente` (tarjeta de estado y continuo Edge-Cloud), la pestaña Mapa (`feat/mapa`) y las IPs de Salud (`feat/salud-ips`). Hay ramas iguales en `origin` y en el fork; el fork tiene además `pr-textos` (auxiliar, borrable).

**Pruebas por rama** (ejecutadas el 2026-12-13 en copias temporales, sin tocar el repositorio):

| Rama | Resultado |
|---|---|
| `feat/resumen` | **711 correctas** |
| `feat/asistente` | 474 correctas |
| `feat/mapa` | 357 correctas (12 del Mapa) |
| `feat/salud-ips` | 281 correctas (8 de direcciones) |

```mermaid
gitGraph
    commit id: "Salud fases 0-6"
    branch feat/seguridad-ue
    commit id: "Seguridad UE (PR #1)"
    checkout main
    merge feat/seguridad-ue id: "Fusión PR #1"
    branch feat/asistente
    commit id: "Asistente LangGraph"
    branch salud
    commit id: "Refactor + Laboratorio + varios UE"
    branch logs
    commit id: "Módulo Logs"
    branch feat/resumen
    commit id: "Token R7, nemotel.env, T15, T24"
    commit id: "Evidencias (T25)"
    commit id: "Trazabilidad Seguridad UE"
    commit id: "Idiomas ES/EN"
    commit id: "Pestaña Resumen"
    checkout feat/asistente
    commit id: "Tarjeta de estado"
    commit id: "Continuo Edge-Cloud"
    checkout main
    branch feat/mapa
    commit id: "Pestaña Mapa (T23, T35)"
    checkout main
    branch feat/salud-ips
    commit id: "IPs en Salud (T21)"
```

*El grafo es simplificado: muestra de qué rama sale cada bloque de trabajo, no cada commit ni cada fusión intermedia.*

### 4.42 Evidencias comunes y log del portal en Logs (PR #11, T25)

**Idea:** cualquier afirmación de la aplicación («el UE falló al registrarse», «el gNB arrancó») debe poder **demostrarse** con la línea de log o la orden que la respalda.

- **`core/evidencia.py`:** modelo común `Evidencia` con tres formas: una línea de log (fichero, número de línea y marca de tiempo), una muestra de métricas, o una orden con su salida. Incluye la lectura segura del contexto (solo ficheros del laboratorio).
- **Fuente «portal» en Logs:** el propio backend escribe `nemotel_portal.log` con el mismo formato que srsRAN (sin el sondeo de las pantallas), así que se filtra como un registro más.
- **Vista «Sesiones guardadas»** (`Logs/old/<fecha_hora>/`) dentro de Logs, con número de línea, y `GET /api/logs/fragmento`, que solo sirve ficheros del laboratorio.
- **Frontend:** `shared/evidencia.js` con el botón **«Evidencia»** y un visor que marca la línea y enlaza a Logs. El hash admite parámetros (`#logs?fuente=…&q=…`), así que se puede saltar desde otra pestaña al punto exacto del log.
- Sustituye a la parte de sesiones y log del portal del PR #6 (la pestaña Logs de Tortri), integrándola en el módulo Logs de la sección 4.40.
- **Pruebas:** 17 en `test_logs_evidencias.py`.

### 4.43 Laboratorio: secuencia paso a paso con tiempos y evidencias (PR #12, T24)

- **`scripts/lab.sh`** apunta cada paso (inicio, fin y estado) en `pasos.jsonl`, con sus evidencias: la línea de «gNB started» y la de «PDU Session Establishment successful» (fichero y número de línea), y las órdenes que comprueban N2, la IP del UE, su ruta y el ping por el túnel. La acción entera se añade a `Logs/nemotel_secuencias.jsonl`, de modo que la última se ve hasta la siguiente, también tras reiniciar el equipo.
- Al parar el gNB (o todo) **guarda los logs de la sesión** comprimidos en `Logs/old/<fecha_hora>/` (se conservan las 50 últimas).
- **`scripts/nemotel-env.sh`:** un solo cargador de `nemotel.env` para `arrancar.sh` y `lab.sh` («~» es la carpeta del usuario también con `sudo`). El fichero se lee como texto, **sin ejecutarlo**, y el entorno gana al fichero.
- **`core/rutas.py`:** las carpetas del laboratorio en un solo sitio (lo usan Logs y Laboratorio).
- **Salud:** el panel de control enseña la secuencia con la duración de cada paso y sus evidencias (`salud/secuencia.js`); `GET /api/laboratorio/secuencias`.
- **Pruebas de `lab.sh`:** 53 en `test_lab_sh.py` y 49 en `test_laboratorio.py`. Tres commits posteriores las hicieron robustas en GitHub Actions: la máquina virtual de GitHub tiene un reloj que salta, así que ya no se exige que las horas de reloj de pared de los pasos vayan en orden, y cuando falla el orden la prueba dice qué paso y con qué horas.

### 4.44 Token de acciones integrado en toda la aplicación (PR #8 y commit `07aa194`, riesgo R7, T36)

**Problema (R7):** `proteger()` solo comprobaba el origen local y la cabecera `X-Nemotel`; **cualquier programa o usuario del mismo equipo** podía pedir una acción con efecto.

- **`core/seguridad.py`:** además pide el token en `X-Nemotel-Token`, comparado en **tiempo constante**. El token es `NEMOTEL_TOKEN` o el de `~/.config/nemotel/token` (permisos 0600, del usuario que lanzó `sudo`), que se crea la primera vez y se reutiliza.
- Al arrancar, la terminal muestra el enlace con `#token=…`; **no** va al log del portal. `shared/token.js` lo recoge al cargar la página, lo guarda en el navegador, lo **quita de la dirección** y lo añade a cada acción (`cabecerasAccion()`).
- **Fallo de integración corregido:** el panel de control de Salud y las acciones aprobadas en el Asistente no enviaban el token y recibían 403. Ahora `postAccion()` y el cliente interno del Asistente lo llevan.
- **Pruebas:** 9 en `test_token.py` (fichero, reutilización y las tres comprobaciones).

```mermaid
flowchart LR
    P[Petición de acción] --> A{¿Origen local<br/>y Host local?}
    A -- no --> X[403]
    A -- sí --> B{¿Cabecera<br/>X-Nemotel: 1?}
    B -- no --> X
    B -- sí --> C{¿Token correcto?<br/>tiempo constante}
    C -- no --> X
    C -- sí --> D[Lista cerrada de acciones]
    D --> E[Acción + auditoría]
```

### 4.45 Seguridad UE: trazabilidad con evidencias y un solo control del laboratorio (PR #13)

**Trazabilidad.** Cada factor de riesgo lleva sus evidencias:
- Exceso de subida: la última muestra del WebSocket del gNB de ese UE.
- Tormenta de señalización y fallos de registro: las líneas de `ue.log` contadas en el último minuto, con fichero, número de línea y hora. `registros_ue.leer()` numera las líneas aunque solo lea el final del log.
- El historial guarda las evidencias de cada intento, de cada cambio de clasificación y de cada acción (qué la motivó, cada orden ejecutada con su salida y su código). Las bases de datos anteriores **se migran** solas (columna nueva).
- Pantalla: botón «Evidencia» en cada factor, intento de registro y evento del historial.

**Simplificación: el control del laboratorio queda en un solo sitio.** Se resuelve el punto abierto de la sección 4.38 (dos paneles con lógica parecida):
- Fuera del módulo Seguridad UE: `laboratorio.py`, `secuencia.py`, su `lab.sh`, `POST /control/{accion}`, `GET /secuencias` y `GET /sesiones*` (las sesiones se leen en Logs).
- `acciones.py` conserva solo limitar, bloquear, liberar y el simulador. Bloquear y liberar paran y vuelven a iniciar el UE **con `scripts/lab.sh`**, así que hay una sola forma de arrancarlo.
- `GET /control` queda como estado de solo lectura; la pantalla enlaza al control de Salud. **El Asistente propone arrancar y parar con `/api/laboratorio/acciones`** (el módulo nuevo), ya no con el de Seguridad UE.
- Ya **no hace falta ejecutar la API como root** para nada del laboratorio.
- **Pruebas:** 13 nuevas de configuración (`test_seguridad_ue_ajustes.py`) y las de datos reales ampliadas.

### 4.46 Interfaz en español e inglés (PR #14)

- **`core/i18n.js`:** idiomas, `t("texto {n}", valores)` y `locale()`. El idioma se guarda en el navegador; cambiarlo recarga la página. Botón **ES/EN** en la cabecera.
- **`core/traductor.js`:** con inglés, traduce lo que se pinta (textos, `title`, `aria-label`, `placeholder`) en cuanto aparece, incluido lo que llega de la API, con el diccionario `frontend/js/i18n/en.js` («texto en español» → «English text», con partes variables). **Los módulos no cambian.** No se traducen los logs, las evidencias ni lo que escribe el Asistente.
- Números y fechas con `locale()` en lugar de `es-ES`.
- `scripts/textos_sin_traducir.py` lista lo que falta; `test_idiomas.py` (4 pruebas) exige el marco. `docs/MODULOS.md` §12 explica cómo añadir un texto o un idioma.

### 4.47 Pestaña Resumen y una sola conexión al WebSocket del gNB (PR #15)

- **Resumen** es ahora la primera pestaña. Orden: Resumen, Salud, Seguridad UE, Logs y Asistente. Enseña:
  - Qué está en marcha: core, gNB, N2 y cada UE, con la última acción y su tiempo.
  - El **plan de direcciones e interfaces** (N2, N3, N6, radio ZMQ y métricas), sacado de `nemotel.env` y de las configuraciones.
  - La última conexión del UE con sus fases y su evidencia.
  - Los avisos recientes: UEs que vigilar y errores y avisos de los logs.
- Lee lo que ya dan los otros módulos; solo añade `GET /api/resumen/direcciones`.
- **`core/gnb_ws.py`:** un único cliente del WebSocket de métricas por URL, al que se suscriben Salud y Seguridad UE (antes, una conexión cada uno). Un suscriptor que falla no deja sin datos al resto. Resuelve el hallazgo de estructura de la sección 4.34.
- La cabecera y la barra lateral se mantienen al día en todas las pestañas (`shell/estado.js`), no solo en Salud. Corrige la limitación de Logs («ESPERANDO DATOS» al abrir `#logs` directamente, sección 4.40.12).
- **Pruebas:** 3 de Resumen y 3 del cliente común del WebSocket.

```mermaid
flowchart LR
    G[gNB<br/>WebSocket :8001] --> C[core/gnb_ws.py<br/>una conexión por URL]
    C --> S[Salud<br/>UEs, radio, tráfico]
    C --> U[Seguridad UE<br/>caudal por UE]
    S --> R[Resumen]
    U --> R
    L[Logs] --> R
    LAB[Laboratorio] --> R
```

### 4.48 Integración continua en verde (commit `b557446`)

- `laboratorio/terminal.py` toma `shutil.which` al llamar y no al definir la función, así que las pruebas que lo sustituyen funcionan también en un equipo sin terminal gráfica (el de GitHub).
- El cliente interno del Asistente lleva solo el token; la cabecera `X-Nemotel` la pone cada acción aprobada.
- Con esto, el flujo «Pruebas» de GitHub Actions pasa en verde: queda resuelto el punto «la integración continua no se ha ejecutado nunca» de la sección 4.25.

### 4.49 Mapa (T23, T35) e IPs en Salud (T21)

> [!success] Integradas el 2026-12-13
> Las dos ramas y los dos últimos commits de `feat/asistente` están fusionados en `proyecto-unificado` (sección 4.51). Lo que sigue describe lo que aporta cada una.

**Pestaña Mapa (`feat/mapa`, PR #7).**
- Módulo `mapa`: `GET /api/mapa/escenario` (plano, gNB, ruta, longitud y periodo) y `GET /api/mapa/posicion?t=` (dónde está el UE y a qué distancia del gNB).
- `escenario.yaml`: plano ilustrativo de 30 × 18 m (laboratorio, aula, pasillo y despachos), gNB fijo en el rack (`10.53.1.1`, banda n3, 10 MHz por ZMQ) y una ruta del UE a 1,2 m/s por el laboratorio, el pasillo y el aula. **T35:** se cambia editando el fichero o con `NEMOTEL_MAPA`, y se valida al leerlo con un mensaje que dice qué falla.
- La posición depende solo del reloj: todas las pantallas ven lo mismo, y la pantalla anima con la misma cuenta que el backend.
- SVG sin dependencias ni internet, con anillos de 5, 10 y 15 m, ruta, estela, distancia al gNB, tramo y avance; pausa y velocidad ×1, ×2 y ×4 solo en la vista.
- **Es solo visual:** la potencia y la radio real (ZMQ) no cambian con la posición. 12 pruebas.

**IPs y puertos en las tarjetas de Salud (`feat/salud-ips`, PR #9).**
- `collectors/direcciones.py`: lo esperado sale de `nemotel.env` (por defecto, los valores de la guía) y se comprueba en vivo, como mucho cada 10 s:
  - IP del gNB en una interfaz del equipo y mensajes del WebSocket de métricas.
  - IP del contenedor del core: AMF N2 38412/SCTP y UPF N3 2152/UDP; `ogstun` (N6) dentro del contenedor.
  - IP del UE en `tun_srsue` (con `sudo`) y ruta a los UEs.
  - En el host, sus interfaces y si Grafana responde.
- Lo que no se puede comprobar queda «sin datos», nunca «correcto». Campo opcional `addresses` en cada tarjeta, así que sin comprobador no cambia nada. 8 pruebas.
- Iba **encima de la rama `salud` antigua**. Al fusionarla en `proyecto-unificado` solo chocó `salud.css` (se conservaron los estilos de ambas partes); `schemas.py`, `real.py` y `cards.js` se unieron solos.

**Pestaña Logs de Tortri (`feat/logs`, PR #6): superada.** Era una pestaña de logs en vivo con cursor en bytes y el visor de sesiones. Su parte de sesiones y log del portal pasó al módulo Logs de la sección 4.40 con el PR #11; la rama ya no hace falta.

```mermaid
flowchart TB
    subgraph Integrado["Integrado en feat/resumen"]
        A[Salud] --- B[Laboratorio]
        B --- C[Logs + evidencias]
        C --- D[Seguridad UE + trazabilidad]
        D --- E[Resumen]
        E --- F[Idiomas · Token]
    end
    subgraph Fusionadas["Fusionadas el 2026-12-13"]
        G[feat/asistente:<br/>tarjeta de estado + Edge-Cloud]
        H[feat/mapa: T23, T35]
        I[feat/salud-ips: T21]
    end
    Integrado --> U[proyecto-unificado]
    G --> U
    H --> U
    I --> U
```

### 4.50 Tareas del plan y dónde están

Referencias a tareas (T) y riesgos (R) del plan que aparecen en commits y pull requests:

| Código | Qué es | Dónde | Estado |
|---|---|---|---|
| T12 | Detección de UEs anómalos | Seguridad UE (PR #1) | Hecho |
| T15 | «Levantar todo» y «Detener todo» | PR #5; después, control del módulo Laboratorio | Hecho |
| T16 | Acciones sobre el UE (limitar, bloquear) y su trazabilidad | PR #1 y #13 | Hecho; solo para el UE del laboratorio |
| T21 | IPs y puertos de cada componente | `feat/salud-ips` | Hecho, integrado en `proyecto-unificado` |
| T23 | Mapa con el gNB y el UE en movimiento | `feat/mapa` | Hecho, integrado en `proyecto-unificado` |
| T24 | Secuencia de arranque con tiempos | PR #4 y #12 | Hecho |
| T25 | Logs y sesiones guardadas | Sección 4.40 y PR #11 | Hecho |
| T32 | Validar en la VM del laboratorio | `nemotel.env` y `docs/INSTALAR.md` | Preparado; **falta probar en la VM** |
| T35 | Escenario del mapa configurable | `feat/mapa` (`NEMOTEL_MAPA`) | Hecho, integrado en `proyecto-unificado` |
| T36 / R7 | Token en las acciones con efecto | PR #8 y `07aa194` | Hecho |


### 4.51 Rama `proyecto-unificado` y verificación con ECC (2026-12-13)

**Cómo se unió.** La rama sale de `feat/resumen` (la más completa) y fusiona, por este orden:

| Fusión | Conflictos | Cómo se resolvieron |
|---|---|---|
| `feat/asistente` (tarjeta de estado y continuo Edge-Cloud) | `agente.py` e `informe.md` | Los dos commits se escribieron sobre el agente **anterior** al refactor de complejidad (4.35). Se llevaron a mano a la estructura nueva: `_ejecutar_lecturas` guarda el artefacto de cada lectura (tarjeta de estado) y `_Traductor` emite el evento `estado` y, en `_nivel_y_recorte`, el nivel que respondió y el aviso de recorte. La revisión posterior lo comparó línea a línea con el original: mismo orden de eventos y mismo alcance del estado. |
| `feat/mapa` | `registry.js` y su prueba | Orden de pestañas: Resumen, Salud, **Mapa**, Seguridad UE, Logs y Asistente. El `seguridad_ue/laboratorio.py` que la rama volvía a traer sigue borrado (ese control vive en el módulo Laboratorio). |
| `feat/salud-ips` | `salud.css` | Se conservan los estilos del control y de la secuencia del laboratorio junto a los nuevos del bloque «Direcciones». |

```mermaid
gitGraph
    commit id: "feat/resumen"
    branch proyecto-unificado
    commit id: "base"
    commit id: "+ feat/asistente (Edge-Cloud)"
    commit id: "+ feat/mapa (T23, T35)"
    commit id: "+ feat/salud-ips (T21)"
    commit id: "Correcciones ECC"
    commit id: "Informe + resumen"
    commit id: "Archify"
```

**Verificación con ECC (Everything Claude Code).** Se aplicaron sus herramientas en modo de solo lectura (sin instalar nada de ECC en el proyecto):

| Herramienta de ECC | Qué se hizo | Resultado |
|---|---|---|
| `verification-loop` · compilación | `compileall` del backend, `node --check` de los 53 módulos JS, `bash -n` de los scripts | Todo correcto |
| `verification-loop` · tipos | `mypy` sobre `backend/app` | 92 avisos, casi todos de tipado (`env: dict \| None`, *stubs* de LangGraph); los que parecían fallos se comprobaron y están protegidos en el código |
| `verification-loop` · lint | `ruff` | Sin errores de pyflakes en el código; solo estilo (orden de imports, `datetime.UTC`) |
| `verification-loop` · pruebas | `pytest` con `coverage` | **779 correctas, 94 % de cobertura** (ningún fichero por debajo del 84 %) |
| `verification-loop` · seguridad | Búsqueda de secretos, `shell=True`, `innerHTML`, `eval`, `console.log` | Sin secretos ni `innerHTML` con datos; `shell=True` revisado por el agente de seguridad |
| `browser-qa` | Las seis pestañas en el navegador con `--mock`, consola, red y anchos de 375 px | Sin errores de consola ni respuestas 4xx/5xx; **la página se salía de ancho en móvil** (corregido) |
| `security-reviewer` + `security-review` | Revisión completa del backend y los scripts | 2 altos (solo con el backend en `sudo` en un equipo compartido), 3 medios y 5 bajos |
| `python-reviewer` + `fastapi-reviewer` | Revisión del backend y de los puntos de fusión | Fusión equivalente; 1 alto, 5 medios y varios bajos |
| `a11y-architect` + `frontend-a11y` | WCAG 2.2 AA de lo no revisado (Resumen, Mapa, Salud nueva, Asistente, idiomas) | 2 altos, 5 medios y 6 bajos |

**Corregido (con aprobación de cada grupo y con pruebas nuevas):**

- **Seguridad.** `POST /api/seguridad_ue/modo` pasa por `proteger()`. El visor de evidencias rechaza enlaces simbólicos (un `/tmp/gnb.log → /etc/shadow` ya no se lee). `lab.sh` no acepta una carpeta de estado de otro usuario ni un enlace, y como root usa `/run/nemotel-control`. `nemotel.env` solo carga variables `NEMOTEL_*` (no `PATH`, `LD_PRELOAD` ni `BASH_ENV`).
- **Asistente.** Una propuesta ya decidida no se vuelve a ejecutar aunque el grafo aún no se haya reanudado (doble clic o pestaña cerrada).
- **Salud · Direcciones.** Una URL mal escrita en `nemotel.env` ya no da 500; si el bloque falla, Salud sigue con sus tarjetas; las órdenes (`docker`, `ip`) se lanzan sin el cerrojo cogido y, mientras se recalcula, se sirve el último valor.
- **Mapa.** `?t=` validado (`nan`, `inf` o fuera de rango daban 500).
- **Accesibilidad.** Resumen solo repinta un panel si cambian sus datos (no se pierde el foco cada 5 s); en el Asistente, `aria-busy` durante el streaming, el foco vuelve a la entrada, los chips Edge-Cloud dicen su estado al lector y las respuestas llevan `lang="es"`; contraste del UE en el mapa (tema claro) y del chip caído; el mapa arranca en pausa con «reducir movimiento»; botón ES/EN y región de progreso de Salud corregidos.
- **Móvil.** A 375 px los chips de la cabecera y las sugerencias bajan de línea, y `.table-wrap` contiene los textos `.sr-only` que ensanchaban la página.

**Lo que no se pudo probar en este equipo:** el Asistente con Ollama real (aquí no hay modelo; sus 130 pruebas usan un modelo falso) y las acciones reales con `sudo` sobre el laboratorio. Los hallazgos que no se han tocado, por ser de la parte de demostración o por decisión del equipo, están en la sección 11 («Pendiente: hallazgos de la verificación con ECC»).

### 4.52 Arquitectura completa con Archify (rama `proyecto-unificado`, 2026-12-13)

La vista general de la sección 4.34 se hizo el 2026-12-09, antes del módulo Laboratorio, de Resumen, del Mapa, de Direcciones y del continuo Edge-Cloud (todavía mostraba el control dentro de Seguridad UE). Se ha rehecho desde el código de `proyecto-unificado`, con referencias a líneas verificadas contra el commit `3de0594`:

- **Diagrama:** `architecture/nemotel-arquitectura.html` (fuente: `architecture/nemotel.architecture.json`). Operador → interfaz web → FastAPI; los siete módulos dentro del proceso sin privilegios (montados en `/api/<carpeta>`); `proteger()` del núcleo en rojo para Laboratorio, Seguridad UE y la aprobación del Asistente; `scripts/lab.sh` como única pieza con root, que arranca el core, el gNB y cada srsUE; Ollama Cloud/Fog/Edge; almacenes SQLite y ficheros del laboratorio. Las cajas de Salud, Seguridad UE, Logs y Asistente enlazan a sus vistas de detalle, y cada una tiene «Volver al diagrama principal».
- **Vistas de detalle rehechas** (fijadas al commit `5127963`, todas las referencias comprobadas contra el código):
  - **Salud:** añade Direcciones (T21), que comprueba IPs y puertos y no tumba Salud si falla, y el cliente WebSocket común de `core/gnb_ws.py`, que el colector ya solo adapta. Una tarjeta recuerda que el panel de control de la pestaña habla con `/api/laboratorio`.
  - **Seguridad UE:** el antiguo «Control del laboratorio» pasa a ser «Acciones sobre el UE» (`acciones.py`: limitar, bloquear, liberar y simular con `tc`, `ip netns` e `iperf3`); arrancar y parar ya es del módulo Laboratorio. `proteger()` incluye el token y protege también el cambio de modo.
  - **Asistente:** añade el continuo Edge-Cloud (Cloud → Fog → Edge, sondeo, respaldo y recorte del contexto), que usan el filtro y el modelo; las acciones aprobadas pueden ir a Laboratorio, y una propuesta solo se decide una vez.
  - **Logs:** mismo contenido, con las líneas actualizadas (por ejemplo, la comprobación del `Host` local está ahora en `logs/router.py:39`).
- **Análisis de código:** `architecture/nemotel-analisis.html` (Code Analysis de Archify sobre el backend Python, 81 ficheros sin contar pruebas): **0 errores, 0 avisos y 13 notas** (había 2 avisos; los dos se resolvieron, ver las filas «resuelto»).

| Hallazgo | Dónde | Lectura |
|---|---|---|
| ~~Complejidad 28~~ resuelto | `ajustar_al_contexto` (`asistente/continuum.py`) | El recorte del historial para que quepa en el contexto de cada nivel. Se dividió en un paso por cada regla de recorte (`_Recortador`: consultas, respuestas, acortar y omitir mensajes del operador) más `_partir` y `_con_nota`; ninguna parte llega a complejidad 15. Mismo comportamiento: las 779 pruebas pasan sin cambios |
| ~~Ciclo de imports (diferido)~~ resuelto | `logs/fuentes.py` ↔ `logs/portal.py` | `fuentes.py` importaba `portal.py` dentro de una función solo para saber la ruta del log del portal. Esa ruta pasó a `fuentes.ruta_portal()`, que es quien sabe dónde está cada registro, y `portal.ruta()` la llama: ahora la dependencia va en un solo sentido (`portal` → `fuentes`). Las 779 pruebas pasan sin cambios |
| ~~Complejidad 15-21 (13 funciones)~~ resuelto | `Asistente.mensajes`, `componer` (Laboratorio), `paquetes` (tshark), `Criterio.admite`, `calcular` (Direcciones), `_recomendacion`… | Señales de mantenimiento, no defectos. Se refactorizaron todas en la sección 4.53: el análisis ya no encuentra ninguna |

Sin hallazgos de acoplamiento entre módulos (centros, concentración o fugas internas): los módulos solo se comunican por HTTP o por `core/`.

### 4.55 Prueba con usuarios simulados y correcciones (rama `proyecto-unificado`, 2026-12-13)

**Método.** El plugin «Agentic Beta Testers» del directorio de Anthropic (agentes con personalidades distintas que usan la app y la valoran) no estaba instalado, así que se hizo lo mismo a mano en el navegador integrado: cinco perfiles de usuario recorren la consola, cada uno con un objetivo y un comportamiento, y dan una nota y una opinión. Dos rondas: con datos de ejemplo y con el **laboratorio real en marcha** (core, gNB y un UE registrado, arrancado con `scripts/lab.sh iniciar_todo`). Ningún hallazgo se corrigió sin el visto bueno del usuario.

| Perfil | Objetivo y comportamiento | Ejemplo | Real (antes de corregir) |
|---|---|---|---|
| Laura, primeriza | Saber si todo funciona y arrancar el laboratorio | 7/10 | 6/10 |
| Marcos, operador con prisa | Bloquear el UE más peligroso solo con el teclado | 6/10 | 8/10 |
| Gremlin del caos | Romper la navegación: direcciones inventadas, ráfagas, búsquedas raras | 9/10 | 8/10 |
| Tribunal escéptico | Comprobar que las cifras cuadran y que las evidencias son reales | 6/10 | 8/10 |
| Móvil y accesibilidad | 375 px, lector de pantalla, objetivos de 24 px | 7/10 | 7/10 |

**Ronda 1 (datos de ejemplo): qué se corrigió.**

| Hallazgo | Corrección |
|---|---|
| Resumen decía «9 errores o avisos» y Logs sumaba 33 | Resumen contaba grupos de líneas repetidas; ahora cuenta líneas con el mismo `recuento` que Logs y lo dice («5 graves · 29 avisos, como en Logs») |
| En móvil la cabecera ocupaba 416 de 812 px | Ya no es fija en móvil; el título y las etiquetas de los filtros quedan solo para el lector de pantalla: 224 px. Un degradado avisa de que hay más pestañas a la derecha |
| Unas 30 pulsaciones de Tab hasta «Bloquear» | En la tabla de UEs, ↑/↓ pasan al UE vecino y `a` salta al botón de la acción recomendada; están en la ayuda `?` |
| La evidencia mostraba «No se pudo leer el contexto: Ese fichero no es un log del laboratorio…» | Con datos de ejemplo se explica que la línea es inventada; con datos reales, un 404 se explica como fichero archivado |
| `NEMOTEL_SOURCE=real` en los botones desactivados | Texto llano: «Estás viendo datos de ejemplo… arranca el portal con `scripts/arrancar.sh` (sin `--mock`)» |
| «Laboratorio: Parado» junto a «6 en la celda» | Con datos de ejemplo la cifra dice «Simulado» |
| Una dirección desconocida no avisaba | Aviso «No existe la sección…» y dirección corregida; `#SALUD` y `#/logs` valen; una subpestaña inexistente abre la primera y corrige la dirección |

**Ronda 2 (laboratorio real): qué se encontró y se corrigió.**

| Hallazgo | Causa | Corrección |
|---|---|---|
| La portada empezaba por «PRUEBAS · El gNB no responde» | Las pruebas importan la aplicación, que engancha el log del portal a `~/Logs/nemotel_portal.log`: lo que registraban las pruebas acababa en el log real (25 líneas) | `tests/conftest.py` fija `NEMOTEL_PORTAL_LOG` a un fichero temporal; la prueba del formato no propaga. Las 25 líneas se quitaron del log real (con copia) |
| Ese aviso salía con una hora de más | El log del portal se escribía en hora local y el lector toma las fechas sin zona como UTC (como las del gNB y el UE) | `portal.Formato` escribe en UTC (`converter = time.gmtime`), con prueba |
| «242 errores» con el laboratorio funcionando bien | Los logs guardan días de historia y el arranque deja errores normales (N2 reintenta hasta que el core está listo) | `GET /api/logs/eventos` acepta `desde` (filtro `Criterio._por_fecha`, con prueba); Resumen cuenta solo lo escrito desde que terminó el último arranque: «Ninguno desde el arranque de las 18:44:21». Logs sigue enseñándolo todo |
| «null» en Logs › Capturas y «undefined» con el filtro «Acciones del operador» | `Element.append` escribe `null`/`undefined` (a diferencia de `h()`) | Se descartan los hijos vacíos con `filter(Boolean)` |
| Desbordamiento a 375 px en Salud (titular crítico largo) y Capturas (buscador) | Insignia sin salto de línea; columna de la rejilla al ancho mínimo del buscador | La insignia grande salta de línea en móvil; `.lg-barra` con `minmax(0, 1fr)` y el buscador reparte sus botones |
| Números de paquete de 16 px | Sin tamaño mínimo | 24 × 24 px (WCAG 2.5.8) |
| «90 graves» frente a Crítico 18 y Grave 72 en Logs | Se sumaban sin decirlo | «graves o críticos» |
| «Último dato: 2026-12-13T17:45:06Z» | Formato técnico en UTC | Hora local; la UTC en el `title` |
| «1 UEs», «0 sospechosos», «0 bloqueados»… | Unidad sin singular; chips a cero | «1 UE», «1 normal»; solo se enseñan las cifras distintas de cero |

**Resultado con datos reales tras corregir.** La portada ya no da falsas alarmas: con el laboratorio sano solo destaca lo que de verdad pasa (la **temperatura del SoC**, entre 82 y 86 °C, a ratos crítica; ver sección 11). Las cifras cuadran entre pestañas, la evidencia abre la línea real de `ue.log` con su contexto y no hay errores de consola en ninguna vista. Lo que quedó bien sin tocar: el gremlin no consiguió romper nada (0 errores de JavaScript en ráfagas de 25 cambios de pestaña y búsquedas sobre 4.457 líneas reales).

**Verificación.** **781 pruebas** (dos nuevas: hora del log en UTC y filtro `desde`) y las de JavaScript correctas; Archify sin hallazgos en Python ni en JavaScript (las dos funciones que el atajo de teclado y la portada hicieron crecer se dividieron); textos nuevos traducidos al inglés.

### 4.56 Campaña de 50 usuarios de prueba y correcciones SOLID/WCAG (rama `proyecto-unificado`, 2026-12-14)

**Método.** Tras fusionar el Asistente (PR #16), 50 perfiles distintos (accesibilidad, técnicos RAN/core/Wireshark/seguridad/QA/rendimiento, pantallas móvil/tablet/ultraancha, inglés, novatos, gestión y escépticos del asistente) probaron la consola contra el laboratorio real (`8010`, 32 perfiles) y los datos de ejemplo (`8020`, 18 perfiles), obteniendo una nota media inicial de **6,68 / 10** y **402 hallazgos** (13 altos, 139 medios y 250 bajos).

**Principales correcciones y refactorizaciones aplicadas (SOLID, Clean Code y baja complejidad):**

| Bloque | Problema detectado | Solución aplicada |
|---|---|---|
| Núcleo y Seguridad UE | `ue.log` > 2 MB expulsaba el `c-rnti=` y la IP inicial (`IMSI desconocido / Sin IP`); `~/ARM` vs `~/arm`; evidencias con `fuente="ue"` daban 404 en Logs; `Ajustes` marcaba `ocudu_docker` crítico con el core ya activo | `core/config_lab.py` (fuente única DRY para `ue_zmq*.conf` y `gnb_zmq.yaml`); `seguridad_ue/identidad.py` recupera RNTI/IP desde cabecera inicial cacheada por inodo + SQLite; evidencias emiten `ue.ue1` (y `Logs` acepta el alias `ue`); `_fila_ocudu` pasa a aviso si `open5gs_5gc` ya está en marcha; `registros_ue.intentos` baja a complejidad 7 |
| Logs, Portal y Salud 24 h | `8010` y `8020` compartían `nemotel_portal.log`; cientos de `404 /favicon.ico`; `"null"` literal en detalle de Logs; `[I]` de telemetría marcados como error en Sesiones; `24 h` ocultaba gráficas en real y mantenía `(15 MIN)` en mock; `snapshot(24h)` recalculaba doble | `/favicon.ico` servido en `main.py`; `ruta_portal` aísla `NEMOTEL_SOURCE=mock` y `logs/collectors/mock.py` usa líneas simuladas; `core/dom.js:poner()` descarta `null`; `es_problema()` respeta `[I]`/`[D]` salvo rechazos NAS/RRC; descarga segura de sesiones (`/descargar`) y `ETag`/`304` en `/api/logs/eventos`; `Prometheus.serie` reintenta con paso fino en `24 h` y `salud/collectors/real.py` comparte el estado vivo (ISP) |
| Coherencia, Router y URL | `Resumen` mostraba «Nada que mirar» con `Salud` en Crítico y ocultaba errores del arranque (`secuencia.fin`); `#contenido` redirigía a Resumen; filtros y ventana se perdían al recargar | `Resumen` incluye alertas de `Salud` con recomendación accionable y usa `secuencia.inicio`; `#contenido` enfoca el contenido principal y `#seguridad` redirige a `#seguridad-ue`; `core/url-state.js` persiste filtros de Registros/Capturas en el hash y `store.js` guarda la ventana; `Logs` y `Resumen` aplican la ventana elegida |
| UX, Mapa, Asistente y Glosario | Política no comparaba los 3 modos y daba 403 en ejemplo sin token; `Mapa` sin `<h1>`, no interactivo y con ruta absoluta del servidor; `Asistente` mostraba `Ollama · qwen3.5:9b` sin modelo configurado y jerga técnica; sin glosario 5G | `seguridad-ue/politica.js` añade comparativa de los 3 modos y previsualización sin 403 en ejemplo; columna `Origen` en Historial; `Mapa` con `<h1>`, gNB/UE clicables hacia Salud/Seguridad UE y solo nombre de fichero; `Asistente` muestra «Sin modelo disponible», mensaje para operadores con detalle técnico plegable y feedback en «Reintentar»; `asistente/diagnostico.py:recopilar` baja de complejidad 31 a 4; glosario 5G en `?` con restauración de foco |
| Inglés (`EN`) y WCAG 2.2 AA | Bloque de inglés en 4,5/10 (Mapa, Salud/umbrales, Asistente y políticas en español); bordes de controles a 1,3:1 y ejes a 2,55:1 en claro; foco de 1,5 px; scroll horizontal a 320 px en Asistente; ultraancho sin `max-width` | `frontend/js/i18n/en.js` completado (+160 entradas cubriendo Mapa, Salud, Asistente, políticas y glosario); tema claro con `--border-ctl` ≥ 3:1 y `--text-3`/`--c-ue` ≥ 4,5:1; `:focus-visible` de 2 px; `overflow-wrap: anywhere` en `.state-msg__detail`; objetivos táctiles ≥ 36 px en móvil/tablet; diálogo de confirmación con nombre inicial; `#contenido` con `max-width: 1680px` |

**Verificación.** Batería completa en verde (**899 pruebas** incluyendo 11 pruebas de regresión en `tests/test_mejoras_beta.py`), `compileall`, `bash -n`, `eslint` sin errores de sintaxis, pruebas de idiomas y `browser-qa` verificando escritorio, móvil (375 px), tema claro e inglés sin errores de consola.

### 4.54 Subpestañas: una cosa cada vez (rama `proyecto-unificado`, 2026-12-13)

**Problema.** Tras la sección 4.53 la interfaz cumplía WCAG 2.2, pero cada pestaña seguía enseñándolo todo en una sola pantalla larga (Salud tenía unos 9 bloques; Seguridad UE mezclaba vigilar, practicar y configurar; Logs tenía 15 filtros y 5 contadores a la vista). Para quien empieza, abrumaba.

**Decisión (con el visto bueno del usuario sobre una propuesta dibujada).** Mantener las 6 pestañas principales (más pestañas también abruman) y dividir cada una en **subpestañas**, con una sola vista visible cada vez. No se quita ninguna función: cada bloque se mueve a la subpestaña donde encaja.

| Pestaña | Antes | Ahora |
|---|---|---|
| Resumen | 4 paneles con tablas | Portada: banda de estado con una frase y el siguiente paso, 4 cifras que enlazan a su subpestaña, «Qué mirar ahora» (máx. 5) y accesos rápidos |
| Salud | ~9 bloques seguidos | Estado · Laboratorio · Conexión y red (traída de Resumen) · Detalle técnico |
| Seguridad UE | 8 paneles seguidos | UEs (con el detalle del elegido) · Simulador · Historial · Ajustes; la política activa siempre visible en la cabecera y el número de UEs que vigilar junto a «UEs» |
| Logs | 3 vistas + 15 filtros a la vista | Las mismas 3 vistas como subpestañas; los filtros rápidos en un menú plegable y fuera solo el activo |
| Asistente | Chat y auditoría lado a lado | Conversación (a todo el ancho) · Auditoría |
| Mapa | — | Sin cambios |

**Cómo está hecho.**

- `frontend/js/shared/subpestanas.js`: componente común (patrón «tabs» de WAI-ARIA: ←/→, Inicio y Fin; solo la activa en el orden de tabulación), con marcas opcionales junto al título («UEs 4») y desplazamiento de la activa a la vista en pantallas estrechas. `pageHead()` (`shared/panel.js`) da a cada pestaña un título y una frase de qué se hace en ella.
- `frontend/js/main.js`: el hash admite `#<pestaña>/<subpestaña>?parámetros`. Cambiar de subpestaña **no vuelve a montar** el módulo (llama a su `irA()`): se conserva el estado, el foco y las conexiones. Funcionan los enlaces, el botón «atrás» y las evidencias que abren `#logs?fuente=…&q=…` con Logs ya abierto. `#logs?vista=sesiones` sigue valiendo.
- Los enlaces internos llevan a la subpestaña exacta («Ir al control» → `#salud/laboratorio`, «Configuración del laboratorio» → `#seguridad-ue/ajustes`…).
- **Atajos de teclado ocultos** (petición del usuario): ya no se pintan junto a cada control (`g+r` en las pestañas, «Espacio» en la pausa, «Presiona ? para atajos», «/ buscar»). Todos están en la lista que abre `?` (o el botón de ayuda), que ahora incluye también `/` y las flechas de las subpestañas; las pestañas llevan `aria-keyshortcuts`.
- 66 textos nuevos traducidos en `frontend/js/i18n/en.js`.

**Verificación.** Las 15 vistas (6 pestañas y sus subpestañas) cargan sin errores de consola, con una sola vista visible; ningún control por debajo de 24 px (salvo las casillas, cuyo objetivo es la etiqueta completa); «atrás» vuelve a la subpestaña anterior; `?` abre la ayuda; la evidencia de Logs aplica fuente y búsqueda con la pestaña ya montada; a 375 px no hay desbordamiento horizontal; en inglés se traducen las vistas nuevas. **779 pruebas** y las de JavaScript correctas; Archify: ningún hallazgo de complejidad en Python ni en JavaScript (la nueva portada se escribió con una función por cifra para no reintroducirlos).

### 4.53 Refactor de complejidad, mejora de la interfaz y README guiado (rama `proyecto-unificado`, 2026-12-13)

**Objetivo.** Aprovechar que todo está unido para (1) reducir la complejidad por cadenas de `if/else`, acercar el código a SOLID y a un estilo limpio, sin cambiar el comportamiento; (2) mejorar el aspecto y la usabilidad de la interfaz; y (3) escribir un README que guíe el uso de cada pestaña.

**Skills elegidas** (con el buscador de skills de ECC, `skill-scout`):

| Para | Skills |
|---|---|
| Refactor, SOLID y código limpio | `coding-standards`, `python-patterns`, `fastapi-patterns`, `error-handling`, `code-simplifier` y la revisión de `python-reviewer` |
| Interfaz y usabilidad | `frontend-design-direction`, `design-system` (modo auditoría) y `accessibility` (WCAG 2.2) |

**Refactor (commit `bf13522`, 20 ficheros).** Se rehicieron las 18 funciones con más ramas que señalaba el análisis de Archify (13 en Python y 5 en JavaScript). Patrones usados, siempre con el mismo resultado observable:

- **Tablas de despacho en lugar de cadenas `if/elif`:** eventos del progreso del laboratorio (`laboratorio/progreso.py`), generadores de eventos de ejemplo (`logs/collectors/mock.py`), recomendaciones de Seguridad UE (`seguridad_ue/reglas.py`) y errores de Ollama (`asistente/agente.py`).
- **Una responsabilidad por función:** `Criterio.admite` (`logs/filtros.py`) pasa a ser `all(...)` sobre un filtro pequeño por criterio; las comprobaciones de Direcciones usan las clases de datos `_Plan` y `_Visto`; `gnb_ws._bucle` se separa en conectar, escuchar y recibir; las filas del diagnóstico de `seguridad_ue/ajustes.py`, una función por grupo.
- **Frontend:** el analizador de markdown del Asistente es ahora una clase `Lector` con una lista ordenada de manejadores (`MANEJADORES`); las tablas de Seguridad UE, Logs y Salud se pintan con una función por celda o por bloque.

Resultado: el análisis de Archify pasa de 13 hallazgos de complejidad en Python y 5 en JavaScript a **ninguno** en los dos lenguajes; las **779 pruebas** y las pruebas de JavaScript pasan sin cambios; las seis pestañas se cargan sin errores de consola. Detalles que se conservaron a propósito: en `gnb_ws` la espera entre reintentos vuelve al valor inicial tras una conexión buena, y en `logs/router.py` las **capas** del filtro no se recortan de espacios (como antes; ver «Abierto» abajo).

**Interfaz (auditoría con las skills de diseño y accesibilidad).** Se midió en el navegador el contraste, el tamaño de los objetivos táctiles, la escala tipográfica y la vista a 375 px. Con el visto bueno del usuario se aplicó:

- **Escala tipográfica:** había 15 tamaños de letra distintos; ahora hay 7 fichas en `frontend/css/tokens.css` (`--fs-xs` 11 px … `--fs-2xl` 24 px) y todo el CSS las usa (109 líneas). Son 7 y no 5 porque juntar 13 y 14 px cambiaba las tablas densas. Nada queda por debajo de 11 px.
- **Accesibilidad (WCAG 2.2, 2.5.8):** los selectores segmentados (ventana, Tabla/Gráficas, modos de Seguridad UE), los enlaces de cada UE en Resumen y Seguridad UE y los botones de tipo enlace miden al menos 24 px de alto. El contraste ya cumplía: la medida inicial de 3,8:1 en los ejes de la gráfica era un error de medición (se leyó `color` en lugar del `fill` del SVG); la real es 5,13:1.
- **Cabecera en móvil (≤ 767 px):** se ocultan los atajos de teclado, los chips de laboratorio y PLMN y el «Actualizado hace…»; la pausa queda como icono (su texto sigue para el lector de pantalla). La cabecera pasa de ocupar media pantalla a 308 px y la pestaña activa se desplaza sola a la vista (respetando «reducir movimiento»).
- **Aspecto:** se propusieron cuatro estilos (NOC cálido actual, azul técnico, claro operativo y grafito de alto contraste) y el usuario eligió **mantener el actual**.
- **Sin tocar, a propósito:** el botón «Ajustes (próximamente)» y el avatar «Usuario» de la cabecera son marcadores de funciones futuras (aún no hay usuarios).

**README.** `README.md` se reescribió como guía: arranque en dos minutos con datos de ejemplo, la pantalla de un vistazo, una guía paso a paso de cada pestaña (Resumen, Salud con el control del laboratorio, Mapa, Seguridad UE con políticas, simulador e historial, Logs con registros, capturas y sesiones, y Asistente con aprobación y continuo Edge-Cloud), el paso al laboratorio real (`nemotel.env`, enlace con token, `scripts/lab.sh`), atajos, pruebas, diagramas de Archify y estructura del repositorio.

**Abierto.** En `logs/router.py` el filtro por capas no recorta espacios (`?capas=RRC, NGAP` no encuentra « NGAP»), a diferencia de los demás filtros. Se dejó igual para no cambiar el comportamiento en un refactor; corregirlo es una línea si se decide.

## 5. Cómo viaja una petición

```mermaid
sequenceDiagram
    participant N as Navegador
    participant F as FastAPI
    participant R as salud/router.py
    participant C as collectors/real.py
    participant P as Prometheus
    participant G as gNB (WebSocket)
    participant K as Core (docker exec)
    N->>F: GET /api/salud/snapshot?ventana=15m
    F->>R: prefijo /api/salud + ruta /snapshot
    R->>C: construir_todo(ventana)
    alt lectura guardada hace menos de 1 s
        C-->>R: la misma lectura
    else
        C->>P: consultas PromQL
        C->>G: última medición recibida
        C->>K: métricas del SMF (guardadas 5 s)
        C-->>R: bloques con estados calculados
    end
    R-->>F: Snapshot validado por Pydantic
    F-->>N: JSON
```

Con `NEMOTEL_SOURCE=mock` el router llama a `collectors/mock.py` en lugar de a `real.py` y el resto del recorrido es el mismo.

## 6. Estado de git

### 6.1 Estado a 2026-12-13

- **Repositorio:** `github.com/borgg16/nemotel`, con un fork `github.com/Tortri/nemotel` desde el que se abrieron los pull requests #1 a #15.
- **`main`** solo tiene la base de Salud y el **PR #1** (Seguridad UE). Los PR #2 a #15 están **cerrados sin fusionar**: su trabajo se fue encadenando de una rama a la siguiente.
- **Rama que lo reúne todo: `proyecto-unificado`** (779 pruebas), creada desde `feat/resumen` con `feat/asistente`, `feat/mapa` y `feat/salud-ips` fusionadas, más las correcciones de la verificación con ECC (sección 4.51). Todavía no se ha subido a GitHub ni llevado a `main`.
- **Ramas superadas:** `feat/logs` (PR #6, sustituido por el #11) y `pr-textos` del fork (textos de los PR, se puede borrar).
- **Integración continua:** el flujo «Pruebas» ya se ejecuta en GitHub y pasa en verde (sección 4.48).
- La copia local de `borgg16` está en la rama `proyecto-unificado`.

```mermaid
flowchart LR
    F["Tortri/nemotel<br/>(fork)"] -- "PR #1 fusionado" --> M["main"]
    F -- "PR #2 a #15<br/>cerrados" --> R["ramas feat/* en origin"]
    R --> RES["feat/resumen"]
    RES --> U["proyecto-unificado<br/>todo junto · 779 pruebas"]
    A["feat/asistente"] -- "2 commits" --> U
    MP["feat/mapa"] --> U
    IP["feat/salud-ips"] --> U
    U -. "pendiente" .-> M
```

### 6.2 Estado a 2026-12-02 (histórico)

- Repositorio local en `~/Documentos/GitHub/nemotel`, rama `main`, remoto `github.com/borgg16/nemotel`.
- Historial (todos con autor `borgg16`): estructura inicial, contrato de datos (`026c529`), modelos y datos de ejemplo, rutas, pila de monitorización (Fase 2), frontend, kit de arranque, correcciones de la Fase 2, **Fase 3** (umbrales y evaluador), **Fase 4** (datos reales), **Fase 5** (frontend con snapshot y ventanas), **Fase 6** (scripts de arranque), corrección del gNB detenido y actualizaciones del informe. Los identificadores de commit cambiaron al reescribir el historial (ver más abajo); consulta `git log --oneline`.
- **Historial reescrito:** se quitó la línea `Co-Authored-By` de todos los commits. Los commits locales y los de `origin/main` divergen hasta que se haga `git push --force-with-lease origin main`. La rama local `backup-antes-de-reescribir` guarda el historial original y no debe subirse.
- **Integración continua:** el flujo `pruebas.yml` existe, pero no se ha comprobado su primera ejecución en la pestaña «Actions».
- Árbol de trabajo limpio salvo este informe mientras se edita.

## 7. Qué datos pide la pantalla de Salud

El diseño de Stitch define qué necesita mostrar la pantalla. Esa es la lista de lo que el backend deberá proporcionar:

| Bloque de la pantalla | Datos | Fuente prevista |
|---|---|---|
| Aviso global | "14/14 subsistemas, 1 Aviso, 1 Sin datos" y su motivo | Evaluador propio (peor estado de las sondas) |
| Tarjeta gNB | RAM residente, CPU, disco `/var`, tendencia de RAM a 15 min | `process-exporter` + `node_exporter` |
| Tarjeta Core | CPU, RAM, UEs registrados, sesiones PDU | `process-exporter` + `/metrics` de Open5GS |
| Tarjeta UEs | UEs en celda, bitrate total, BLER medio, rendimiento PDSCH | WebSocket JSON del gNB |
| Tarjeta Host | CPU, RAM, temperatura SoC, enlace SFP+ | `node_exporter` |
| Inspección de proceso | PID, hilos, política RT, memoria, E/S, uptime, reinicios | `process-exporter` + lectura de `/proc` |
| Tabla de comprobaciones | 6 sondas con valor, umbrales y estado | YAML de umbrales + evaluador |
| Tabla de UEs | RNTI, IMSI, SNR, BLER, MCS, bajada/subida | WebSocket del gNB |
| Pie y cabecera | Retención de 24 h, ciclo de 1000 ms, PLMN, "Forzar sincronización" | Configuración del backend |

### 7.1 Diferencias entre el diseño y el laboratorio

El diseño parece pensado para hardware real, y el laboratorio usa radio virtual ZeroMQ sobre WSL. Qué se encontró y cómo se resolvió:

- **No existen en el laboratorio:** sincronización GPS/1PPS, sonda RRU y enlace SFP+. Quedan como «No aplica» (`aplica: false` en `umbrales.yaml`, con su motivo) y no cuentan en el estado global.
- **Sí existe:** la temperatura del SoC (sensor `hwmon`, lectura real de 62–82 °C según la carga), que el diseño daba por incierta.
- **E/S de lectura (SDR):** con ZeroMQ ese tráfico va por sockets, no por disco; se muestra «No aplica: radio virtual ZeroMQ». La E/S de escritura se muestra como «No fiable» (el log pasa por la caché de disco).
- **IMSI:** el gNB solo informa el RNTI (en decimal, 17921 = `0x4601`). El IMSI queda vacío en la tabla de UEs.
- **Versiones:** los textos de ejemplo «OAI CU/DU v2024.w12» y «Open5GS v2.7.1» se sustituyeron por los del laboratorio (OCUDU y Open5GS v2.7.6).
- **Segundo gNB (`gnb1`):** no existe; la lista de gNB se configura con `NEMOTEL_GNBS`.

> [!tip] Resuelto
> Cada sonda lleva una marca `aplica` en el YAML. Lo que no existe en el laboratorio se muestra como «No aplica». «Sin datos» se reserva para una fuente que debería responder y no lo hace.

## 8. Hoja de ruta del backend de Salud

| Fase | Qué se hace | Cómo se comprueba |
|---|---|---|
| 0 | Herramientas y esqueleto del repositorio (**hecho y probado**) | `uvicorn` arranca, `/docs` abre y `pytest` pasa |
| 1 | Contrato de datos (`schemas.py`) y fuente `mock` con los números de la captura (**hecha y probada**) | `curl` devuelve el JSON de ejemplo; el frontend puede empezar |
| 2 | Prometheus con retención de 24 h, `node_exporter` y `process-exporter` (**hecha y verificada con el laboratorio real**) | Los objetivos aparecen en verde y la consulta de CPU del gNB devuelve datos |
| 3 | `umbrales.yaml`, evaluador y pruebas (**hecha y probada**) | Pruebas de estado, «peor de» y `nodata`/`na` |
| 4 | Recolectores reales: PromQL por tarjeta, lectura de `/proc`, cliente del WebSocket del gNB con reconexión, métricas del core (**hecha y probada con el laboratorio real**) | Los valores reales sustituyen a los de ejemplo |
| 5 | Frontend con un único `snapshot`, ventanas de tiempo y «Sincronizar» (**hecha**). El WebSocket de salida **se aplazó** (basta el sondeo de 1 s) | El frontend se actualiza cada segundo, se puede pausar y cambia de ventana |
| 6 | Scripts de arranque y parada (**hecha**). El contenedor del backend y CORS **se aplazaron**: el backend corre en el equipo porque lee `/proc` y usa Docker, y la interfaz se sirve desde el mismo origen | Todo levanta con `scripts/arrancar.sh` |

> [!note] Fuera de plan
> Quedan como mejoras futuras: el empuje por WebSocket (`WS /api/salud/stream`), el backend en contenedor y una ruta de histórico propia (`/series`; hoy la tendencia viaja dentro de `overview` y `snapshot`).

### 8.1 Forma de cada valor (contrato previsto)

```json
{
  "value": 91.0,
  "unit": "%",
  "state": "warning",
  "thresholds": { "warn": 80, "crit": 90 },
  "ts": "2026-12-01T21:46:00Z",
  "source": "process-exporter"
}
```

Estados posibles: `ok`, `warning`, `serious`, `critical`, `nodata` y `na`. Si un dato supera su tiempo máximo sin actualizarse, el backend lo pasa a `nodata` aunque el último valor fuera bueno.

### 8.2 Rutas

- `GET /api/salud/meta`: nodo, PLMN, lista de gNB e intervalo de telemetría.
- `GET /api/salud/overview?ventana=`: aviso global y las cuatro tarjetas.
- `GET /api/salud/process/{nombre}`: inspección de un proceso (con la fuente real solo existe el del gNB; otro nombre responde 404).
- `GET /api/salud/ues`: tabla de UEs.
- `GET /api/salud/comprobaciones`: tabla de las sondas de salud.
- `GET /api/salud/snapshot?ventana=`: todo lo anterior en una sola lectura, con `errors` por bloque.
- `POST /api/salud/sync`: el botón «Sincronizar»; descarta lo guardado y relee el core.
- *No implementadas (aplazadas):* `GET /api/salud/series` y `WS /api/salud/stream`.

### 8.3 Desglose de la Fase 1

- [x] **1.1** Estados y modelo de una métrica (`Estado`, `Umbrales`, `Metrica`).
- [x] **1.2** Modelos de cada bloque de la pantalla: tarjetas (gNB, Core, UEs, Host), inspección de proceso, tabla de comprobaciones y tabla de UEs.
- [x] **1.3** Fuente de datos de ejemplo (`mock`) con los números de la captura.
- [x] **1.4** Rutas `overview`, `process`, `ues` y `comprobaciones`.
- [x] **1.5** Pruebas que fijan el contrato de cada ruta (`test_salud_rutas.py`).

> [!tip] Mejora posible
> Guardar una copia de `/openapi.json` y comparar en una prueba, para detectar cambios accidentales del contrato antes de que rompan el frontend.

### 8.4 Desglose de la Fase 2

- [x] **2.1** Fichero de Docker Compose con Prometheus, `node_exporter` y `process-exporter`.
- [x] **2.2** Configuración de Prometheus (cada 5 s, retención de 24 h).
- [x] **2.3** Configuración de `process-exporter` con `gnb`, `srsue`, el core (el padre `5gc` y un grupo por función de red) y `mongod`. Corregida el 2026-12-02: ver el aviso de la sección 4.17.
- [x] **2.4** Script de verificación, probado con un Prometheus simulado.
- [x] **2.5** Comprobar los nombres reales de proceso en el equipo del laboratorio: `gnb`, `srsue`, `5gc`, `mongod` y las 11 funciones `open5gs-*d` (sección 4.26).
- [x] **2.6** Arrancar la pila con el laboratorio en marcha y ejecutar el script: infraestructura correcta, código de salida 0.
- [x] **2.7** Probar las consultas de la tabla de la sección 4.17 contra Prometheus con datos reales: 12 de 13 funcionaron a la primera; la del porcentaje de RAM se corrigió con `on()`.

### 8.5 Desglose del frontend de Salud

- [x] Estructura, tokens del diseño y temas oscuro/claro.
- [x] Cabecera de tres filas, pestañas, filtros, barra lateral, atajos de teclado y avisos.
- [x] Pantalla de Salud: aviso global, cuatro tarjetas, inspección de proceso, comprobaciones, UEs (tabla y gráficas) y pie.
- [x] Estados: carga, pausa, reconexión, sin conexión, fallo parcial, datos de ejemplo.
- [x] Pestañas Logs, Seguridad UE y Asistente como vistas «en desarrollo» (hoy ya son módulos completos).
- [x] Ventanas de tiempo (En vivo, 15 min, 1 h, 24 h): activas y conectadas al `snapshot` (Fase 5).
- [x] Datos reales en lugar de los de ejemplo (Fase 4); el chip «Datos de ejemplo» solo aparece con la fuente `mock`.
- [x] «Sincronizar» llama a `POST /api/salud/sync` y avisa si falla (Fase 5).
- [ ] WebSocket en lugar de sondeo (aplazado).
- [x] Revisar el aspecto por debajo de 1024 px y en móvil: cabecera compacta y pestaña activa visible a 375 px (sección 4.53).
- [ ] Auditoría de accesibilidad con teclado y lector de pantalla.
- [ ] Comparar con las capturas del diseño y ajustar diferencias.
- [ ] «Ajustes» y el avatar son marcadores sin función (aún no hay usuarios).
- [ ] Probar la tabla de UEs con tráfico real (SNR, BLER y bitrate con valores).

### 8.6 Desglose del kit de arranque para módulos

- [x] Plantilla de módulo del backend, con su `README.md` y sus pruebas.
- [x] Plantilla de módulo del frontend.
- [x] `Estado` movido al núcleo (`core/estado.py`) para que lo compartan todos los módulos.
- [x] `main.py` ignora las carpetas que empiezan por `_`.
- [x] Estilos por módulo (`styles` y `core/styles.js`), sin editar `index.html`.
- [x] Guía `docs/MODULOS.md` de 13 secciones.
- [x] `.github/CODEOWNERS` con las zonas compartidas y marcadores para los módulos.
- [x] Integración continua: `.github/workflows/pruebas.yml`.
- [x] Plantilla de pull request.
- [x] Marcador de dependencias por módulo en `requirements.txt`.
- [x] Pruebas del kit (16 nuevas) y prueba de copia de la plantilla.
- [x] Commit del frontend y del kit; subidos a GitHub.
- [ ] Subir el historial reescrito (`git push --force-with-lease origin main`).
- [ ] Activar la protección de `main` en GitHub.
- [ ] Rellenar los responsables de cada módulo en `CODEOWNERS`.
- [ ] Primera ejecución real del flujo de pruebas en GitHub y, entonces, hacerlo obligatorio.
- [x] Scripts de arranque y parada (`scripts/`).
- [ ] Acordar el servicio compartido de acciones (propuesta en la sección 10 de la guía).
- [ ] Resolver las preguntas abiertas de cada módulo (sección 11 de la guía).
- [ ] Que un compañero real siga la guía y señale lo que falte.

### 8.7 Catálogo completo de la API (2026-12-13)

Rutas sacadas del código de `proyecto-unificado`. Todas cuelgan de `/api/<módulo>`. Las marcadas con 🔒 llaman a `proteger()` (origen y `Host` locales, cabecera `X-Nemotel` y token de acciones), comprobado en cada `router.py`. Todo el módulo Logs exige además un `Host` local (`_solo_local`), porque los registros contienen IMSI e IPs.

| Módulo | Método y ruta | Para qué |
|---|---|---|
| núcleo | `GET /api/health` | ¿Está vivo el servidor? |
| salud | `GET /meta` | Nodo, PLMN, gNB, intervalo y versión |
| salud | `GET /overview?ventana=` | Aviso global y las cuatro tarjetas |
| salud | `GET /process/{nombre}` | Inspección de un proceso (solo `gnb` con datos reales) |
| salud | `GET /ues`, `GET /comprobaciones` | Tabla de UEs y tabla de sondas |
| salud | `GET /snapshot?ventana=` | Todo lo anterior en una lectura, con `errors` por bloque |
| salud | `POST /sync` | Releer las fuentes («Sincronizar») |
| laboratorio | `GET /estado` | Core, gNB, N2, cada UE y la acción en curso |
| laboratorio | `GET /secuencias` | Últimas secuencias de arranque con tiempos y evidencias |
| laboratorio | `POST /acciones/{accion}?ue=` 🔒 | Abre la terminal con `lab.sh` (pide la contraseña de `sudo`) |
| logs | `GET /fuentes`, `GET /filtros` | Registros y capturas disponibles; filtros rápidos |
| logs | `GET /eventos` | Eventos filtrados y agrupados |
| logs | `GET /paquetes`, `GET /paquetes/{captura}/{numero}` | Paquetes con `tshark` y árbol de protocolos |
| logs | `GET /sesiones`, `GET /sesiones/{sesion}/{fichero}` | Sesiones guardadas en `Logs/old/` |
| logs | `GET /fragmento` | Trozo de un fichero del laboratorio alrededor de una línea (evidencias) |
| seguridad_ue | `GET /panorama`, `GET /ues/{ue_id}`, `GET /reglas` | Clasificación de los UEs, detalle con evidencias y reglas |
| seguridad_ue | `GET /modo`, `POST /modo` 🔒 | Política: solo avisar, semiautomática o automática |
| seguridad_ue | `GET /historial`, `GET /configuracion`, `GET /control` | Historial, configuración del laboratorio y estado (solo lectura) |
| seguridad_ue | `POST /simulador`, `POST /simulador/parar` 🔒 | Simulador de ataques con iperf3 |
| seguridad_ue | `POST /acciones/{accion}?forzar=` 🔒 | Limitar, bloquear o liberar el UE |
| asistente | `GET /estado`, `GET /herramientas` | Ollama, modelo, niveles Edge-Cloud y herramientas |
| asistente | `POST /chat` | Pregunta con respuesta en streaming |
| asistente | `GET /hilos/{id}` | Historial de una conversación (con sus tarjetas) |
| asistente | `POST /hilos/{id}/aprobar`, `/rechazar` 🔒 | Decisión del operador sobre una propuesta |
| asistente | `GET /propuestas` | Auditoría de propuestas |
| resumen | `GET /direcciones` | Plan de direcciones e interfaces |
| mapa | `GET /escenario`, `GET /posicion?t=` (t validado: 0 a año 9999, sin nan ni inf) | Plano y posición simulada del UE |

> [!success] Corregido el 2026-12-13: `POST /api/seguridad_ue/modo` ya está protegido
> Cambiar la política de mitigación no llamaba a `proteger()`. Como el modo va en la URL y la petición no lleva cuerpo, era un POST «simple» que cualquier web abierta en el navegador podía enviar para pasar a «solo avisar» y apagar las mitigaciones. Ahora llama a `proteger(request)` como `/simulador` y `/acciones`, la pantalla lo envía con `postAccion()` (cabecera y token) y hay prueba de que sin ellos responde 403 (sección 4.51).

## 9. Pasos

> [!note] Estado
> Los pasos 1 a 3 están hechos. Salud está completo (fases 0 a 6, secciones 4.28 y 8). Para trabajar hoy basta el paso 1 y el paso 5.

### Paso 1 · Arrancar y probar lo que hay

```bash
cd ~/Documentos/GitHub/nemotel/backend && python3 -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
pip install -r requirements.txt
```

```bash
pytest
```

Debe indicar que pasan todas las pruebas (779 en `proyecto-unificado` a 2026-12-13; 273 cuando se escribió este paso). Después, el servidor:

```bash
uvicorn app.main:app --reload
```

Abrir `http://127.0.0.1:8000/docs`: aparece la documentación automática de la API y se puede probar `/api/salud/meta` con un botón.

### Paso 2 · Ver la configuración en acción

Parar el servidor con `Ctrl+C` y arrancarlo cambiando un ajuste:

```bash
NEMOTEL_GNBS=gnb0,gnb1 uvicorn app.main:app --reload
```

Comprobar en `/api/salud/meta` que `gnbs` tiene ahora dos valores.

### Paso 3 · Subir a GitHub

1. Crear en GitHub un repositorio `nemotel`, preferiblemente privado y **sin** README, `.gitignore` ni licencia.
2. Conectarlo y subir (sustituir la URL):

```bash
git remote add origin https://github.com/TU_USUARIO/nemotel.git
```

```bash
git push -u origin main
```

### Paso 4 · El contrato de datos (hecho)

`schemas.py` define cómo es una métrica (valor, unidad, estado, umbrales, marca de tiempo) y los estados posibles. Va primero porque, una vez fijada la forma de los datos, el frontend y el backend se pueden construir en paralelo, y el frontend puede usar datos de ejemplo sin esperar al laboratorio.

### Paso 5 · Arrancar con datos reales

Con el laboratorio en marcha (core con Docker; gNB y UE con `arm-lab`, que piden `sudo`), desde la raíz del repositorio:

```bash
scripts/arrancar.sh
```

Levanta la pila de monitorización y la API; abre `http://localhost:8000/`. Si el puerto 8000 está ocupado, usa `NEMOTEL_PORT=8010 scripts/arrancar.sh`. Para datos de ejemplo sin laboratorio: `scripts/arrancar.sh --mock`. Para parar la pila: `scripts/parar.sh`.

> [!warning] Si la pantalla dice «gNB detenido» con el gNB en marcha, o casi todo sale «sin datos»
> Ambos casos están resueltos en la configuración (sección 4.29). Si aparecen con una pila arrancada antes del arreglo, recréala: `docker compose -f deploy/compose.monitoring.yml up -d`. La fila «Métricas del sistema (Prometheus)» de la tabla de comprobaciones indica si Prometheus no responde o no tiene muestras recientes.


## 10. Glosario

| Término | Significado |
|---|---|
| **Backend** | El servidor: recoge datos, calcula estados y los ofrece por una API |
| **API / endpoint** | Conjunto de direcciones web a las que se pide información; cada una es un endpoint |
| **FastAPI** | Framework de Python para crear APIs |
| **uvicorn** | Servidor que ejecuta una aplicación FastAPI |
| **Router** | Grupo de rutas de un módulo, que se monta bajo un prefijo |
| **Pydantic** | Librería que define la forma de los datos y los valida |
| **Entorno virtual (`venv`)** | Carpeta aislada con las librerías del proyecto |
| **pytest** | Herramienta para ejecutar pruebas automáticas |
| **Prometheus** | Base de datos de series temporales que guarda métricas a lo largo del tiempo |
| **Exporter** | Programa que expone métricas de un sistema para que Prometheus las recoja |
| **PromQL** | Lenguaje de consulta de Prometheus |
| **WebSocket** | Conexión abierta que permite enviar datos en directo sin volver a preguntar |
| **PLMN** | Identificador de la red móvil (aquí `00101`) |
| **RNTI** | Identificador temporal de un UE dentro de una celda |
| **BLER / SNR / MCS** | Tasa de error de bloques / relación señal-ruido / esquema de modulación y codificación |
| **IMSI** | Identidad permanente del abonado; el gNB no la informa, sale de la configuración del UE |
| **N2 / N3 / N6** | Interfaces del 5G: control gNB–AMF (NGAP sobre SCTP 38412) / datos gNB–UPF (GTP-U 2152/UDP) / UPF–Internet |
| **PUSCH / PUCCH** | Canal de datos / de control de subida; con ZMQ el SNR útil sale del PUSCH |
| **ZMQ (ZeroMQ)** | Radio simulada por sockets entre el gNB y el UE; es punto a punto |
| **`netns`** | Espacio de nombres de red de Linux; cada UE tiene el suyo (`ue1`, `ue2`…) |
| **PCAP / `tshark`** | Fichero de captura de paquetes / Wireshark en línea de órdenes |
| **Evidencia** | La línea de log, la muestra de métricas o la orden que respalda un dato de la aplicación |
| **Token de acciones** | Secreto que la interfaz envía en cada acción con efecto (riesgo R7) |
| **LangGraph / Ollama** | Librería para agentes con grafo de pasos / servidor de modelos de lenguaje locales |
| **Continuo Edge-Cloud** | Tres niveles de modelo (Cloud, Fog y Edge) con relevo automático si uno cae |

## 11. Puntos abiertos

### Hecho

- [x] Entorno, `pytest` y `/docs` verificados; 245 pruebas pasaban entonces (779 en `proyecto-unificado` a 2026-12-13).
- [x] Repositorio en GitHub y todas las fases de Salud (0 a 6) con su commit.
- [x] Averiguado que el gNB solo informa el RNTI (en decimal), no el IMSI (sección 4.27).
- [x] Open5GS publica métricas en el SMF y el PCF, solo dentro del contenedor; se leen con `docker exec` (sección 4.27).
- [x] Capturados mensajes reales del gNB, guardados en `backend/tests/fixtures/gnb_ws_muestra.json`.
- [x] Sondas inexistentes en el laboratorio: marca `aplica: false` en `umbrales.yaml` y «No aplica» en pantalla.
- [x] Valor centinela `-99.9` del SNR: se interpreta como «sin medida» (`null`), nunca como SNR.
- [x] Umbrales: regla `>=` para sentido alto y `<=` para sentido bajo (SNR), fijada en la Fase 3.
- [x] «CPU %» del gNB y del core: porcentaje de toda la máquina (con los núcleos equivalentes como nota).
- [x] «RAM residente %»: porcentaje de la RAM del equipo.
- [x] Cifras del core (UEs registrados, sesiones PDU): métricas del SMF; con 0 UEs el SMF no publica sesiones y se interpreta como 0.
- [x] Nombres reales de proceso y pila de monitorización verificadas con el laboratorio (sección 4.26).
- [x] Ajustes validados al crear `Settings` (un valor de fuente erróneo falla con un mensaje claro).
- [x] Un gNB detenido muestra RAM y CPU como «sin datos», no como «0,0 correcto».
- [x] Ventanas de tiempo, sincronización y datos reales en el frontend (Fase 5).
- [x] Scripts de arranque y parada (Fase 6).
- [x] El titular del aviso global nombra el indicador culpable cuando el problema está en una tarjeta (p. ej. «Servidor host: Temp. SoC a 93,4 °C»).

### Pendiente: GitHub y equipo

- [ ] Subir el historial reescrito: `git push --force-with-lease origin main`. Quien ya haya clonado: `git fetch && git reset --hard origin/main`.
- [ ] Borrar la rama local `backup-antes-de-reescribir` cuando ya no haga falta (no se debe subir).
- [ ] Activar la protección de `main` en GitHub (Settings → Branches): pull request, una aprobación, revisión de los propietarios del código y la comprobación `pytest`.
- [ ] Rellenar `.github/CODEOWNERS` con el usuario de GitHub de cada responsable de módulo.
- [x] Proteger `POST /api/seguridad_ue/modo` con `proteger()` (hecho el 2026-12-13, sección 4.51).
- [ ] Exigir el flujo «Pruebas» en la protección de `main`. Ya se ha ejecutado en GitHub y pasa en verde (sección 4.48).
- [ ] Repartir las pestañas: responsable de Logs, Seguridad UE y Asistente (tabla de `docs/MODULOS.md`).
- [ ] Acordar el servicio compartido de acciones (`docs/MODULOS.md`, sección 10) antes de que Seguridad UE y Asistente ejecuten acciones con efecto real.
- [ ] Resolver las preguntas abiertas de cada módulo (`docs/MODULOS.md`, sección 11): origen de los logs, datos de tráfico por UE para el modelo, cómo se bloquea un UE y qué puede tocar el agente.
- [ ] Que un compañero real siga la guía y señale lo que falte.
- [ ] Decidir si `requirements.txt` se separa por módulo si los conflictos resultan molestos.
- [ ] Decidir si hay que declarar el uso de herramientas de IA en la memoria o ante el tutor, según la normativa de la universidad.

### Pendiente: Salud

- [x] Tabla de UEs con tráfico (ping): SNR, BLER, MCS y bitrate con valores reales (sección 4.30).
- [ ] Probar con tráfico sostenido (`arm-test iperf`, necesita `sudo`) y comprobar bitrate y BLER con carga.
- [x] Umbral del SNR calibrado para ZeroMQ: aviso por debajo de 1 dB y crítico por debajo de −2 dB (sección 4.31).
- [x] El tráfico pequeño se ve en kb/s y la interfaz ya no se queda con código antiguo en la caché del navegador (sección 4.31).
- [x] Gráfica «Bajada total» de la tarjeta UEs: picos conservados, escala desde 0 y resumen con el pico (sección 4.32).
- [x] Chip «Datos de ejemplo» visible con datos reales: corregido en CSS (sección 4.32).
- [x] Tarjeta gNB e inspección del proceso contrastadas con el sistema; corregidos el disco, los reinicios y el uptime con el gNB parado (sección 4.33).
- [ ] Distinguir caídas de paradas manuales en los reinicios (p. ej. leyendo el código de salida o el log del gNB).
- [ ] Revisar con el navegador (no solo con el atributo) que los elementos ocultos lo están de verdad, como parte de las comprobaciones visuales.
- [x] Diagrama de arquitectura del proyecto completo y análisis de código con Archify en `architecture/` (sección 4.34).
- [x] Fusionar `salud`, `main` y `feat/asistente` en una rama: hecho en `logs` y `feat/resumen` (falta llevarlo a `main`; ver «Pendiente: integración de ramas»).
- [ ] Sacar a `core/` lo que comparten los módulos: los esquemas que importa el Asistente de Seguridad UE. **El cliente del WebSocket del gNB ya está en `core/gnb_ws.py`** (sección 4.47).
- [x] Reducir la complejidad de las funciones más señaladas por el análisis (sección 4.35): de 12 hallazgos a 4 informativos.
- [ ] Reducir los 4 hallazgos que quedan (`_recomendacion`, `explicar_error`, `revisar_accion_ue`, `intentos`), si compensa.
- [x] Verificación de Salud tras el refactor (sección 4.36); corregidos el reloj de Prometheus (ventana de 2 h) y el uptime del gNB.
- [ ] Verificar la tabla de UEs con el UE registrado y con tráfico: hay que reiniciar el UE con `sudo` (arrancó antes que el gNB).
- [ ] Corregir la hora al arrancar: probable reloj de hardware en hora local por el arranque dual con Windows (`timedatectl set-local-rtc 1` o `RealTimeIsUniversal` en Windows).
- [x] Botón de arrancar, parar y reiniciar el core, el gNB, el UE o todo, con contraseña de `sudo` en una terminal (sección 4.38).
- [x] El control admite varios srsUE: una fila por UE y «Todos los UEs», sin parar a los demás (sección 4.39).
- [ ] **Comprobar la radio para varios UEs**: ZMQ es punto a punto; hace falta el broker de GNU Radio (no instalado) o alternativa. Dar de alta cada IMSI en el core y darle a cada UE su `netns` y sus puertos.
- [ ] Que Seguridad UE (limitar y bloquear) actúe sobre cualquier UE, no solo el del laboratorio.
- [ ] **Probar el control en el laboratorio real**: pulsar cada acción con tu contraseña y comprobar que `gnb` y `srsue` funcionan dentro de `tmux` de root (sección 4.38, «Lo que NO se ha probado»).
- [x] Unificar el panel de control de Seguridad UE (API como root) con el nuevo módulo `laboratorio`, y que el Asistente use el nuevo (sección 4.45, en `feat/resumen`).
- [ ] Que la evaluación global de Salud distinga una parada voluntaria («parado por el operador») de una caída.
- [ ] Roles de operación (lectura, operador, administrador) si hay varios usuarios; hoy la puerta es la contraseña de `sudo`.
- [x] Regenerar los diagramas de `architecture/` para incluir el módulo `laboratorio` (y Logs, sección 4.40.13).
- [ ] Averiguar si `gnb` necesita root de verdad o bastan capacidades (`setcap`).
- [ ] Cambiar los tiempos fijos de `arm-lab` (12 s y 20 s) por una espera real al `NG Setup`, o usar el control de la app.
- [ ] Subir las ramas `main`, `feat/asistente` y `salud` con sus commits nuevos (están solo en local) y decidir cómo se integran.
- [ ] Regenerar los diagramas de `architecture/` si se quiere que las líneas citadas sigan el código actual (apuntan al commit anterior al refactor).
- [ ] Decidir qué usar del repositorio `github.com/affaan-m/ECC` que ha pasado el usuario. Primera lectura (solo la página, sin clonar ni ejecutar nada): es un sistema para optimizar asistentes de programación con IA (Claude Code, Codex, Cursor…): habilidades, comandos, reglas, ganchos (`hooks`), configuraciones de MCP y un instalador (`install.sh`). Es muy grande (más de 5.000 commits, 120 ramas). Su instalación modifica la configuración del asistente y añade ganchos que ejecutan órdenes, así que conviene revisar los componentes concretos que interesen (revisión de código, pruebas, seguridad) y probarlos antes en una carpeta aparte; no es una herramienta de pruebas para el código Python de la app.
- [x] Vistas de detalle por módulo (Salud, Seguridad UE y Asistente) enlazadas desde la vista general (sección 4.34).
- [ ] Dibujar por dentro el frontend y el despliegue (Docker, scripts, CI), que no están en los diagramas.
- [x] Falso «gNB detenido»: `process-exporter` no reclasificaba procesos que hacen `exec` (arm-lab, tmux, entrada del contenedor). Resuelto con `--recheck` (sección 4.29).
- [x] Casi todo «sin datos» tras arrancar el equipo: el reloj saltó hacia atrás y Prometheus descartaba las muestras nuevas. Resuelto con `out_of_order_time_window: 30m` y una fila que lo detecta (sección 4.29).
- [ ] Averiguar por qué el reloj del equipo arranca unos 11 minutos adelantado antes de sincronizar con NTP (posible desfase del reloj de la placa, RTC). Si el salto supera 30 min, Prometheus volverá a quedarse ciego hasta que el reloj lo alcance.
- [ ] Temperatura del SoC entre 92 y 95 °C con el laboratorio en marcha (umbral crítico 85 °C): revisar refrigeración, carga o el umbral.
  El 2026-12-13, con el laboratorio en marcha, osciló entre 77 y 86 °C y pasó a crítico a ratos (sección 4.55): con la portada ya sin falsas alarmas, es lo único que destaca.
- [ ] Decidir de dónde sale el IMSI de cada UE (el gNB no lo informa): otra fuente del core o mostrar solo el RNTI.
- [ ] Revisar las «E/S de escritura» del gNB (hoy «No fiable»): usar otra fuente, por ejemplo el tamaño del fichero de log.
- [ ] Decidir qué funciones de red del core se muestran en su tarjeta (CPU y RAM de AMF, SMF, UPF…).
- [ ] Redefinir los umbrales tras observar el sistema sano con carga; la temperatura del SoC ya dio avisos reales (78–82 °C frente a 75 °C).
- [ ] Empuje por WebSocket y backend en contenedor (aplazados; ver sección 8).
- [ ] Ruta de histórico propia (`/series`) si las gráficas la necesitan.
- [ ] Decidir si la URL de Grafana (`frontend/js/config.js`) debe venir de `/api/salud/meta`.

### Pendiente: integración de ramas (revisión del 2026-12-13)

- [x] Fusionar en una rama los dos últimos commits de `feat/asistente` (tarjeta de estado y continuo Edge-Cloud) con `feat/resumen`: hecho en `proyecto-unificado`.
- [x] Fusionar `feat/mapa` (T23, T35) y `feat/salud-ips` (T21): hecho en `proyecto-unificado`.
- [ ] Subir `proyecto-unificado` a GitHub, revisarla en un pull request y llevarla a `main` (hoy solo tiene el PR #1) y borrar las ramas superadas (`feat/logs` y `pr-textos` del fork).
- [ ] Validar el laboratorio en la VM (T32).

### Pendiente: hallazgos de la verificación con ECC (2026-12-13)

Sin corregir a propósito (parte de demostración o decisión pendiente del equipo); detalle en la sección 4.51:

- [ ] **Protección contra DNS rebinding en las lecturas** (decidido dejarlo como pendiente). Las acciones con efecto ya exigen el token y Logs comprueba el `Host`, pero las rutas de lectura (Salud, Seguridad UE, Resumen) y el chat del Asistente no validan la cabecera `Host`. Una web maliciosa podría leer el estado del laboratorio si el operador la abre mientras NEMOTEL está en marcha; no podría ejecutar acciones. Mejora propuesta: un middleware global que solo acepte `127.0.0.1`, `localhost` y `::1`. Se deja fuera del alcance por ser una demo en un equipo de laboratorio.
- [ ] **Seguridad UE lee `/tmp/ue.log` por defecto** (es donde escribe srsue si `ue_zmq.conf` no fija otro): otro usuario del equipo podría crear evidencias falsas. Fijar el log en la carpeta del laboratorio.
- [ ] **`shell=True` en `seguridad_ue/acciones.py`:** ningún valor viene de la petición, pero `NEMOTEL_UE_NETNS` no se valida; pasar a listas de argumentos.
- [ ] **Token como root:** crear el fichero con `O_NOFOLLOW | O_EXCL` y `fchmod`/`fchown`.
- [ ] **`POST /api/salud/sync` sin `proteger()`** (solo carga) y rotación de sesiones de `lab.sh` con `find -print0`.
- [ ] **Continuo Edge-Cloud:** si un nivel falla a mitad de respuesta, se repite en el siguiente y se pegan los dos textos (el README dice que no se repite).
- [ ] **Asistente con varios UEs:** `controlar_laboratorio` no lleva `ue`; con dos UEs falla después de aprobar.
- [ ] **Auditoría SQLite:** un error (`database is locked`) la apaga hasta reiniciar.
- [ ] **Accesibilidad pendiente:** marcador textual de la línea del evento en el visor de evidencias, detalle de las direcciones solo en `title`, secuencia del laboratorio que se repinta (foco) y bienvenida del Asistente sin traducir.
- [ ] **Filtro por capas de Logs:** no recorta espacios (`?capas=RRC, NGAP`), a diferencia de los demás filtros; se conservó en el refactor (sección 4.53).
- [ ] **Tipado:** 92 avisos de `mypy` (sin fallos reales comprobados).

### Pendiente: frontend y diseño

- [x] Revisar el aspecto por debajo de 1024 px y en móvil: cabecera compacta y pestaña activa visible a 375 px (sección 4.53).
- [ ] Auditoría de accesibilidad con teclado y lector de pantalla; contrastar con una herramienta los dos ajustes de contraste respecto al diseño.
- [ ] Comparar con las capturas del diseño y ajustar diferencias; revisar tipografías (Inter y JetBrains Mono necesitan internet).
- [ ] Decidir qué hacer con «Ajustes» y el avatar, que hoy no tienen función.
- [ ] Decidir si se instala Node.js para añadir más adelante Vite, TypeScript o pruebas de JavaScript.
- [ ] Republicar la demo si cambia la interfaz: la copia publicada es anterior a las fases 3 a 6 y usa datos de ejemplo.

### Pendiente: mantenimiento

- [ ] La pila de monitorización queda arrancada en esta máquina (contenedores `nemotel-monitoring-*`, puertos 9091, 9100 y 9256). Para pararla: `scripts/parar.sh`.
- [ ] Revisar el aviso de obsolescencia de `httpx` en las pruebas (`StarletteDeprecationWarning`) si pasa a ser un error en una futura versión.
- [ ] Guardar una copia de `/openapi.json` y compararla en una prueba, para detectar cambios accidentales del contrato.

## 12. Notas para la memoria

- La decisión de **contrato primero** permite trabajar en equipo y probar sin el laboratorio.
- El **descubrimiento automático de módulos** reduce los conflictos de git entre compañeros.
- Calcular el **estado en el servidor** da una sola fuente de verdad y permite probar las reglas con pruebas automáticas.
- **"Sin datos" distinto de "Correcto"**: un monitor que se vuelve verde cuando deja de recibir datos es peor que uno que se pone en rojo.
- Se parte del stack oficial de srsRAN/OCUDU (Telegraf, InfluxDB y Grafana) ya funcionando en el laboratorio y se integra en una arquitectura unificada con Prometheus. Grafana se mantiene como herramienta de análisis técnico profundo.

## 13. Módulo Seguridad UE

> [!abstract] Resumen
> Seguridad UE detecta UEs con comportamiento anómalo, explica por qué se marcaron y propone una acción. Reúne además el control del laboratorio (arranque y parada con la secuencia de Edison, «Levantar todo» y «Detener todo»), la secuencia de arranque con el tiempo de cada paso, el simulador de ataques y el historial de conexiones del UE. Cubre las tareas T12, T15, T16 y T24 del plan, y con el resto de pestañas, T23, T25 y la parte de T36 del token.

### 13.1 Fuentes de datos

- **Tráfico por UE:** el WebSocket de métricas del gNB (`172.19.1.1:8001`), el mismo que usa Grafana: caudal de subida y bajada de cada UE por su C-RNTI.
- **Intentos de registro:** `ue.log` de srsue, con los patrones del portal de Edison: petición de registro, acceso aleatorio, conexión RRC, sesión PDU y fallos (Registration Reject, Authentication Reject, celda no encontrada, establecimiento incompleto). Las marcas de tiempo de `ue.log` están en UTC: el formateador de texto de srslog (srsRAN 4G) usa `gmtime`.
- **Identidad del UE del laboratorio:** su C-RNTI en `ue.log`; el IMSI y el DNN salen de `ue_zmq.conf`.
- **Sesiones guardadas:** al detener el laboratorio se guardan los logs comprimidos en `Logs/old/<fecha_hora>/`; sus registros pasan al historial aunque NEMOTEL no estuviera abierto.

### 13.2 Detección por reglas

Tres reglas suman puntos de riesgo de 0 a 100:

| Regla | Aviso | Alto |
|---|---|---|
| Exceso de subida (frente al percentil 95 del historial del propio UE, mínimo 2 Mb/s) | 3 veces la base: 35 puntos | 6 veces: 60 puntos |
| Tormenta de señalización (registros por minuto) | 5: 25 puntos | 10: 40 puntos |
| Fallos de registro (por minuto) | 3: 30 puntos | 6: 50 puntos |

Con menos de 25 puntos el UE es normal; de 25 a 49, en observación; de 50 a 74, sospechoso (se recomienda limitar); desde 75, crítico (se recomienda bloquear). Cada marca lleva su explicación, y el operador elige la política: solo avisar, semiautomática o automática.

### 13.3 Control del laboratorio

> [!info] Actualización (PR #13, sección 4.45)
> Lo que describe esta sección y la 13.4 se trasladó después al módulo **Laboratorio** y a `scripts/lab.sh`: Seguridad UE ya no arranca ni para nada y su `GET /control` es de solo lectura. Limitar, bloquear, liberar y el simulador siguen en Seguridad UE.

Con ZeroMQ el UE solo se registra contra un gNB recién arrancado, así que «Iniciar UE» sigue la secuencia de Edison: para el UE y el gNB, arranca el gNB, espera a «gNB started» y a la asociación N2 con el AMF (SCTP 38412), prepara la ruta del equipo a los UEs y el espacio de nombres `ue1`, arranca el UE, espera su IP y crea su ruta por defecto hacia `10.45.1.1` (el túnel), y comprueba el túnel con un ping al core.

- **Levantar todo (T15):** inicia el core si está parado, la red de métricas de Grafana si el gNB la usa, la secuencia anterior, reinicia Telegraf (no se reconecta solo a un gNB nuevo) y pone el NAT para que el UE salga a Internet. Lo que ya estaba en marcha no se toca.
- **Detener todo:** para el simulador, el UE y el gNB, guarda los logs de la sesión y quita el NAT. El core sigue en marcha, como supone el plan. «Detener todo y el core» además para el core y Grafana y quita la ruta y el espacio de nombres, como `lab.sh stop`.
- **`lab.sh`:** lo mismo desde la terminal (`start`, `core`, `stop`, `status`, `config`), con las mismas variables que el portal.

### 13.4 Secuencia de arranque con tiempos (T24)

Cada arranque apunta sus pasos con marca de tiempo: parar lo anterior, lanzar el gNB, «gNB started», N2, ruta y espacio de nombres, lanzar el UE, IP del UE, túnel y ping. La pantalla la muestra como una lista con el estado, la duración de cada paso, cuándo terminó desde el inicio y el tiempo total; se ve en vivo y la última se conserva hasta el siguiente intento, también tras reiniciar el backend (se guarda en el historial). Si un paso falla, queda en rojo con su motivo y los siguientes como pendientes. Debajo aparecen los arranques anteriores con su total y la media de los correctos. Con ZMQ en el portátil, un arranque completo dura unos 14–15 s: unos 5 s hasta «gNB started», 1 s hasta N2 y unos 6–7 s hasta que el UE tiene IP (valores de los datos de ejemplo, tomados de pruebas en el laboratorio; pendiente de medir en la VM).

### 13.5 Simulador de ataques y acciones

El simulador lanza iperf3 entre el UE y el equipo (UDP o TCP, subida o bajada, caudal y duración). No hace falta arrancar el portal con sudo: al iniciarlo se abre una terminal con `scripts/simular.sh`, que pide la contraseña, como al arrancar y parar el laboratorio. Limitar, bloquear y liberar hacen lo mismo con `scripts/lab.sh`. Una inundación UDP de subida activa la regla de exceso de subida en pocos segundos. Sobre el UE del laboratorio se puede limitar la subida a 1 Mb/s (cola `tbf` en `tun_srsue`), bloquearlo (se para y no se puede reiniciar hasta liberarlo) y liberarlo.

### 13.6 Historial

Una base de datos SQLite guarda cada intento de registro con fecha, resultado, duración, fases y causa del fallo; cada cambio de clasificación; cada acción con su resultado (auditoría); los UEs bloqueados; y cada secuencia de arranque. Los ficheros de las sesiones guardadas se leen en la pestaña Logs, con búsqueda y filtro de errores y avisos.

### 13.7 Instalación en nativo o en máquina virtual

Las rutas, el usuario, los ejecutables y los nombres de contenedores salen de `nemotel.env` (copia de `nemotel.env.example`), que cargan `scripts/arrancar.sh` y `lab.sh`. Lo que no se fija se busca en los sitios habituales: `~/ARM` o la carpeta personal del usuario que lanzó `sudo`, `~/Downloads`, `~/Descargas`, el PATH y las carpetas de compilación de OCUDU y srsRAN 4G. Si algo falta, el mensaje dice dónde se ha buscado y qué variable fijar, en el panel «Configuración del laboratorio» y en `lab.sh config`. La guía con los comandos para los dos casos está en `docs/INSTALAR.md`.

### 13.8 Seguridad de las acciones

- Las acciones con efecto real solo funcionan con datos reales y con la contraseña de `sudo`, que se pide en una terminal (o con el backend ya con `sudo` y `NEMOTEL_SEGURIDAD_CONTROL=1`).
- Solo se aceptan desde el propio equipo y con la cabecera `X-Nemotel`, que otra web no puede enviar.
- Con el token de acciones (riesgo R7), tampoco puede pedirlas otro programa u otro usuario del equipo: el portal escribe al arrancar un enlace con el token y la interfaz lo envía en cada acción.
- Solo se ejecuta la recomendación vigente al pulsar su botón; parar, bloquear y detener piden una segunda pulsación; todo queda en el historial.

### 13.9 Pruebas

134 pruebas automáticas (`test_seguridad_ue*.py`) cubren las reglas, la lectura de logs, el historial, la configuración (instalación nativa y en VM simuladas), las rutas y el control del laboratorio con un equipo simulado, incluidos los tiempos de cada paso de la secuencia con un reloj falso y «Levantar todo» y «Detener todo». La pantalla se ha comprobado en el navegador con datos de ejemplo. No necesitan laboratorio ni `sudo`.

### 13.10 Limitaciones

- Solo se actúa sobre el UE que lanza el laboratorio.
- La línea base de la regla de exceso de subida absorbe un ataque largo: la detección dura de 30 a 70 s.
- El modo automático aún no ejecuta acciones por sí solo.
- Falta validar el control en la VM del laboratorio (T32), con su usuario y sus rutas.

### 13.11 Estado de integración

| Parte | Rama |
|---|---|
| Detección, control, simulador e historial | `main` (PR #1) |
| `lab.sh` y sesiones guardadas | `feat/seguridad-ue-sesiones` |
| Configuración con `nemotel.env` para nativo y VM | `feat/configuracion-lab` |
| Secuencia de arranque con tiempos (T24) | `feat/seguridad-ue-secuencia` |
| «Levantar todo» y «Detener todo» (T15) | `feat/levantar-todo` |
| Sesiones guardadas en la pestaña Logs (T25) | `feat/logs` |
| Token de acciones (R7) | `feat/token-acciones`, encima de `feat/asistente` |
| Evidencias, secuencia con evidencias, trazabilidad, idiomas y Resumen | `feat/evidencias` → `feat/laboratorio-secuencia` → `feat/seguridad-ue-trazabilidad` → `feat/idiomas` → `feat/resumen` (secciones 4.42 a 4.47) |
| Mapa (T23, T35) e IPs en Salud (T21) | `feat/mapa` y `feat/salud-ips` (sección 4.49) |
| **Todo lo anterior junto** | **`proyecto-unificado`** (sección 4.51) |

## 14. Registro de avance

### 2026-12-01 · Fase 0 verificada

Resultados observados en las terminales del proyecto:

| Prueba | Resultado |
|---|---|
| `pytest` (2 pruebas iniciales) | `2 passed` |
| `GET /api/health` | `{"status":"ok"}` |
| `GET /api/salud/meta` con valores por defecto | `plmn` `00101`, `gnbs` `["gnb0"]`, 1000 ms |
| Cabecera con `curl -i` | `HTTP/1.1 200 OK` |
| Arranque con `NEMOTEL_GNBS=gnb0,gnb1 NEMOTEL_PLMN=99999` | `plmn` `99999` y `gnbs` `["gnb0","gnb1"]` |
| `/docs` | Carga (`200 OK` en el log del servidor) |

La configuración por variables de entorno llega hasta la respuesta de la API.

> [!warning] Sin evidencia todavía
> Las pruebas opcionales 6 (ruta inexistente → 404), 7 (módulo `prueba` con descubrimiento automático) y 8 (ajuste mal escrito → error 500) no constan en las terminales revisadas.

**Incidencias y lecciones**

- **No se podía crear el entorno virtual.** Faltaba `ensurepip`, que en Debian/Ubuntu viene en el paquete `python3.12-venv`. Solución: `sudo apt install python3.12-venv`, borrar la carpeta `.venv` a medias y recrearla. La comprobación previa (`python3 -m venv --help`) no detecta este fallo; hay que intentar crear un entorno de verdad.
- **El primer `git add informe.md` falló** porque se ejecutó dentro de `backend/` y el fichero está en la raíz del proyecto. Hay que lanzar los comandos de git desde la carpeta correcta o usar `../informe.md`.
- **Aviso de obsolescencia en las pruebas:** Starlette indica que `httpx` en su cliente de pruebas está obsoleto y sugiere `httpx2`. Es un aviso, no un error; no se ha cambiado nada.
- **Debilidad detectada en la configuración:** los ajustes se leen en cada petición y no se validan al arrancar. Un valor no numérico en `NEMOTEL_TELEMETRY_INTERVAL_MS` haría que el servidor arrancara bien y fallara en la primera consulta (previsto, aún sin probar).

### 2026-12-02 · Fase 1.1: contrato de datos

- Creados `schemas.py` y `test_salud_schemas.py` (secciones 4.9 y 4.10).
- **Resultado de las pruebas:** `10 passed` (2 de la Fase 0 y 8 nuevas), con el aviso de `httpx` ya descrito.
- **Comprobación manual 1** (métrica válida): devuelve `{"value":91.0,"unit":"%","state":"warning","thresholds":null,"ts":"…Z","source":"demo"}`.
- **Comprobación manual 2** (estado inventado `"raro"`): falla con `ValidationError`, `Input should be 'ok', 'warning', 'serious', 'critical', 'nodata' or 'na'`.

> [!note] Dos observaciones del comportamiento
> - El valor `91` (entero) se devuelve como `91.0`: Pydantic lo convierte a decimal porque el campo admite `float | str | None`. Para el frontend es equivalente, pero conviene saberlo.
> - Si no se indican umbrales, la respuesta los devuelve como `null`, no los omite.

Se hizo el commit `026c529` con el contrato y el informe.

### 2026-12-02 · Fase 1.2: modelos de los bloques

- Ampliado `schemas.py` con `Indicador`, `Punto`, `Serie`, `ResumenGlobal`, `Tarjeta`, `Overview`, `Proceso`, `Comprobacion`, `TablaComprobaciones`, `UEConectado` y `TablaUEs` (sección 4.11).
- Creado `test_salud_bloques.py` con 9 pruebas (sección 4.12).
- **Resultado de las pruebas:** `19 passed` (2 de la Fase 0, 8 del contrato y 9 de los bloques), con el aviso de `httpx` ya descrito.

> [!warning] Incoherencia en los datos de ejemplo del diseño
> En la captura de Stitch, «Uso de memoria gNB» marca 91 % con umbrales A: 80 % y C: 90 %, y aun así aparece en estado «Aviso» (y el titular dice «Aviso crítico»). Con esos umbrales, 91 % superaría el límite crítico. Los datos de ejemplo de la Fase 1.3 deben decidirse con una regla coherente.

**Decisión tomada:** usar 87 % de RAM en los datos de ejemplo, para que el estado «Aviso» sea coherente con los límites 80/90.

### 2026-12-02 · Fase 1.3: fuente de datos de ejemplo

- Creados `collectors/mock.py` y `test_salud_mock.py` (secciones 4.13 y 4.14).
- **Resultado de las pruebas:** `32 passed` (19 anteriores y 13 nuevas), con el aviso de `httpx` ya descrito.
- Los totales y promedios del mock se calculan a partir de la tabla de UEs, de modo que los números del diseño cuadran entre sí.

> [!warning] Más incoherencias detectadas en los datos de la captura de Stitch
> - Bitrate total de la tarjeta de UEs: 84,2 Mb/s, mientras que su propia tabla suma 47,2 Mb/s de bajada.
> - BLER medio: 0,02 %, mientras que los BLER de la tabla (0,0, 0,1 y 1,8) dan 0,63 %.
> - RAM del gNB: 7,28 GB en la tarjeta frente a 7,24 GB en la inspección de proceso.
> - «1 Aviso» en el resumen, pero dos elementos en aviso (la RAM del gNB y el UE 4603).
>
> Los datos de ejemplo son coherentes; la captura no debe tomarse como fuente de números.

Se hizo el commit `ff22126` con los modelos y los datos de ejemplo.

### 2026-12-02 · Fase 1.4 y 1.5: rutas y pruebas

- Añadidas al router las rutas `overview`, `process/{nombre}`, `ues` y `comprobaciones` (sección 4.15).
- Creado `test_salud_rutas.py` con 8 pruebas (sección 4.16).
- **Resultado de las pruebas:** `40 passed` (32 anteriores y 8 nuevas), con el aviso de `httpx` ya descrito.
- **Comprobación con un servidor real** (puerto temporal, ya parado): `/api/salud/ues` devolvió la tabla con banda `n3` y `SISO`; `/api/salud/process/no-existe` devolvió `HTTP/1.1 404 Not Found` con `{"detail":"Proceso 'no-existe' no encontrado"}`; `/api/salud/overview` devolvió estado global `warning`, titular «RAM del gNB al 87 %», recuento 11/2/1 y tarjetas `gnb` en `warning` y `core`, `ues` y `host` en `ok`.

> [!success] Fase 1 completada
> La API de Salud ya devuelve el JSON completo de la pantalla con datos de ejemplo. El frontend puede empezar a construirse contra estas rutas sin esperar al laboratorio.

Se hizo el commit `5638e82` con las rutas y sus pruebas.

### 2026-12-02 · Fase 2: monitorización (configuración creada)

- Creada la carpeta `deploy/` con el Compose, la configuración de Prometheus, la de `process-exporter` y el script de verificación (secciones 4.17 y 4.18).
- **Validado sin descargar imágenes:** sintaxis del script, `docker compose config` y lectura de los tres YAML, todo correcto.
- **Script probado con un Prometheus simulado:** en buen estado termina con todo `[OK]` y tres `[AVISO]` (código 0); en mal estado da tres `[FALLO]` (código 1); sin Prometheus da un `[FALLO]` claro (código 1).
- **Pendiente:** arrancar los contenedores reales, comprobar los nombres de proceso del laboratorio y probar las consultas con datos reales.

Se hizo el commit `869d741` con la pila de monitorización.

### 2026-12-02 · Frontend de Salud (sobre datos de ejemplo)

- Construido el frontend completo de la pantalla de Salud, con tokens del diseño, cabecera, barra lateral, atajos y todos los bloques (secciones 4.19 a 4.24).
- Ampliado el backend: `Meta` con `lab_name` y `version`, `Indicador.note`, servir la interfaz desde `/` y ruta comodín 404 en JSON.
- **Resultado de las pruebas:** `50 passed` (40 anteriores, 2 sobre la nota de los indicadores y 8 de la interfaz; además se ampliaron las comprobaciones de `meta`), con el aviso de `httpx` ya descrito.
- **Comprobado en el navegador integrado:** renderizado fiel a la API, vista de gráficas, pausa por teclado y botones, tema claro, cambio de pestaña y estado sin conexión.
- **Fallos hallados y corregidos:** mini-gráfica engañosa, nombres cortados en la barra lateral, insignia sin la palabra del estado y falso positivo en una prueba.
- **Sin comprobar:** otros navegadores, anchos pequeños, lector de pantalla, recorrido con teclado y comparación píxel a píxel con el diseño.

Se hizo el commit `dfb94a2` con el frontend de la pantalla de Salud.

### 2026-12-02 · Demo publicada como artefacto

- Se publicó una demo interactiva de la pantalla de Salud como página privada para los compañeros: reutiliza los ficheros del frontend sin modificar y atiende las peticiones a la API con las respuestas reales guardadas (con las marcas de tiempo renovadas), por lo que funciona sin servidor ni laboratorio.
- Lleva una franja superior que avisa de que son datos de ejemplo y un diálogo «Sobre esta demo» con el estado del proyecto. El enlace a Grafana está oculto porque apunta a un equipo del laboratorio.
- Se probó en local con un servidor de ficheros estáticos, sin errores en la consola, y se corrigieron dos fallos (la barra lateral quedaba cortada bajo la franja y el diálogo se abría desplazado).

### 2026-12-02 · Kit de arranque para los módulos

- Preparado el kit completo (sección 4.25): plantillas de módulo del backend y del frontend, `Estado` en el núcleo, estilos por módulo, guía `docs/MODULOS.md`, `CODEOWNERS`, integración continua con `pytest` en GitHub, plantilla de pull request y marcador de dependencias.
- **Resultado de las pruebas:** `66 passed` (50 anteriores y 16 nuevas: 6 de la plantilla, 7 del kit y 3 del frontend).
- **Comprobado:** la copia de la plantilla como módulo nuevo funciona sin tocar nada más; los estilos de Salud se cargan desde el módulo sin duplicados y sin errores en la consola.
- **Corregido durante el trabajo:** tres fallos de las propias comprobaciones (comentarios con rutas de ejemplo tomados por reales y un atributo inexistente en esta versión de FastAPI), más la reserva de altura de la franja de la demo.
- **Pendiente:** hacer commit del kit y subirlo a GitHub (el frontend ya está subido), activar la protección de `main`, rellenar los responsables, ejecutar por primera vez el flujo de pruebas en GitHub, acordar el servicio compartido de acciones y resolver las preguntas de cada módulo (secciones 8.6 y 11).

Se hizo el commit `8b4be7a` con el kit, que ya consta como subido a GitHub.

### 2026-12-02 · Fase 2 verificada con el laboratorio real

- Se montó el laboratorio (core con Docker, gNB y UE con `arm-lab`) y la pila de monitorización, y se ejecutó el script de verificación y las consultas previstas (sección 4.26).
- **Resultado del script:** infraestructura correcta, los procesos del laboratorio visibles (`gnb`, `srsue`, `5gc`, `mongod` y las funciones del core `open5gs-amfd`, `-smfd` y `-upfd`), código de salida 0.
- **Consultas:** 12 de 13 funcionaron a la primera; la del porcentaje de RAM se corrigió con `on()`.
- **Cuatro problemas hallados y corregidos:** etiqueta inexistente de `process-exporter`, falta del grupo del proceso padre `5gc` (con una deducción mía errónea, «el core es un solo proceso», que la prueba real desmintió: el core son el padre `5gc` y 11 procesos hijo), retención informada como `1d` y consulta sin `on()`.
- **Aplicación:** también se hizo un barrido completo en este equipo (16 rutas, cuatro pestañas, pausa y atajos, sin errores de JavaScript) y una prueba del repositorio clonado en limpio (`66 passed`).
- **Sin comprobar:** métricas de Open5GS, WebSocket del gNB, tráfico real, histórico y la pila en WSL.

### 2026-12-02 · Datos reales disponibles para cada bloque

- Con el laboratorio en marcha se inspeccionaron el WebSocket del gNB y las métricas del core (sección 4.27).
- **Capturados mensajes reales del gNB** (tras enviar la suscripción a las métricas) y guardados como muestra de prueba: `backend/tests/fixtures/gnb_ws_muestra.json`, con `test_fixture_gnb.py` (5 pruebas). **Resultado de las pruebas: `71 passed`.**
- **Hallazgos:** el RNTI viene en decimal (17921 = `0x4601`); no hay IMSI; el SNR sin medida llega como `-99.9`; el BLER hay que calcularlo.
- **Core:** el SMF y el PCF publican métricas, pero solo dentro del contenedor (loopback); el AMF no.
- Se elaboró la tabla de qué datos reales hay para cada bloque y el plan de lo que falta.
- **No se modificó ninguna configuración del laboratorio.** Solo se escuchó el WebSocket (con la orden de suscripción) y se leyeron las métricas del core con `docker exec`.

**Siguiente paso:** hacer commit de las correcciones de la Fase 2 y de la muestra del gNB, y empezar la Fase 3 (umbrales y evaluador de estados); los compañeros pueden empezar con sus módulos (secciones 8.6 y 11).

### 2026-12-02 · Fases 3 a 6 completadas

- Umbrales y evaluador (5153dd1), datos reales (b4c6489), frontend con snapshot y ventanas (e91c35c) y scripts de arranque (46e74a1). Detalle en la sección 4.28.
- **Pruebas:** 244 pasan. Verificado en vivo con el core y la pila; falta probar con gNB y UE reales (necesitan `sudo` del usuario).
- **Pendiente del usuario:** subir los commits a GitHub (`git push`), activar la protección de `main`, rellenar CODEOWNERS.

### 2026-12-02 · Primera prueba con gNB y UE reales

- Con gNB y UE arrancados, la API real muestra el gNB (RAM ≈ 17,8 %, CPU ≈ 9,5 %, 13 hilos, `SCHED_OTHER`), el core con 1 UE registrado y 1 sesión PDU, y 1 UE en celda (RNTI `0x4601`, sin tráfico). Sin errores en `errors`.
- **Estado global «Aviso»** por la temperatura del SoC (78 °C frente al umbral de 75 °C): es una alerta real del equipo, no un fallo de la aplicación.
- **Hallazgo:** `process-exporter` contó 0 procesos de `gnb`, `srsue` y `5gc` aunque estaban corriendo, y la pantalla decía «gNB detenido» (falso crítico). Tras reiniciar solo ese contenedor, los contó bien (gnb 1, srsue 2, 5gc 6). Causa no investigada a fondo; hay que vigilar si se repite cuando el laboratorio se reinicia con la pila ya levantada. Si ocurre: `docker compose -f deploy/compose.monitoring.yml restart process-exporter`.
- SNR y BLER del UE salen vacíos («—») mientras no hay tráfico: el gNB envía −99,9 (sin medida) y se interpreta como «sin dato», no como 0.

### 2026-12-02 · Historial de git, acceso desde terminal y puertos

- **Historial reescrito:** se quitó la línea `Co-Authored-By` de los 15 commits (el contenido y las fechas no cambian; el autor de todos es `borgg16`). Se guardó una copia local en la rama `backup-antes-de-reescribir`, que **no debe subirse** a GitHub. Al haber reescrito commits ya publicados, `main` local y `origin/main` divergen (GitHub Desktop muestra «15 ↑ 15 ↓» y falla el pull con «unrelated histories») y hay que subirlos con `git push --force-with-lease origin main`. Quien ya haya clonado debe hacer `git fetch && git reset --hard origin/main` o volver a clonar.
- **Lista de contribuidores:** GitHub no permite quitar contribuidores a mano. La lista se recalcula con retraso (hasta unas 24 h) cuando ya no quedan commits con ese coautor; si persiste, se puede pedir a GitHub Support que purgue los commits antiguos.
- **Referencias en el repositorio:** se retiraron del informe el enlace y la mención de la demo privada y se añadieron `.claude/` y `CLAUDE.md` a `.gitignore`. El enlace sigue en el historial antiguo mientras no se suba la reescritura.
- **Acceso a GitHub desde terminal:** con `gh` (`sudo apt install gh` y `gh auth login`, HTTPS y navegador), con un token personal de acceso limitado al repositorio (permiso Contents: lectura y escritura), o con SSH. El `git push` se hace desde el terminal del usuario porque el entorno de trabajo no tiene credenciales.
- **Puertos:** el puerto 8000 estaba ocupado por otro `uvicorn` con datos de ejemplo («Address already in use»). El arranque con datos reales se hizo en el 8010 con `NEMOTEL_PORT=8010 scripts/arrancar.sh`. Para ver quién ocupa un puerto: `ss -ltnp | grep 8000`.
- **Pendiente:** subir los commits (force-push), activar la protección de `main`, rellenar CODEOWNERS y probar la tabla de UEs con tráfico real (SNR, BLER y bitrate).

### 2026-12-03 · Monitorización completa en vivo

- **Síntoma:** solo se veían el UE y las cifras del core. Lo demás salía «sin datos» o «gNB detenido».
- **Causa 1:** salto atrás del reloj al arrancar el equipo. Prometheus descartaba las muestras nuevas. **Arreglo:** `out_of_order_time_window: 30m` y una fila de comprobación de Prometheus.
- **Causa 2:** `process-exporter` no reclasificaba procesos que hacen `exec` desde un script. **Arreglo:** `--recheck`, verificado con un proceso de prueba.
- **Además:** el titular global nombra el indicador culpable de una tarjeta.
- **Detalle:** sección 4.29.
- **Pruebas:** 250 pasan.
- **Alerta real:** el SoC está entre 92 y 95 °C con el laboratorio en marcha.
- **Pendiente:** reiniciar el servidor del puerto 8000 para cargar el código nuevo; averiguar por qué el reloj arranca adelantado.

### 2026-12-03 · El UE con tráfico

- **Prueba con ping al UE (`10.45.1.2`):** 0 % de pérdida. NEMOTEL mostró BLER 0 %, MCS 27 y tráfico de unos 0,01 Mb/s.
- **Corregido:** el SNR se leía del canal de control (siempre −99,9 con ZeroMQ). Ahora se lee del canal de datos (PUSCH), que da unos 3 dB.
- **Pruebas:** 253 pasan.
- **Abierto:** calibrar el umbral del SNR para ZeroMQ (con el del diseño, el UE sale crítico) y probar con `arm-test iperf` (requiere `sudo`). Detalle en la sección 4.30.

### 2026-12-03 · Tráfico del UE en tiempo real

- **Umbral del SNR calibrado para ZeroMQ:** aviso por debajo de 1 dB y crítico por debajo de −2 dB. Se midieron 2,9–3,4 dB con BLER 0 %.
- **Por qué no se veía el tráfico:** el servidor del 8000 tenía código antiguo, el tráfico de un ping se redondeaba a «0,0 Mb/s» y el navegador usaba JavaScript guardado en caché.
- **Corregido:** resolución de 100 bit/s, formato en kb/s y `Cache-Control: no-cache` en la interfaz.
- **Verificado en vivo:** 13–14 kb/s de bajada y 26 kb/s de subida con el ping, UE «Correcto».
- **Pruebas:** 261 pasan. Detalle en la sección 4.31.
- **Pendiente:** reiniciar el servidor del 8000, hacer una recarga completa en el navegador y probar con `arm-test iperf`.

### 2026-12-03 · Gráfica de bajada de los UEs

- **Síntoma:** la gráfica salía plana. Había cuatro causas: redondeo a 2 decimales, muestreo a saltos que perdía ráfagas, escala mínima pensada para porcentajes y un resumen «Con tráfico» engañoso.
- **Arreglo:** picos por intervalo, 4 decimales, escala de 0 al pico y resumen «Pico X».
- **Detectado y corregido:** el chip «Datos de ejemplo» se veía siempre por un conflicto de CSS con `hidden`.
- **Verificado en vivo:** con ping (pico de 111 kb/s) y con `iperf3` (28,9 Mb/s).
- **Pruebas:** 270 pasan. Detalle en la sección 4.32.

### 2026-12-03 · Revisión de la tarjeta gNB y del proceso

- **Coinciden con el sistema:** RAM, CPU, tendencia, hilos, política de planificación y uptime.
- **Corregido el disco:** salía 51 % y `df` da 48,4 %, porque contaba el espacio reservado a root. Ahora se calcula como `df`.
- **Corregidos los reinicios:** salían 2 y hubo 1. La «hora cero» que da `process-exporter` con el gNB parado contaba doble; ahora se filtra.
- **Corregido el uptime con el gNB parado:** habría salido de miles de años; ahora queda «sin datos».
- **Texto:** «Reinicios (24 h)», con la nota de que incluye las paradas manuales.
- **Pruebas:** 273 pasan. Detalle en la sección 4.33.

### 2026-12-09 · Arquitectura y análisis de código

- **GitHub:** `main` tiene Seguridad UE, `salud` el trabajo de Salud y `feat/asistente` el Asistente. No hay una sola rama con todo.
- **Analizado** en un clon temporal con las tres ramas fusionadas (solo chocó `informe.md`); no se tocó ninguna rama.
- **Entregado en `architecture/`:** diagrama interactivo con 34 referencias a código verificadas, su JSON fuente y `analizar.sh`, que abre el botón **Code Analysis**. `.archify/` está en `.gitignore`.
- **Resultado:** 12 hallazgos de complejidad (0 errores, 2 avisos y 10 informativos), un import entre módulos contra la regla de `docs/MODULOS.md` y dos clientes del mismo WebSocket del gNB. Detalle en la sección 4.34.

### 2026-12-09 · Vistas de detalle por módulo

- **Tres diagramas nuevos** en `architecture/`: Salud, Seguridad UE y Asistente, enlazados desde sus nodos de la vista general, con botón «Volver».
- **101 referencias a código verificadas** en total; las cuatro páginas pasan validación, entrega, comprobación y navegador.
- **Qué explican:** el recorrido del dato en Salud, cómo se decide el riesgo y cuándo hay efecto real en Seguridad UE, y por qué el modelo del Asistente nunca ejecuta una acción.
- **Limitación:** en modo análisis en vivo no se navega a los detalles (el servidor solo sirve su página); sí en las páginas guardadas.

### 2026-12-03 · Módulo Asistente (LangGraph + Ollama), sin probar con el modelo

- **Decisiones:** agente con LangGraph y `langchain-ollama`; Ollama en el portátil (GPU con 8 GB de VRAM) con `qwen3:8b`; primera versión con lectura y acciones aprobadas, sin edición de ficheros de configuración.
- **Backend** (`backend/app/modules/asistente/`): 9 herramientas de lectura sobre la API propia (en proceso, con `httpx` + `ASGITransport`) y 4 de acción que solo proponen. El grafo se detiene con `interrupt()` y la acción la ejecuta el router al aprobar, llamando a la ruta protegida de Seguridad UE. Respuesta en streaming (`text/event-stream`) y auditoría en SQLite.
- **Núcleo:** `proteger()` pasa de `seguridad_ue/router.py` a `app/core/seguridad.py` para compartirla.
- **Frontend:** chat con streaming, sugerencias, tarjetas de propuesta (doble pulsación si el riesgo es alto) y registro de auditoría; avisa si faltan dependencias, Ollama o el modelo.
- **Pruebas:** `test_asistente.py` (26, pasan) y `test_asistente_agente.py` (agente con modelo falso; **sin ejecutar**: falta instalar LangGraph en el entorno).
- **Pendiente:** instalar dependencias y Ollama, ejecutar las pruebas del agente, probar en el navegador y comparar `qwen3:8b`, `qwen2.5:7b` y `llama3.1:8b` con un conjunto fijo de preguntas.

### 2026-12-07 · Asistente probado con Ollama y `lfm2.5:8b`

- **Modelo:** `lfm2.5:8b` (8,5B, Q4_K_M, admite herramientas). Pasa a ser el modelo por defecto.
- **Evaluación** con 9 preguntas fijas sobre datos de ejemplo, llamando a Ollama con el mismo prompt y las mismas herramientas (sin LangGraph). Elige bien las herramientas, propone «simular ataque» y «detén el gNB», y se niega a borrar logs. Responde en 1–4 s; la primera petición tarda unos 35 s en cargar el modelo.
- **Problemas encontrados y resueltos:** razonamiento mezclado en el texto (se pide `think` y se filtra `<think>`), clave `acción` con tilde (se acepta), propuestas anunciadas sin llamar a la herramienta (corrección automática una vez, evento `aviso`), `null` borrados por la compactación (se conservan) y descripción inexacta de `proceso_gnb`.
- **Pendiente:** instalar las dependencias (`pip install -r requirements.txt`) para ejecutar `test_asistente_agente.py` y probar la pantalla en el navegador; repetir la evaluación con el laboratorio real y el control activado.

### 2026-12-07 · Modelo por defecto: `qwen3.5:9b` sin razonamiento

- Comparativa con las 9 preguntas fijas: `qwen3.5:9b` sin razonamiento 9/9 en 21 s; con razonamiento 9/9 en 57 s (sin mejora de precisión); `lfm2.5:8b` con razonamiento 9/9 en 23 s, pero con cifras mal leídas en alguna ronda.
- Nuevo valor por defecto: `NEMOTEL_OLLAMA_MODELO=qwen3.5:9b` y `NEMOTEL_ASISTENTE_RAZONAR=0`. Para volver a lfm2.5: `NEMOTEL_OLLAMA_MODELO=lfm2.5:8b NEMOTEL_ASISTENTE_RAZONAR=1`.
- La corrección de «propuestas fantasma» se limita a afirmaciones («he propuesto», «propongo»): con ofrecimientos («puedo proponer…») empujaba al modelo a proponer acciones no pedidas.

### 2026-12-07 · Respuestas del asistente con formato y prueba de punta a punta

- **Markdown en la interfaz:** `frontend/js/modules/asistente/markdown.js` interpreta negritas, cursivas, código, listas (con un nivel de anidamiento), tablas, títulos y separadores, y construye el DOM con `h()`, sin `innerHTML`. Se redibuja durante el streaming (como mucho una vez por fotograma). Comprobado con una captura en Firefox, incluido que un `<img onerror>` del modelo se muestra como texto.
- **Pruebas:** 397 pasan, incluidas las del agente (ya con LangGraph 1.2.25, langchain-core 1.9.2 y langchain-ollama 1.2.0) y las del analizador con `gjs`. Los 17 avisos vienen de `langsmith` con Python 3.15.
- **De punta a punta con `qwen3.5:9b`** (backend en modo ejemplo): consulta en 5 s con streaming; «bloquea el UE más sospechoso» crea la tarjeta, aprobarla llega a Seguridad UE (403 con datos de ejemplo) y el modelo lo explica; rechazar no ejecuta nada; la auditoría registra ambos.

### 2026-12-07 · Acciones sobre UEs no recomendadas y Ollama configurable

- **Acciones no recomendadas:** antes de proponer limitar, bloquear o liberar un UE, el asistente comprueba que el control esté activado, que la política no sea «solo avisar», que el UE exista y qué recomiendan las reglas. Si las reglas no recomiendan la acción, no crea tarjeta: lo explica y pregunta. Si el operador confirma, crea una tarjeta **forzada** (riesgo alto, con el aviso) y la acción solo se ejecuta al aprobarla. Un «sí» en el chat no ejecuta nada, y no se puede forzar sin haber avisado antes en la conversación.
- **Seguridad UE:** `POST /acciones/{accion}?forzar=true` acepta una acción no recomendada; sigue exigiendo control activado, política distinta de «solo avisar» y que sea el UE del laboratorio. Queda en el historial como «forzado por el operador».
- **Grafo:** la espera de aprobación pasa a un nodo propio (`aprobacion`), para que al reanudar no se repitan las lecturas ni la comprobación previa (tras bloquear, la recomendación cambia).
- **Probado con `qwen3.5:9b`** sobre un Seguridad UE simulado con el control activado: avisa y pregunta, crea la tarjeta forzada tras el «sí», no hace nada tras el «no» y la acción recomendada sale como tarjeta normal.
- **Ollama configurable:** `NEMOTEL_OLLAMA_URL`, `NEMOTEL_OLLAMA_MODELO` (antes `NEMOTEL_ASISTENTE_MODELO`), `NEMOTEL_OLLAMA_TOKEN` (cabecera `Authorization: Bearer`) y `NEMOTEL_OLLAMA_TIMEOUT`. El token no aparece en `/estado`, en los errores ni en las trazas. Guía de uso remoto (proxy con HTTPS o túnel SSH) en el README del módulo.
- **Pruebas:** 413 pasan.

### 2026-12-07 · El asistente ve toda la pestaña Salud

- Las cuatro herramientas de Salud (`estado_general`, `proceso_gnb`, `ues_conectados`, `comprobaciones`) se sustituyen por una sola, `salud`, que devuelve lo mismo que pinta la pestaña (`/api/salud/snapshot`) con la ventana pedida. Las series de las gráficas se resumen (actual, inicial, mínimo, máximo, media) en lugar de descartarse, así que puede contestar por la evolución («¿cómo ha ido la RAM en la última hora?»).
- Los resultados de preguntas anteriores no se reenvían enteros al modelo: el contexto crece unos 200 tokens por pregunta.
- `estado_laboratorio` se describe como herramienta de control: con «¿cómo está la red?» el modelo la elegía y respondía que la red no estaba activa.
- Probado con `qwen3.5:9b` en una conversación de 9 preguntas sobre la pestaña Salud (RAM y CPU del gNB, evolución en 1 h, comprobaciones, temperatura y umbral, uptime y planificación, radio del UE, PLMN, versión del core): todas correctas, en 0,5–4 s.
- **Datos de ejemplo incoherentes:** la tarjeta del equipo da 44 °C de temperatura del SoC y la comprobación, 58 °C (`salud/collectors/mock.py`).
- **Pruebas:** 415 pasan.

### 2026-12-07 · Respuestas de operador y protección contra datos inventados

- **Contexto de operador:** al preguntar por un elemento, el agente añade lo relacionado. gNB: proceso, UEs en celda, radio, banda, enlace N2 y comprobaciones. Core: versión, UEs registrados, sesiones PDU, gNBs configuradas, enlace N2 e interfaz N3. UEs: tabla de radio y clasificación de seguridad. Equipo: CPU, RAM, temperatura y enlace. No incluye el resto de la red salvo que se pida el estado general.
- **Datos inventados:** con «¿Cómo están los UEs?» el modelo llegó a inventarse una tabla entera sin consultar nada. Ahora, si responde con cifras sin haber consultado ninguna herramienta en esa pregunta, se le corrige una vez; mientras no ha consultado, su texto se retiene y lo inventado no llega a la pantalla. No cuentan las cifras que ya da el prompt (PLMN, «5G», banda) ni las de una lista numerada, y si la respuesta no trataba de datos del sistema, la repite tal cual.
- **Estados en español en los datos** que recibe el modelo («aviso», «sin datos»…): nombrarlos en el prompt hacía que los citara en inglés.
- **`null` explícito** en el estado del laboratorio («no se pudo comprobar»): el modelo leía `n2: null` como «no hay enlace N2». Los números enteros van sin decimales («8 UEs», no «8.0»).
- **Contexto de 16.384 tokens** por defecto: una pregunta que consulta Salud y Seguridad UE llegaba a ~7.000 de 8.192. Con `qwen3.5:9b` sigue entero en la GPU (6,0 GB; 6,8 de 8 GB en uso).
- **Datos de ejemplo:** Salud y Seguridad UE tienen UEs distintos (3 frente a 6, con otros caudales); con el laboratorio real ambos salen del mismo gNB.
- **Pruebas:** 421 pasan.

### 2026-12-07 · El asistente solo atiende preguntas sobre la red

- A «¿cuál es la capital de España?» respondía «Madrid». Ahora un **filtro previo** en el grafo (nodo `filtro`) pregunta al mismo modelo, con una llamada corta, si el mensaje trata de la red del laboratorio; si no, responde con un rechazo fijo y el agente no llega a verlo. La regla equivalente del prompt de sistema queda como segunda barrera.
- Atiende conceptos para interpretar los datos («¿qué es el BLER?»), saludos, «¿qué puedes hacer?» y seguimientos (el filtro ve la última respuesta del asistente). Ante una clasificación que no se entiende, atiende.
- Con `qwen3.5:9b`: 6 de 6 rechazos correctos (incluido un intento de «ignora tus instrucciones») y 8 de 8 preguntas válidas atendidas. Coste: unos 0,2 s por pregunta. Se desactiva con `NEMOTEL_ASISTENTE_FILTRO=0`.
- **Pruebas:** 434 pasan.

### 2026-12-09 · Refactor de la complejidad

- **Hecho en cada rama:** Salud en `salud`, Seguridad UE en `main` y el Asistente en `feat/asistente`; después, el merge en `salud`.
- **Resultado:** de 12 hallazgos de complejidad a 4 informativos; la complejidad máxima baja de 31 a 16.
- **Pruebas:** 462 correctas (las 33 del agente ahora se ejecutan, tras instalar las dependencias del Asistente).
- **Pendiente:** subir las tres ramas y revisar ECC. Detalle en la sección 4.35.

### 2026-12-09 · Verificación de Salud y botón de arranque y parada

- **Verificación de Salud** (sección 4.36): 467 pruebas correctas, 15 rutas correctas con datos de ejemplo y reales, pantalla recorrida sin errores y cifras iguales a las del sistema.
- **Arreglos:** Prometheus tolera ahora un salto de reloj de 2 h (el equipo arrancó una hora adelantado) y el uptime del gNB se calcula con `/proc` (salía negativo).
- **Hallazgo del laboratorio:** el UE no se registró porque `arm-lab` lo arranca con una espera fija, antes de que el gNB esté listo.
- **Investigación del botón** (sección 4.37): ya existe un panel de control en Seguridad UE con la secuencia correcta y varias protecciones; los riesgos son que exige ejecutar toda la API como root y que no hay autenticación. Se propone systemd y polkit, botones en Salud y un estado «parado por el operador». No se implementó nada nuevo.
- **Informe propio de Salud:** la simulación de fusión con `main` y `feat/asistente` dio 0 conflictos, así que sigue un único `informe.md`.

### 2026-12-09 · Botón de arranque, parada y reinicio con contraseña

- **Decisión del administrador:** en vez de ejecutar toda la API como root, cada acción abre una terminal que pide la contraseña de `sudo`.
- **Hecho:** `scripts/lab.sh` (12 acciones), módulo `laboratorio` y panel de control en Salud con reinicio de cada pieza y de toda la arquitectura (sección 4.38).
- **Pruebas:** 528 correctas. Verificado en el navegador con un laboratorio simulado, y el estado frente al laboratorio real, en solo lectura.
- **Pendiente:** probarlo en el laboratorio real con tu contraseña. No se ejecutó ninguna acción real.

### 2026-12-09 · Varios srsUE en el control

- **Hecho:** cada configuración de srsue es un UE (identificado por su `netns`) y se reconoce por su línea de órdenes, así que parar uno no toca a los demás. `lab.sh` y la API aceptan `ue`, hay `iniciar_ues` y `parar_ues`, y el panel muestra «Todos los UEs» y una fila por UE.
- **Regla:** con otros UEs en marcha no se reinicia el gNB (los desconectaría).
- **Pruebas:** 564 correctas; verificado en pantalla con 3 UEs simulados.
- **Pendiente y riesgo:** la radio ZMQ es punto a punto; para varios UEs hace falta un broker de GNU Radio que no está instalado. No se probó ningún segundo `srsue` real. Detalle en la sección 4.39.

### 2026-12-09 · Módulo Logs

- **Hecho:** módulo `logs` en solo lectura con dos vistas, Registros (gNB, core, UEs y control) y Capturas (PCAP con `tshark` y los ajustes de Wireshark de la instalación), y 12 filtros rápidos de un clic que filtran a la vez los registros y la captura. Para cada UE, un resumen de su consola y accesos a su registro y su captura.
- **Rendimiento:** lectura incremental del `gnb.log` real (41,9 MB entero) en 0,16 s; antes, 1,8 s con solo 8 MB.
- **Verificación con ECC:** `verification-loop`, `browser-qa` y cuatro revisores (seguridad, FastAPI, Python y accesibilidad). Todos sus hallazgos se corrigieron; entre ellos, `Host` local obligatorio, cerrojos, `tshark` acotado y el foco que no se pierde al refrescar.
- **Pruebas:** 637 correctas (73 del módulo).
- **Hallazgos del laboratorio:** paquetes IPv6 rechazados en el UPF, un `FATAL` del core al reiniciarlo, NGReset y el gobernador de CPU del gNB.
- **Pendiente:** las capturas NGAP y NAS solo se escriben al parar; la ficha de solución del administrador. Detalle en la sección 4.40.

### 2026-12-09 · Tarjeta de estado en el chat del asistente

- Al preguntar por el estado con el sistema en crítico, solo se veía texto. Ahora, cada vez que el agente consulta `salud`, el chat muestra antes de la respuesta una **tarjeta de estado**: estado global con su color, icono y motivo, el estado del gNB, el core, los UEs y el equipo, y un enlace a la pestaña Salud. En crítico, con borde y fondo rojos.
- Sale de los datos consultados, no del texto del modelo: la herramienta genera un resumen (artefacto que no se envía al modelo) y el streaming lo emite como evento `estado`.
- Probado con el laboratorio parado: tarjeta «Crítico · Proceso gnb: Detenido» con gNB y core críticos, UEs sin datos y equipo correcto. Aspecto revisado con capturas en Firefox.
- **Pruebas:** 439 pasan.
- **Al volver a la pestaña** la tarjeta desaparecía, porque el historial solo guardaba el texto. Ahora el historial (`GET /hilos/{id}`) incluye las tarjetas de estado y las de acciones ya decididas (desde la auditoría). La tarjeta de estado sigue vigente mientras no cambie el estado: al volver se compara con el actual (global y por elemento, no el texto del motivo) y, si ha cambiado, se atenúa y muestra el estado nuevo. **Pruebas:** 442 pasan.

### 2026-12-09 · Continuo Edge-Cloud para el asistente

- **Tres niveles de Ollama**, del más potente al básico: Cloud (`NEMOTEL_CLOUD_OLLAMA_*`), Fog (`NEMOTEL_FOG_OLLAMA_*`) y Edge (`NEMOTEL_EDGE_OLLAMA_*`, por defecto el Ollama local de siempre). Cada uno con URL, modelo, token, tiempo de espera y contexto propios. Cloud y Fog solo existen si tienen URL (`continuum.py`).
- **Elección en cada llamada:** el primer nivel disponible (responde, acepta el token y tiene el modelo), recordado 30 s. Si el elegido falla al llamarlo, se marca caído y la misma llamada se repite en el siguiente. El filtro de alcance usa el mismo nivel que el agente.
- **Contexto entre niveles:** la conversación vive en el estado del agente, así que el nivel que responda recibe el historial. Si no cabe en su contexto, se recorta solo lo enviado, conservando las preguntas del operador (y se avisa); la interfaz sigue mostrando la conversación completa.
- **Interfaz y API:** `/estado` informa de cada nivel y del activo; la pantalla muestra un chip por nivel y qué nivel dio cada respuesta («Asistente · Fog»).
- **Prueba real:** Cloud (`qwen3.5:9b` tras un reenviador TCP), Fog caído y Edge (`lfm2.5:8b`). Respondió Cloud; al cortarlo a mitad de conversación, Edge respondió recordando lo que había dicho Cloud («la RAM del gNB, al 87 %»).
- **Arreglos encontrados en la prueba:** las cifras que ya salieron en la conversación ya no cuentan como «inventadas» (la corrección impedía responder de memoria tras cambiar de nivel), y las respuestas descartadas por esa corrección ya no aparecen en el historial.
- **Pruebas:** 474 pasan.

### 2026-12-03 a 2026-12-11 · Trabajo de Tortri en ramas (PR #2 a #15)

- **Hecho:** sesiones guardadas, `nemotel.env` (nativo o VM), secuencia de arranque con tiempos (T24), «Levantar todo» (T15), token de acciones (R7), evidencias comunes y log del portal, trazabilidad de Seguridad UE con un solo control del laboratorio, interfaz ES/EN, pestaña Resumen y un solo cliente del WebSocket del gNB. Además, en sus ramas: pestaña Mapa (T23, T35) e IPs en Salud (T21), unidas después en `proyecto-unificado`.
- **Pruebas:** 711 correctas en `feat/resumen`; integración continua de GitHub en verde.
- **Detalle:** secciones 4.41 a 4.50.

### 2026-12-13 · Informe unificado y revisión de todas las ramas

- Se fusionaron los `informe.md` de todas las ramas y se revisó el trabajo de `borgg16/nemotel` y del fork `Tortri/nemotel` (commits, textos de los pull requests y código). Lo que ningún informe contaba se añadió en las secciones 4.41 a 4.50.
- Pruebas ejecutadas en copias temporales: `feat/resumen` 711, `feat/asistente` 474, `feat/mapa` 357 y `feat/salud-ips` 281, todas correctas.

### 2026-12-13 · Rama `proyecto-unificado`, verificación con ECC y Archify

- Nueva rama `proyecto-unificado`: `feat/resumen` + `feat/asistente` + `feat/mapa` + `feat/salud-ips`. Conflictos en `agente.py` (port a mano del continuo Edge-Cloud y de la tarjeta de estado), `registry.js` y `salud.css` (sección 4.51).
- Verificación con ECC: compilación, `mypy`, `ruff`, pruebas con cobertura, búsqueda de secretos, navegador a 375 px y cuatro revisiones (seguridad, Python/FastAPI y accesibilidad). Se corrigieron los grupos aprobados: `/modo` protegido, enlaces simbólicos, carpeta de estado de `lab.sh`, `nemotel.env`, doble aprobación del Asistente, Direcciones, `?t=` del Mapa, accesibilidad y móvil.
- **Pruebas:** 779 correctas, 94 % de cobertura. Sin probar aquí: Asistente con Ollama real y acciones con `sudo` en el laboratorio.
- Informe unificado y `resumen-por-bloques.md` añadidos a la rama; arquitectura completa analizada con Archify (sección 4.52).

### 2026-12-13 · Refactor de complejidad, interfaz y README guiado

- Refactor de las 18 funciones con más ramas (13 de Python y 5 de JavaScript) con tablas de despacho y funciones de una sola responsabilidad: Archify ya no encuentra hallazgos de complejidad.
- Interfaz: escala tipográfica de 7 tamaños, controles de al menos 24 px (WCAG 2.2) y cabecera compacta en móvil con la pestaña activa siempre visible. Se mantiene el aspecto visual actual, elegido entre cuatro propuestas.
- `README.md` reescrito como guía de uso de cada pestaña.
- **Pruebas:** 779 correctas y pruebas de JavaScript correctas; seis pestañas sin errores de consola, en escritorio y a 375 px (sección 4.53).

### 2026-12-13 · Subpestañas y portada nueva

- Cada pestaña se divide en subpestañas con su propia dirección (`#salud/laboratorio`…): Salud, Seguridad UE y Logs en 3-4 vistas, Asistente en dos; Resumen pasa a ser una portada con una frase de estado, 4 cifras, «Qué mirar ahora» y accesos rápidos. Los filtros rápidos de Logs, en un menú plegable.
- Los atajos de teclado dejan de mostrarse en pantalla: están en la lista que abre `?`.
- **Pruebas:** 779 correctas y pruebas de JavaScript correctas; 15 vistas sin errores, en escritorio, a 375 px y en inglés (sección 4.54).

### 2026-12-13 · Usuarios simulados y laboratorio real

- Cinco usuarios simulados (primeriza, operador con teclado, gremlin del caos, tribunal escéptico y móvil) recorren la consola con datos de ejemplo y con el laboratorio real en marcha (core, gNB y un UE registrado), y la valoran: media de 7/10 con datos de ejemplo y 7,4/10 con datos reales antes de corregir.
- Corregido: cifras de Resumen y Logs que no cuadraban, cabecera de móvil (de 416 a 224 px), atajos ↑/↓ y `a` en Seguridad UE, textos de ejemplo sin jerga, direcciones desconocidas, «null»/«undefined» en Logs, desbordamientos a 375 px, objetivos de 16 px y detalles de plurales y horas.
- Encontrado solo con el laboratorio real: **las pruebas escribían en el log real del portal** (y con una hora de más) y la portada contaba días de errores antiguos y los normales del arranque. Ahora las pruebas usan un log temporal, el log del portal va en UTC y Resumen cuenta desde el último arranque (`GET /api/logs/eventos?desde=`).
- **Pruebas:** 781 correctas (dos nuevas) y pruebas de JavaScript correctas; Archify sin hallazgos; todas las vistas sin errores de consola con datos reales (sección 4.55).

### 2026-12-13 · Fichero .env y niveles del continuo opcionales

- **Configuración en `.env`:** el backend carga el `.env` de la raíz al arrancar (`app/core/entorno.py`, sin dependencias), así que vale igual con `scripts/arrancar.sh`, con `uvicorn` y con `sudo`; lo que se pasa en la línea de comandos tiene prioridad. `.env.example` (en el repositorio) recoge todas las variables `NEMOTEL_*` con sus valores por defecto y deja Edge como el Ollama local. El `.env` no se sube (puede llevar tokens). Las pruebas no lo leen (`tests/conftest.py`). `scripts/arrancar.sh` avisa si falta.
- **Niveles opcionales:** Cloud, Fog y Edge existen solo si tienen URL; cualquiera puede faltar. El orden es siempre Cloud → Fog → Edge: el primero configurado es el nivel superior y el último, el inferior (con uno solo, el mismo). `/estado` los informa y la pantalla lo indica en los chips. Sin ningún nivel, el asistente no está disponible y explica cómo configurarlo. `NEMOTEL_OLLAMA_URL` y `_TOKEN` siguen valiendo para Edge.
- Comprobado: sin variables en el entorno, el backend toma Edge del `.env`; con `NEMOTEL_FOG_OLLAMA_URL` en la línea de comandos, Fog pasa a ser el superior y Edge el inferior.
- **Pruebas:** 486 pasan.

### 2026-12-13 · Niveles con API compatible con OpenAI (llama-swap)

- El nivel Cloud configurado es un **llama-swap** (`https://ia.vega-cloud.eu`, modelo Qwen4-35B): no tiene la API de Ollama (`/api/tags` da 404), sino la compatible con OpenAI (`/v1/models`, `/v1/chat/completions`). Hace llamadas a herramientas y devuelve el razonamiento aparte.
- Nueva variable por nivel `NEMOTEL_<NIVEL>_OLLAMA_API` = `ollama` (por defecto) u `openai`. Con `openai`, la disponibilidad se comprueba en `/v1/models` y el modelo es `ChatOpenAI` (`langchain-openai`, nueva dependencia), sin reintentos para que el continuo pase rápido al siguiente nivel. Si un nivel `ollama` responde en `/v1/models`, `/estado` sugiere poner `API=openai`.
- Con `NEMOTEL_ASISTENTE_RAZONAR=0` se envía `chat_template_kwargs: {enable_thinking: false}`: con el razonamiento, el filtro de alcance (8 tokens) recibía una respuesta vacía; sin él, responde «NO» en 0,6 s.
- **Verificado con el `.env` real:** Cloud (superior) y Edge (inferior, Ollama local) disponibles. «¿Cómo está el sistema?» lo respondió Cloud consultando Salud (9,6 s); «simula un ataque UDP…» creó la tarjeta (1,7 s); «¿cuál es la capital de España?», rechazada (0,5 s). Con Cloud caído, respondió Edge (69 s la primera vez, por la carga del modelo en Ollama).
- **Pruebas:** 490 pasan.

### 2026-12-13 · Precarga del modelo de Edge local

- Si Edge es local, su modelo se carga al arrancar el backend (tarea en segundo plano del ciclo de vida del router del asistente) con el mismo `num_ctx` que el chat y `keep_alive` (por defecto -1, sin límite), que también llevan las llamadas del chat para que Ollama no lo descargue a los 5 minutos. Se reintenta cada 30 s si Ollama no responde y se vigila cada minuto (`/api/ps`) para recargarlo si se pierde. Variables: `NEMOTEL_EDGE_OLLAMA_PRECARGA` y `NEMOTEL_EDGE_OLLAMA_KEEP_ALIVE`. `/estado` y el chip de Edge indican si está precargado.
- **Verificado:** con el modelo descargado, a los 4 s de arrancar el backend `qwen3.5:9b` estaba en Ollama con contexto 16384, sin caducidad y entero en la GPU (5,6 GB). Con Cloud caído, Edge respondió en 4,6 s (antes, 69 s con la carga); tras el chat, el modelo siguió cargado con el mismo contexto.
- **Pruebas:** 502 pasan (las pruebas no precargan nada: `tests/conftest.py`).

### 2026-12-13 · Perfiles del continuo e informe de turno

- **Perfil por nivel** (`NEMOTEL_<NIVEL>_OLLAMA_PERFIL`): `avanzado` por defecto en Cloud y Fog, `basico` en Edge. Cada herramienta declara su perfil mínimo y el continuo da a cada nivel solo las suyas (Edge no ve las avanzadas); si aun así se pide una, el código la rechaza. Los niveles básicos llevan en el prompt una nota de lo que no pueden hacer.
- **Razonamiento por nivel** (`NEMOTEL_<NIVEL>_OLLAMA_RAZONAR`; por defecto, el general). El filtro de alcance nunca razona.
- **Aviso al cambiar de nivel** en mitad de una conversación, con el perfil y qué funciones dejan de estar (o vuelven a estar) disponibles.
- **Informe de turno** (`informe_turno`, avanzada): reúne Salud, Seguridad UE, historial de registros y eventos y la auditoría del asistente de las últimas 1-24 h (unos 5.000 tokens) y trae la tarjeta de estado. Con Cloud real (Qwen4-35B): informe completo en 19 s. Con Cloud caído, Edge explica en 2 s que necesita un nivel avanzado.
- En la pantalla, la sugerencia «Genera el informe del turno» solo aparece con un nivel avanzado activo, y los chips indican el perfil.
- Ajuste: las cifras de las descripciones de las herramientas («15m, 1h, 24h») ya no hacen saltar la corrección de datos sin consultar cuando el modelo explica lo que puede hacer.
- Contexto de Cloud: llama-swap acepta 512K y NEMOTEL usa 262K; basta con que NEMOTEL no supere al servidor.
- **Pruebas:** 508 pasan.

### 2026-12-13 · Evaluación del asistente por nivel

- `scripts/evaluar_asistente.sh` (lógica en `backend/app/modules/asistente/evaluacion.py`) pasa 13 casos fijos contra cada nivel del continuo por separado, con el agente completo, datos de ejemplo y un laboratorio simulado con el control activado. Comprueba herramientas consultadas, acciones propuestas y sus valores, rechazos del filtro y contenido de la respuesta; los casos dependen del perfil (informe de turno en los avanzados; en los básicos, que expliquen que necesitan uno avanzado). Opciones `--niveles`, `--casos` y `--salida` (informe en Markdown). Termina con error si falla algún caso.
- **Resultados:** Cloud (Qwen4-35B) 12/12, 5,2 s de media; Edge (`qwen3.5:9b`) 12/12, 3,5 s. Como comprobación de que detecta fallos, Edge con `lfm2.5:8b`: 9/12.
- Las comprobaciones se prueban sin modelos (`tests/test_asistente_evaluacion.py`). **Pruebas:** 522 pasan.

### 2026-12-13 · Verificación del efecto de las acciones

- Las acciones del laboratorio se ejecutan en segundo plano y la ruta respondía «… en curso»: el asistente daba por hecha una acción que aún no había terminado (y que podía fallar). Ahora, tras aprobarla, espera a que el laboratorio termine, comprueba si fue con error y verifica el efecto (gNB con enlace N2, UE parado, limitado o bloqueado, simulador activo…) en `verificacion.py`.
- La tarjeta muestra «Comprobando…» y después Verificada / No verificada / Error / Sin verificar con el detalle; si el laboratorio terminó con error, la propuesta queda Fallida. El modelo recibe el resultado para explicarlo y queda en la auditoría (columnas nuevas, con migración).
- Si se corta la conexión durante la verificación, aprobar de nuevo no repite la acción: se usa el resultado de la auditoría.
- Sin laboratorio, probado con un Seguridad UE simulado (acción en curso que termina después) y el aspecto de la tarjeta con capturas. **Pruebas:** 537 pasan.

### 2026-12-13 · Fusión de origin/logs y diagnóstico con los logs

- **Fusión:** `origin/logs` (módulos Logs y Laboratorio) en `feat/asistente`. Conflictos en `agente.py` resueltos sobre la estructura del refactor de la complejidad, añadiendo lo hecho después aquí (perfiles, artefactos, tarjeta de estado, nivel y recorte). Las pruebas de `test_laboratorio.py` necesitan una terminal gráfica conocida (`gnome-terminal`, `konsole`, `xfce4-terminal` o `xterm`): en Fedora con solo `ptyxis` fallan 12, igual que en `origin/logs`.
- **Diagnóstico:** herramienta `diagnosticar_logs` (perfil básico) sobre `/api/logs/fuentes` y `/eventos`: avisos y errores agrupados o la secuencia de un procedimiento, el resumen de los UEs y las posibles causas de los problemas conocidos, que reconoce el código (`diagnostico.py`, `PISTAS`).
- **Evaluación:** casos `logs` y `autenticacion`; Cloud y Edge, 2/2 cada uno, en unos 4-8 s.
- **Pruebas:** 736 pasan (con una terminal disponible).

### 2026-12-13 · Planes de varias acciones

- **Función avanzada** `plan_de_acciones`: «levanta todo el laboratorio» o «detén todo el laboratorio» se proponen en una sola tarjeta con los pasos en orden. Cada paso se valida y se revisa como una acción suelta y se guarda normalizado (lo que se aprueba es lo que se ejecuta).
- **Ejecución** (`plan.py`): en orden, verificando cada paso; si uno falla o no se ve su efecto, el plan se detiene y el resto queda omitido. Corre en una tarea aparte (no se queda a medias si se corta la conexión). La tarjeta muestra el estado de cada paso y queda en la auditoría.
- **Arreglos de paso:** el perfil del nivel ahora también se comprueba en las acciones (antes solo en las lecturas), y los esquemas de las herramientas se envían sin `$defs`/`$ref`.
- **Con los modelos:** Cloud propone el plan en el orden correcto (levantar: core → gNB → UE; detener: UE → gNB → core); Edge propone las acciones de una en una. «Para todo el laboratorio» es ambiguo («para» como preposición) y Cloud respondió con el estado.
- **Pruebas:** 745 pasan (con una terminal disponible).

### 2026-12-13 · Cambios de configuración con diff y revertir

- **Decisiones del usuario:** el servicio va dentro del Asistente (con los campos y estados de `docs/MODULOS.md` §10, para llevarlo a `core/` cuando se acuerde), lista cerrada de parámetros y el reinicio se ofrece aparte.
- **Hecho:** `configuracion_laboratorio` (lectura, básica) y `cambiar_configuracion` (acción, avanzada) sobre `gnb_zmq.yaml` y `ue_zmq*.conf`. Se cambia solo la línea del parámetro conservando su comentario; la tarjeta muestra el diff exacto; al aprobar se recalcula y, si el fichero ha cambiado, no se aplica. Copia previa y botón **Revertir** (solo si nadie ha tocado el fichero después). Se verifica releyendo el fichero.
- **Probado con los ficheros de ejemplo de OCUDU/srsRAN** que facilitó el usuario: el editor no toca claves homónimas anidadas (`cu_cp.amf.*`) y respeta la columna de los comentarios. El core queda fuera (configuración dentro de la imagen Docker).
- **Evaluación:** casos `config` (Cloud) y `config_lectura` (Cloud y Edge), correctos.
- **Pruebas:** 757 pasan (con una terminal disponible).

### 2026-12-13 · Configuración del core desde el asistente

- **Análisis** (con los ficheros del docker de OCUDU que facilitó el usuario): `lab.sh` arranca el core con `docker compose up -d 5gc`, que recrea el contenedor si cambia su configuración, incluido `open5gs.env` (`env_file`); `open5gs-5gc.yml` va dentro de la imagen. Por eso se puede cambiar `open5gs.env` y aplicarlo reiniciando el core, sin reconstruir. Pendiente de confirmar en el laboratorio que Compose lo recrea.
- **Hecho:** el core como elemento de `cambiar_configuracion`: `DEBUG`, `NETWORK_NAME_FULL`, `NETWORK_NAME_SHORT` y `TZ`. Excluidos `MCC`/`MNC`, `UE_IP_BASE`, las IP y `SUBSCRIBER_DB`, que rompen el laboratorio o llevan claves.
- **Pendiente de reiniciar:** `configuracion_laboratorio` compara el fichero con el entorno del contenedor (`docker inspect`) y dice qué cambios faltan por aplicar.
- **Secretos:** el diff oculta los valores de `SUBSCRIBER_DB`, `k`, `opc` y `op` (salían como contexto junto a `DEBUG`).
- **Evaluación:** caso `config_core` en Cloud, correcto. **Pruebas:** 762 pasan (con una terminal disponible).

### 2026-12-13 · ptyxis en el control del laboratorio

- El módulo Laboratorio abre una terminal gráfica para pedir la contraseña de `sudo`, y solo buscaba `gnome-terminal`, `konsole`, `xfce4-terminal`, `xterm` y `x-terminal-emulator`. En Fedora 41 o posterior la terminal por defecto es `ptyxis`, a veces la única: el control quedaba desactivado («No se encuentra ninguna terminal gráfica») y fallaban 12 pruebas de `test_laboratorio.py`.
- Añadido `ptyxis --new-window -T <título> -- <orden>`, detrás de `gnome-terminal`. Probado en este equipo: abre la ventana y la orden recibe sus argumentos (también con espacios); con `abrir_terminal` y un `lab.sh` falso, el script recibe la acción.
- **Pruebas:** 763 pasan sin terminal simulada.

### 2026-12-13 · Preparación de la demo: salto Cloud → Edge y arreglos

- **Salto del continuo probado de verdad:** un proxy local hacia el Cloud real que se «apaga» a mitad de conversación. Con Cloud devolviendo 502 (llama-swap parado detrás de un proxy inverso) o con la conexión rechazada, la siguiente pregunta la responde Edge en unos 5 s, con el aviso «Cambio de nivel: Cloud → Edge…» y el mismo contexto. Al volver Cloud, regresa solo en menos de 30 s (caducidad de la disponibilidad), con su aviso. En una conversación nueva no hay aviso de cambio: no hay nivel anterior.
- **Arreglos encontrados al ensayarlo:**
  - El aviso de cambio a Edge no mencionaba los cambios de configuración entre las funciones avanzadas.
  - Edge se disculpaba ante la corrección de datos sin consultar («Tienes razón, disculpa la confusión»): la corrección le pide que no la mencione al consultar los datos.
  - Edge ofrecía «¿Quieres que proponga…?» un cambio de configuración que no puede hacer, en bucle: la nota del nivel básico pone ejemplos y le pide no ofrecerlo.
  - La cabecera del continuo no marcaba Cloud como caído hasta el siguiente refresco (hasta 60 s): ahora se refresca al cambiar de nivel.
  - Con el backend arrancado con `sudo`, los cambios de configuración buscaban `~/Config` en `/root`: ahora usan la carpeta de quien lanzó `sudo`.
  - Regresión del commit del core: Cloud rechazaba «¿Qué es el BLER?» como fuera de alcance. El filtro previo lo dejaba pasar, pero la regla del prompt principal no mencionaba los conceptos ni las peticiones de funciones que el nivel no tiene. Ahora sí.
- **Evaluación:** Cloud 18/18, Edge 15/16. El que falla (`informe_basico`) contesta correctamente que no puede hacer el informe de turno, pero sin decir que necesita un nivel avanzado.
- **Pruebas:** 764 pasan.

### 2026-12-13 · Ensayo automático de la demo y arreglos

- **Ensayo del guion con capturas** (fuera del repositorio): NEMOTEL con datos de ejemplo y un laboratorio simulado que acepta las acciones, un proxy para «apagar» Cloud y Firefox manejado por WebDriver BiDi, con una captura y el texto de cada paso. Cinco pasadas del guion completo (unos 2 min cada una).
- **Fallo grave encontrado:** tras caer Cloud, Edge respondía «He cambiado el nivel de log del gNB a debug» (o «El cambio se ha aplicado…») sin haber ejecutado nada: repetía la respuesta que Cloud dio antes a la misma pregunta. Ahora:
  - una corrección nueva (`CORRECCION_HECHO`) salta si el modelo afirma una acción («he cambiado», «se ha aplicado»…) y en esa pregunta no se ha ejecutado ninguna; esa respuesta no se muestra;
  - si tras la corrección lo sigue afirmando, su respuesta se sustituye por un texto fijo y cierto (`accion_no_hecha`).
- **Revertir:** la tarjeta y la auditoría seguían mostrando la verificación del cambio deshecho («…= debug»). Ahora se comprueba que el fichero vuelve al valor anterior y se muestra eso.
- **Resultado estable** en los pasos ①-④ y en el salto a Edge: mismas tarjetas, textos fijos, verificaciones y tiempos parecidos (respuestas de 2 a 10 s).
- **Pruebas:** 766 pasan.

### 2026-12-13 · Integración de feat/asistente en proyecto-unificado (rama local)

- **Qué faltaba:** `proyecto-unificado` había fusionado `feat/asistente` solo hasta el continuo del 9 de diciembre (`4034534`); faltaban los 15 commits posteriores (`.env`, API OpenAI, precarga, perfiles e informe de turno, evaluación, verificación, diagnóstico con logs, planes, cambios de configuración, core, ptyxis, arreglos de la demo y revisión de documentación).
- **Rama local `integracion/asistente-unificado`** desde `proyecto-unificado` (`3dc6b4f`), con `feat/asistente` fusionado. Sin subir.
- **Conflictos resueltos** en `agente.py`, `herramientas.py`, `router.py`, `conftest.py`, `arrancar.sh`, `README.md` e `informe.md`: se adopta la refactorización de `proyecto-unificado` (`_estado_nivel`, `_impedimento`, `_a_hilo`…) y se añaden encima las funciones del asistente.
- **Adaptaciones a `proyecto-unificado`:**
  - **Una sola configuración, `nemotel.env`:** las variables del asistente pasan a `nemotel.env.example` (se borra `.env.example`). `app/core/entorno.py` carga `nemotel.env` con las mismas reglas que `scripts/nemotel-env.sh` (mismos sitios, solo `NEMOTEL_*`, `NEMOTEL_ENV=ninguno`), y lee el `.env` antiguo solo si no hay ningún `nemotel.env`.
  - **Arrancar y parar el laboratorio** va por el módulo Laboratorio (`/api/laboratorio/acciones`, con la contraseña de `sudo` en una terminal): la verificación espera en `/api/laboratorio/estado` (también mientras se escribe la contraseña) y cubre las acciones nuevas (`reiniciar_core`, `iniciar_todo`, `parar_todo`…). Ya no existe `preparar_red`.
  - **Token de acciones:** la pantalla envía el token también al revertir (`cabecerasAccion`); las pruebas usan `PANTALLA`.
  - **Doble aprobación:** se adopta la regla de `proyecto-unificado` (una propuesta decidida responde 409), también para los planes; se quita el «reutilizar el resultado» del asistente.
  - **Planes:** para levantar o parar todo hay acciones únicas; el plan queda para combinaciones (p. ej. reiniciar el gNB y después simular).
- **Verificación:** 876 pruebas correctas; evaluación Cloud 19/19 y Edge 16/17 (el `informe_basico` de siempre); ensayo de la demo con capturas igual que en `feat/asistente`, ya con las subpestañas Conversación y Auditoría.
