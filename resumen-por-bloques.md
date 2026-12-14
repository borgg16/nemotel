---
titulo: NEMOTEL · Resumen por bloques, guía de la memoria y de la presentación
fuente: informe.md de la rama proyecto-unificado (informes de todas las ramas de borgg16/nemotel y del fork Tortri/nemotel, revisado el 2026-12-13)
---

# NEMOTEL · Resumen por bloques

> **En una frase:** NEMOTEL es una consola web para operar una red 5G privada de laboratorio: dice si la red está sana, enseña sus registros y capturas, detecta UEs que se portan mal y deja preguntar a un asistente de IA, sin que nadie tenga que abrir una terminal salvo para escribir la contraseña de `sudo`.

**Cifras para recordar**

| Dato | Valor |
|---|---|
| Pestañas | Resumen, Salud, Mapa, Seguridad UE, Logs y Asistente (todas en `proyecto-unificado`) |
| Pruebas automáticas | De 2 (01-12) a **781** en `proyecto-unificado` (13-12), todas correctas, **94 % de cobertura** |
| Ramas / pull requests | 19 ramas; 15 pull requests (solo el #1 fusionado en `main`) |
| Fases de Salud | 0 a 6, completas y probadas con el laboratorio real |
| `gnb.log` real | 41,9 MB leído en **0,16 s** (antes, 1,8 s para solo 8 MB) |
| Diagramas de arquitectura | 5 vistas Archify al día, 152 referencias a código verificadas |
| Complejidad | De 12 hallazgos a 4; máxima de 31 a 16 |
| Verificación con ECC | 4 revisiones (seguridad, Python/FastAPI, accesibilidad, navegador) y sus correcciones aprobadas (bloque 9) |

**Cómo leer este documento:** los bloques 1 a 15 resumen el informe y llevan diagramas para los conceptos difíciles. El bloque 16 es la guía de la **memoria**, el 17 la de la **presentación** y el 18 recoge preguntas probables del tribunal con su respuesta.

---

## 1. El problema y la idea

Para ver el estado de un laboratorio 5G hay que mirar varias terminales a la vez (`tmux`, `docker logs`, Wireshark, Grafana) y saber qué significa cada cosa. NEMOTEL lo reúne en **una sola consola web**.

### Glosario mínimo para entender el resto

```mermaid
flowchart LR
    UE["UE<br/>(srsUE: el «móvil»)"] -- "radio virtual ZMQ<br/>(sockets, no antena)" --> GNB["gNB<br/>(OCUDU: la «antena»)"]
    GNB -- "N2 · control<br/>NGAP sobre SCTP 38412" --> AMF
    GNB -- "N3 · datos de usuario<br/>GTP-U 2152/UDP" --> UPF
    subgraph CORE["Core 5G · Open5GS (Docker)"]
        AMF["AMF<br/>registro y movilidad"]
        SMF["SMF<br/>sesiones PDU"]
        UPF["UPF<br/>reenvío de datos"]
        AMF --- SMF --- UPF
    end
    UPF -- "N6 · salida a Internet<br/>ogstun + NAT" --> INET((Internet))
```

| Término | En una línea |
|---|---|
| **RNTI** | Identificador temporal de un UE en la celda (el gNB lo da en decimal: 17921 = `0x4601`) |
| **IMSI** | Identidad permanente del abonado. **El gNB no la da**: sale de la configuración del UE |
| **SNR / BLER / MCS** | Calidad de señal / porcentaje de bloques erróneos / modulación elegida |
| **PUSCH / PUCCH** | Canal de datos / de control de subida. Con ZMQ el SNR útil está en el PUSCH |
| **Sesión PDU** | La «conexión de datos» del UE a través del core |
| **ZMQ** | Radio simulada por sockets: **punto a punto** (un gNB ↔ un UE) |

## 2. Arquitectura general

```mermaid
flowchart TB
    subgraph NAV["Navegador · HTML, CSS y JS sin compilar"]
        T1[Resumen] & T2[Salud] & T3[Seguridad UE] & T4[Logs] & T5[Asistente]
    end
    subgraph API["Backend FastAPI · los módulos se descubren solos"]
        M1[resumen] & M2[salud] & M3[seguridad_ue] & M4[logs] & M5[asistente] & M6[laboratorio]
        CORE["core/: estados, seguridad, token,<br/>evidencias, cliente WebSocket del gNB"]
    end
    subgraph LAB["Laboratorio 5G"]
        GNB[gNB] & UE[UEs] & CN[Core Open5GS]
    end
    PROM[(Prometheus<br/>+ exporters)]
    OLL[(Ollama<br/>Cloud · Fog · Edge)]
    LABSH[[scripts/lab.sh<br/>terminal + sudo]]

    NAV -- "REST cada 1 s<br/>+ token en acciones" --> API
    M2 --> PROM --> LAB
    CORE -- WebSocket --> GNB
    M2 -- "docker exec" --> CN
    M4 -- "ficheros de log, PCAP + tshark" --> LAB
    M5 --> OLL
    M6 -- "abre una terminal" --> LABSH --> LAB
```

### Estructura de carpetas (resumida)

```
nemotel/
├─ backend/app/
│  ├─ main.py           ← descubre y monta los módulos en /api/<carpeta>
│  ├─ core/             ← config, estado, seguridad (token), evidencia, gnb_ws, rutas
│  └─ modules/          ← salud · laboratorio · logs · seguridad_ue · asistente · resumen
│                          · mapa (_plantilla para copiar)
├─ backend/tests/       ← 781 pruebas (94 % de cobertura)
├─ frontend/js/         ← core · shared · shell · i18n · modules/<pestaña>
├─ scripts/             ← arrancar.sh, parar.sh, lab.sh (sudo), nemotel-env.sh
├─ deploy/              ← Prometheus + exporters (Docker Compose)
├─ docs/                ← MODULOS.md (guía), INSTALAR.md (nativo o VM)
├─ architecture/        ← diagramas Archify
├─ design/              ← Stitch y logotipo
└─ nemotel.env.example  ← configuración del laboratorio
```

El árbol completo, fichero a fichero, está en la sección 3 del informe unificado.

**Tres principios que se repiten en todo el proyecto:**
1. **Contrato primero:** se fija la forma de los datos (Pydantic) antes de conectarlos. Así frontend y backend avanzan en paralelo con datos de ejemplo.
2. **El estado se calcula en el servidor:** una sola fuente de verdad; el navegador solo pinta.
3. **«Sin datos» nunca es «Correcto»:** una sonda muda se pone gris, nunca verde.

### Los seis estados y su orden de gravedad

```mermaid
flowchart LR
    NA["na<br/>no aplica"] --> OK["ok<br/>correcto"] --> ND["nodata<br/>sin datos"] --> W["warning<br/>aviso"] --> S["serious<br/>grave"] --> C["critical<br/>crítico"]
    style OK fill:#d4edda,stroke:#2e7d32
    style ND fill:#e0e0e0,stroke:#616161
    style W fill:#fff3cd,stroke:#b8860b
    style S fill:#ffe0b2,stroke:#e65100
    style C fill:#f8d7da,stroke:#c62828
```

El estado global es el **peor** de todos. «Sin datos» está por encima de «correcto» a propósito: si algo deja de responder, el aviso sube, no se esconde.

## 3. Cronología del proyecto

```mermaid
timeline
    title NEMOTEL · diciembre de 2026
    01-12 : Fase 0 · esqueleto FastAPI
    02-12 : Contrato y datos de ejemplo
          : Prometheus y frontend de Salud
          : Kit de arranque para el equipo
          : Fases 3-6 · datos reales
    03-12 : Depuración en vivo (reloj, SNR, tráfico)
          : Seguridad UE (PR #1) · Asistente
    07-12 : Asistente con Ollama · filtro de alcance
    09-12 : Archify y refactor
          : Control del laboratorio con sudo · varios UEs
          : Módulo Logs · Mapa · IPs · token
          : Asistente Edge-Cloud
    11-12 : Evidencias y trazabilidad
          : Idiomas ES/EN · pestaña Resumen
    13-12 : Rama proyecto-unificado · verificación con ECC (779 pruebas)
          : Refactor de complejidad · interfaz WCAG 2.2 · README guiado
          : Subpestañas y portada nueva
          : Usuarios simulados con el laboratorio real
```

## 4. Backend de Salud: contrato, ejemplo y rutas (Fases 0 y 1)

- **Fase 0:** FastAPI, ajustes `NEMOTEL_*` validados al arrancar, `/api/health` y `/api/salud/meta`.
- **Contrato (`schemas.py`):** `Metrica` = valor + unidad + estado + umbrales + hora + origen. Modelos para las cuatro tarjetas (gNB, Core, UEs, Host), la inspección del proceso, las comprobaciones y la tabla de UEs.
- **Datos de ejemplo corregidos:** la captura del diseño se contradecía (RAM al 91 % en «aviso» con crítico en 90 %; totales que no cuadraban). Hay pruebas que impiden incoherencias.
- **Rutas:** `meta`, `overview`, `process/{nombre}`, `ues`, `comprobaciones`, y después `snapshot?ventana=` y `POST /sync`.

## 5. Monitorización y datos reales (Fases 2 a 6)

```mermaid
sequenceDiagram
    participant N as Navegador
    participant R as salud/router
    participant C as collectors/real
    participant P as Prometheus
    participant G as gNB (WebSocket)
    participant K as Core (docker exec)
    loop cada segundo
        N->>R: GET /snapshot?ventana=15m
        alt lectura de hace menos de 1 s
            R-->>N: la misma lectura (coherente)
        else
            R->>C: construir todo
            par
                C->>P: PromQL (CPU, RAM, disco, procesos)
            and
                C->>G: última medición (UEs, SNR, BLER)
            and
                C->>K: métricas del SMF (UEs, sesiones)
            end
            C-->>R: bloques + estados + errores por bloque
            R-->>N: JSON
        end
    end
```

- **Fase 2:** Prometheus (24 h, cada 5 s, solo en `127.0.0.1`), `node_exporter` y `process-exporter`.
- **Fase 3:** umbrales en YAML y un evaluador puro; lo que no existe en el laboratorio (GPS, RRU, SFP+) es «No aplica».
- **Fase 4:** cuatro fuentes en **una misma lectura**; si falla un bloque, se dice en `errors` sin tumbar el resto.
- **Fases 5 y 6:** un `snapshot` por segundo, ventanas de 15 min, 1 h y 24 h, y `scripts/arrancar.sh`.
- **IPs y puertos por tarjeta (T21):** hechos en `feat/salud-ips` y unidos en `proyecto-unificado`.

## 6. Lo que solo apareció con el sistema real

| Síntoma | Causa | Arreglo |
|---|---|---|
| Casi todo «sin datos» | El reloj saltó hacia atrás; Prometheus descartaba las muestras «del pasado» | Ventana de muestras fuera de orden (30 min, luego 2 h) y una fila que lo detecta |
| Falso «gNB detenido» | `process-exporter` no reclasifica un proceso que hace `exec` desde un script | `--recheck` |
| SNR siempre vacío | Se leía el PUCCH (−99,9 con ZMQ) | Leer el PUSCH (≈3 dB) |
| UE «crítico» con el enlace bien | Umbrales pensados para radio real | Calibrados para ZMQ (aviso < 1 dB, crítico < −2 dB) |
| Tráfico «0,0 Mb/s» | Redondeo, caché del navegador y servidor sin reiniciar | 4 decimales, kb/s, `Cache-Control: no-cache` |
| Chip «Datos de ejemplo» siempre visible | `display:inline-flex` anulaba `[hidden]` | `[hidden]{display:none!important}` |
| 2 reinicios cuando hubo 1 | «Tiempo cero» de Go con el proceso parado | Filtrar `> 0` y leer el uptime de `/proc` |
| Core «un solo proceso» | Deducción equivocada al leer el compose | El core son el padre `5gc` y 11 procesos hijo |

**Lección:** casi ningún fallo importante lo detectaron las pruebas unitarias. Hizo falta probar con el laboratorio real y **mirar** la pantalla.

### El salto de reloj, explicado

```mermaid
sequenceDiagram
    participant RTC as Reloj al arrancar
    participant P as Prometheus
    participant NTP as NTP
    RTC->>P: muestras con hora 14:03 (adelantada 1 h)
    NTP->>RTC: corrige a 13:04
    RTC->>P: muestra de las 13:04
    P--xP: «más antigua que la última»: descartada
    Note over P: ciego hasta que el reloj alcance las 14:03
    Note over P: Arreglo: aceptar muestras hasta 2 h fuera de orden
```

Causa probable de fondo (no confirmada): arranque dual con Windows, que deja el reloj de hardware en hora local.

## 7. Frontend

- **Sin Node ni compilador:** módulos ES nativos servidos por el propio backend (sin CORS).
- **Diseño estricto** (`DESIGN.md`): rejilla de 4 px, sin sombras, tema claro y oscuro, dos ajustes de contraste para WCAG AA.
- **Seguro por construcción:** el DOM se crea con `textContent`; la API no puede inyectar HTML.
- **Estados de la interfaz:** carga, pausa (Espacio), reconexión, «Sin conexión» tras 3 fallos y fallo de una sola sección.
- **Idiomas ES/EN:** un traductor traduce lo que se pinta sin tocar los módulos; el idioma se recuerda en el navegador.
- **Pestaña Resumen:** qué está en marcha, plan de direcciones N2/N3/N6, última conexión del UE y avisos recientes.

## 8. Trabajo en equipo: kit de arranque, ramas e integración

- **Kit:** plantillas de módulo (backend y frontend), guía `docs/MODULOS.md`, `CODEOWNERS`, plantilla de pull request e integración continua con `pytest` (ya **en verde** en GitHub).
- **Cómo se reparte:** un módulo = una carpeta de backend + una de frontend + una rama. Lo compartido vive en `core/`.

### Dónde está cada cosa (integración real)

```mermaid
flowchart TB
    MAIN["main<br/>Salud base + Seguridad UE (PR #1)"]
    RES["feat/resumen · 711 pruebas<br/>Salud · Laboratorio · Logs · Seguridad UE trazable<br/>Token · Idiomas · Resumen"]
    ASI["feat/asistente · 474 pruebas<br/>+ tarjeta de estado + Edge-Cloud"]
    MAPA["feat/mapa · T23, T35"]
    IPS["feat/salud-ips · T21"]
    UNI["proyecto-unificado · 781 pruebas<br/>todo junto + correcciones ECC"]
    MAIN --> RES
    RES --> UNI
    ASI -- "2 commits (agente.py portado a mano)" --> UNI
    MAPA --> UNI
    IPS -- "choque solo en salud.css" --> UNI
    UNI -. "llevar a main" .-> MAIN
    style UNI fill:#d4edda,stroke:#2e7d32
```

| Tarea del plan | Qué | Estado |
|---|---|---|
| T12, T16 | Detección y acciones sobre UEs | Hecho |
| T15, T24 | «Levantar todo» y secuencia con tiempos | Hecho |
| T21 | IPs y puertos en Salud | Hecho, en `proyecto-unificado` |
| T23, T35 | Mapa y escenario configurable | Hecho, en `proyecto-unificado` |
| T25 | Logs y sesiones guardadas | Hecho |
| T32 | Validación en la VM | Preparado, falta probar |
| T36 / R7 | Token en acciones | Hecho |

## 9. Arquitectura y calidad del código

- **Archify:** vista general rehecha para `proyecto-unificado` (siete módulos, núcleo, `lab.sh` y Edge-Cloud) y los detalles de Salud, Seguridad UE, Asistente y Logs rehechos sobre el mismo código, con referencias a líneas de código verificadas. Análisis de código: 0 errores, 0 avisos y 13 notas, tras resolver los dos avisos iniciales (la complejidad 28 del recorte del contexto de Edge-Cloud y un ciclo de imports en Logs) (informe, sección 4.52).
- **Análisis → refactor:** de 12 a 4 hallazgos de complejidad (máxima de 31 a 16), sin cambiar el comportamiento (las pruebas pasaron de 429 a 462).
- **Segundo refactor (13-12, informe 4.53):** las 18 funciones con más ramas (13 de Python y 5 de JavaScript) pasan a tablas de despacho y funciones de una sola responsabilidad; Archify ya no encuentra ningún hallazgo de complejidad y las 779 pruebas pasan sin cambios.
- **Interfaz y usabilidad (13-12, informe 4.53):** escala tipográfica de 7 tamaños (antes 15), controles de al menos 24 px (WCAG 2.2), cabecera compacta en móvil con la pestaña activa visible y `README.md` reescrito como guía de cada pestaña. Se mantuvo el aspecto actual, elegido entre cuatro propuestas.
- **Subpestañas (13-12, informe 4.54):** cada pestaña muestra una cosa cada vez (Salud, Seguridad UE y Logs en 3-4 subpestañas, Asistente en dos), con su propia dirección (`#salud/laboratorio`); Resumen pasa a ser una portada con una frase de estado, 4 cifras y «Qué mirar ahora»; los atajos de teclado solo se ven con `?`. Ninguna función se quitó.
- **Usuarios simulados (13-12, informe 4.55):** cinco perfiles (primeriza, operador con teclado, gremlin del caos, tribunal escéptico y móvil) usan la consola con datos de ejemplo y con el laboratorio real y la puntúan (media de 7 a 7,4 sobre 10 antes de corregir). Lo más valioso salió con el laboratorio real: las pruebas escribían en el log real del portal (con una hora de más) y la portada contaba días de errores antiguos. Corregidos todos los hallazgos, con el visto bueno del usuario; 781 pruebas.
- **Campaña de 50 beta testers y mejoras SOLID/WCAG (14-12, informe 4.56):** 50 perfiles distintos evaluaron la consola con el Asistente integrado (media inicial 6,68/10, 402 hallazgos). Se corrigieron la pérdida de identidad del UE cuando `ue.log` supera 2 MB (`core/config_lab.py` + `seguridad_ue/identidad.py`), evidencias `ue.ue1`, `/favicon.ico`, aislamiento del log del portal en mock, filtro `[I]` de sesiones guardadas, gráficas en `24 h`, coherencia de `Resumen` con `Salud`, enlace `#contenido`, persistencia de filtros en la URL y `ETag` en Logs, comparador de políticas, `Mapa` interactivo con `<h1>`, mensaje claro del Asistente sin modelo, glosario 5G, traducción completa al inglés y contraste/foco/responsive WCAG 2.2 AA (**899 pruebas** en verde).
- **Deuda de estructura resuelta:** los dos clientes del WebSocket del gNB son ahora uno (`core/gnb_ws.py`). Queda: el Asistente importa esquemas de Seguridad UE.
- **Verificación con ECC (13-12, informe 4.51):** compilación, `mypy`, `ruff`, pruebas con cobertura (94 %), búsqueda de secretos, navegador a 375 px y cuatro revisiones. Corregido: `POST /modo` sin `proteger()`, enlaces simbólicos en evidencias, carpeta de estado de `lab.sh`, `nemotel.env` limitado a `NEMOTEL_*`, doble aprobación en el Asistente, Direcciones (500 y bloqueo), `?t=` del Mapa, foco y regiones vivas, contraste y desbordamiento en móvil.

```mermaid
flowchart LR
    V["verification-loop<br/>compila · tipos · lint · pruebas · secretos"] --> R
    B["browser-qa<br/>6 pestañas · consola · 375 px"] --> R
    S["security-reviewer"] --> R
    P["python + fastapi-reviewer"] --> R
    A["a11y-architect"] --> R
    R{"¿hallazgo<br/>confirmado?"} -- "sí y aprobado" --> C["corrección + prueba"]
    R -- "sí, demo o decisión del equipo" --> D["pendiente en el informe (sección 11)"]
```

## 10. Control del laboratorio

### El problema y las opciones

La versión inicial (en Seguridad UE) exigía **ejecutar toda la API como root**: cualquier fallo de cualquier módulo, incluido el modelo de IA, tendría privilegios de root.

| Opción | Idea | Por qué sí / por qué no |
|---|---|---|
| A. Todo como root | `sudo uvicorn` | Funciona, pero máxima superficie de ataque |
| B. `sudoers` | `NOPASSWD` para scripts fijos | Sencillo, frágil |
| C. systemd + polkit | Servicios y una regla de grupo | Recomendada para despliegue estable |
| D. Ayudante privilegiado | Socket Unix con lista cerrada | Controlable, más código |
| **F. Terminal + contraseña** | **Elegida por el administrador** | Sin root en la API; la contraseña no pasa por la web |

### Cómo funciona la opción elegida

```mermaid
sequenceDiagram
    actor A as Administrador
    participant W as Pantalla de Salud
    participant API as API (sin privilegios)
    participant T as Terminal del equipo
    participant S as scripts/lab.sh
    A->>W: «Reiniciar todo»
    W->>A: diálogo con consecuencias («se desconectarán 2 UEs»)
    A->>W: confirma
    W->>API: POST /api/laboratorio/acciones/reiniciar_todo (+ token)
    API->>T: abre terminal (lista de argumentos, sin shell)
    T->>S: ejecuta la acción
    S->>A: pide la contraseña de sudo (siempre: sudo -k)
    A->>S: la escribe en la terminal, no en la web
    S->>S: core → gNB (espera «gNB started» y N2) → UE (espera IP)
    S-->>API: estado.json + pasos.jsonl con evidencias
    API-->>W: progreso cada 1 s
    W-->>A: resultado y tiempo de cada paso
```

- **Secuencia con tiempos (T24):** cada paso con inicio, fin y evidencia (la línea de log o la orden). Un arranque completo dura unos 14–15 s.
- **Sesiones guardadas:** al parar se comprimen los logs en `Logs/old/<fecha_hora>/`.
- **Un solo control:** desde el PR #13, Seguridad UE ya no arranca nada; todo pasa por el módulo Laboratorio.

### Varios UEs y la limitación de ZMQ

```mermaid
flowchart LR
    subgraph HOY["Hoy: ZMQ punto a punto"]
        G1["gNB<br/>tx 2000 / rx 2001"] <--> U1[UE 1]
        U2[UE 2] -. "sin puerto libre" .-x G1
    end
    subgraph NECESARIO["Para varios UEs a la vez"]
        G2[gNB] <--> B["Broker GNU Radio<br/>(no instalado)"]
        B <--> V1["UE 1<br/>puertos propios"]
        B <--> V2["UE 2<br/>puertos propios"]
    end
    HOY == "solución" ==> NECESARIO
```

NEMOTEL ya distingue cada UE (por su `netns` y su línea de órdenes), y no reinicia el gNB si hay otros UEs conectados. **Pero la radio de varios UEs a la vez no se ha montado ni probado.**

## 11. Módulo Logs

```mermaid
flowchart LR
    F["gnb.log<br/>crece 15-20 MB/min"] --> I{"¿Primera lectura?"}
    I -- sí --> V["Leer solo la ventana final<br/>(hasta 48 MB)"]
    I -- no --> N["Leer solo los bytes nuevos"]
    V & N --> R{"¿Capa PHY/SCHED/MAC<br/>y ruido oculto?"}
    R -- sí --> D[Descartar sin interpretar]
    R -- no --> P[Interpretar: hora, capa, nivel]
    P --> AG["Agrupar repetidos ×N"]
    AG --> Q[Filtros rápidos]
    Q --> W["Misma consulta en la captura<br/>(tshark -Y filtro)"]
```

- **Dos vistas:** Registros (gNB, core, UEs, control y el propio portal) y Capturas (PCAP con `tshark` y el perfil «5G» de Wireshark de la instalación).
- **12 filtros de un clic** (registro del UE, autenticación, sesión PDU, RRC, NGAP…) que filtran a la vez los registros y la captura.
- **Evidencias:** cada afirmación de la aplicación enlaza a su línea exacta de log («Evidencia» → visor → Logs).
- **Problemas reales que destapó en un clic:** IPv6 rechazado en el UPF, un `FATAL` del core al reiniciar, `NGReset` y el gobernador de CPU que no está en `performance`.
- **Seguridad:** solo responde a un `Host` local (los logs contienen IMSI e IPs); `tshark` sin shell, con tiempo máximo y como mucho dos a la vez.

## 12. Módulo Seguridad UE

```mermaid
flowchart LR
    subgraph REGLAS["Factores de riesgo (puntos)"]
        R1["Exceso de subida vs. p95 del UE<br/>×3: 35 · ×6: 60"]
        R2["Tormenta de señalización<br/>5/min: 25 · 10/min: 40"]
        R3["Fallos de registro<br/>3/min: 30 · 6/min: 50"]
    end
    R1 & R2 & R3 --> SUM(("Suma<br/>0-100"))
    SUM --> N["< 25 · Normal"]
    SUM --> O["25-49 · Observación"]
    SUM --> S["50-74 · Sospechoso<br/>→ limitar a 1 Mb/s"]
    SUM --> C["≥ 75 · Crítico<br/>→ bloquear"]
    S & C --> OP{"Política del operador:<br/>solo avisar · semiautomática · automática"}
    style N fill:#d4edda
    style O fill:#fff3cd
    style S fill:#ffe0b2
    style C fill:#f8d7da
```

- **Explicable:** cada factor lleva sus **evidencias** (la muestra del gNB o las líneas exactas de `ue.log`), y el historial guarda qué motivó cada acción y la salida de cada orden.
- **Simulador de ataques** con iperf3: una inundación UDP de subida dispara la regla en segundos.
- **Limitaciones:** actúa solo sobre el UE del laboratorio; un ataque largo tarda de 30 a 70 s en detectarse porque la línea base lo «absorbe»; el modo automático aún no ejecuta acciones solo.

## 13. Módulo Asistente

```mermaid
flowchart TB
    Q[Pregunta del operador] --> F{"Filtro de alcance<br/>¿trata de la red?"}
    F -- no --> RX[Rechazo fijo]
    F -- sí --> AG["Agente · LangGraph<br/>qwen3.5:9b"]
    AG -- "lecturas" --> H["Herramientas: salud,<br/>seguridad_ue, laboratorio…"]
    H --> AG
    AG -- "¿cifras sin consultar?" --> CORR[Se le corrige una vez]
    CORR --> AG
    AG -- "propone acción" --> AP{{"Aprobación humana<br/>(interrupt)"}}
    AP -- aprueba --> EJ["El router ejecuta la ruta protegida<br/>(token + auditoría)"]
    AP -- rechaza --> NADA[No se hace nada]
    AG --> RESP[Respuesta + tarjeta de estado]
```

- **La IA propone; la persona aprueba.** El modelo nunca ejecuta nada: la acción la lanza el router tras la aprobación.
- **Protecciones:** filtro de alcance (6/6 rechazos, 8/8 válidas), corrección de datos inventados y aviso si la acción no la recomiendan las reglas.
- **Elección del modelo:** `qwen3.5:9b` sin razonamiento (9/9 en 21 s; con razonamiento, igual de preciso en 57 s).

### Continuo Edge-Cloud

```mermaid
flowchart LR
    P[Llamada al modelo] --> C{"Cloud<br/>¿responde?"}
    C -- sí --> RC[Responde Cloud]
    C -- no --> FG{"Fog<br/>¿responde?"}
    FG -- sí --> RF[Responde Fog]
    FG -- no --> E{"Edge<br/>(Ollama local)"}
    E --> RE[Responde Edge]
    RC & RF & RE --> H[(Historial común:<br/>el siguiente nivel recuerda la conversación)]
```

Probado cortando Cloud a mitad de conversación: Edge siguió y recordó lo dicho («la RAM del gNB, al 87 %»).

## 14. Seguridad del conjunto (defensa en capas)

```mermaid
flowchart TB
    A["1 · Solo desde el equipo<br/>origen y Host locales (frena el DNS rebinding)"] --> B["2 · Cabecera X-Nemotel<br/>(otra web no puede enviarla: CSRF)"]
    B --> C["3 · Token de acciones (R7)<br/>(otro programa o usuario del equipo no lo tiene)"]
    C --> D["4 · Lista cerrada de acciones<br/>sin texto libre ni shell"]
    D --> E["5 · Contraseña de sudo en una terminal<br/>(una persona delante del equipo)"]
    E --> F["6 · Auditoría<br/>quién, qué, cuándo, resultado y evidencia"]
```

## 15. Pendientes más relevantes

1. **Llevar `proyecto-unificado` a `main`** (ya reúne todas las ramas) mediante un pull request revisado, y **probar el Asistente con Ollama real**.
2. **Probar en el laboratorio real** las acciones con `sudo`, y validar en la VM (T32).
3. **Varios UEs:** broker de GNU Radio, alta de IMSI y puertos propios.
4. Que Salud distinga una **parada voluntaria** de una caída.
5. Seguridad UE para **cualquier UE**, no solo el del laboratorio.
6. Reloj al arrancar, **temperatura del SoC** (92-95 °C; 77-86 °C en la prueba del 13-12) y umbrales con carga real.
7. GitHub: protección de `main` y `CODEOWNERS`.
8. **Filtro por capas de Logs** que no recorta espacios (conservado en el refactor; corregirlo es una línea).
9. **Hallazgos de ECC sin tocar** (demo o decisión del equipo): `Host` local en todas las rutas, `/tmp/ue.log` por defecto, `shell=True` en las acciones, Edge-Cloud que repite a mitad de respuesta, Asistente con varios UEs y auditoría SQLite (informe, sección 11).

---

## 16. Guía para la memoria

### Estructura propuesta y de dónde sacar cada capítulo

| Capítulo | Contenido | Secciones del informe | Diagrama recomendado |
|---|---|---|---|
| 1. Introducción | Problema, objetivos, alcance (las 5 pestañas) | 1, 4.41 | Bloque 1 (red 5G) |
| 2. Estado del arte | srsRAN/OCUDU, Open5GS, Prometheus/Grafana, ZMQ, LLM locales y agentes | 4.17, 4.27, 12 | — |
| 3. Requisitos y planificación | Tareas T12-T36, riesgo R7, reparto por módulos | 4.50, 4.25 | Tabla de tareas (bloque 8) |
| 4. Diseño | Arquitectura modular, contrato primero, seis estados, seguridad en capas | 2, 4.9-4.11, 4.25, 4.44 | Bloques 2 y 14 |
| 5. Implementación | Un apartado por módulo: Salud, Laboratorio, Logs, Seguridad UE, Asistente, Resumen e idiomas | 4.28, 4.38-4.40, 4.42-4.47, 13 | Bloques 5, 10, 11, 12 y 13 |
| 6. Pruebas y validación | Pirámide de pruebas, verificación con el laboratorio, fallos reales, ECC | 4.24, 4.26, 4.29-4.36, 4.40.9-4.40.10 | Tabla del bloque 6 |
| 7. Resultados | Cifras (bloque «Cifras para recordar»), capturas de pantalla | 4.33, 4.36, 4.40.11 | — |
| 8. Conclusiones y trabajo futuro | Lecciones y pendientes | 11, 12 | Bloque 8 (integración) |
| Anexos | Instalación (`docs/INSTALAR.md`), guía de módulos, API | 8.2, 4.40.8 | — |

### Ideas fuerza para argumentar (con su prueba)

| Idea | Prueba en el proyecto |
|---|---|
| «Sin datos» nunca es «correcto» | Orden de estados; gNB parado → «sin datos», no «0,0 correcto» |
| Probar con el sistema real es imprescindible | Tabla del bloque 6: 8 fallos que las pruebas unitarias no vieron |
| Mínimo privilegio | Opción F: la API nunca es root; contraseña fuera de la web |
| IA con control humano | `interrupt()` + aprobación; filtro de alcance; corrección de cifras inventadas |
| Trazabilidad | Evidencias con fichero y número de línea en Logs, Seguridad UE y Laboratorio |
| Rendimiento con datos grandes | `gnb.log` de 41,9 MB en 0,16 s gracias a la lectura incremental |
| Trabajo en equipo sin pisarse | Descubrimiento automático de módulos, plantillas, CI, 15 pull requests |

### Uso de IA (para declararlo)

El desarrollo se hizo con ayuda de asistentes de IA (commits con `Co-Authored-By`, sesiones de Claude Code y revisores de ECC). El informe lo deja como punto abierto: **consultar la normativa de la universidad y declararlo** en la memoria.

---

## 17. Guía para la presentación (unos 15 minutos)

| # | Diapositiva | Mensaje (una frase) | Apoyo visual | Min |
|---|---|---|---|---|
| 1 | Título | NEMOTEL: una consola para operar un laboratorio 5G | Logo y captura de Resumen | 0,5 |
| 2 | El problema | Hoy hacen falta cinco terminales y saber leerlas | Foto o captura de `tmux` + Wireshark | 1 |
| 3 | La red en 30 segundos | UE, gNB y core, y qué son N2, N3 y N6 | Diagrama del bloque 1 | 1 |
| 4 | Arquitectura | Módulos independientes sobre un núcleo común | Diagrama del bloque 2 | 1,5 |
| 5 | Salud | Estado en tiempo real, calculado en el servidor | Captura + secuencia del bloque 5 | 1,5 |
| 6 | Lo que enseñó el laboratorio real | Los fallos importantes solo salen con datos reales | Tabla del bloque 6 (3 ejemplos) | 1,5 |
| 7 | Control seguro | Arrancar la red sin dar root a la web | Secuencia del bloque 10 | 1,5 |
| 8 | Logs y evidencias | 42 MB de log en 0,16 s y un clic hasta la línea culpable | Captura + diagrama del bloque 11 | 1,5 |
| 9 | Seguridad UE | Detectar, explicar y actuar | Diagrama del bloque 12 | 1,5 |
| 10 | Asistente | La IA propone, la persona aprueba | Diagrama del bloque 13 | 1,5 |
| 11 | Demo en vivo | Ver «Plan de demo» | Pantalla | 3 |
| 12 | Resultados | 781 pruebas (94 % de cobertura), refactor, verificación con ECC | Tabla de cifras + diagrama del bloque 9 | 0,5 |
| 13 | Conclusiones y futuro | Llevar a `main`, varios UEs, VM | Bloque 8 (integración) | 1 |

### Plan de demo (con plan B)

1. **Resumen** → qué está en marcha y el plan de direcciones.
2. **Salud** → pulsar 15 min / 1 h; señalar un aviso real (temperatura del SoC).
3. **Logs** → filtro «Registro del UE» → «Ver en la captura».
4. **Seguridad UE** → lanzar el simulador (UDP de subida) → el UE pasa a «sospechoso» → «Evidencia».
5. **Asistente** → «¿Cómo está la red?» (tarjeta de estado) → «Bloquea el UE más sospechoso» → tarjeta de aprobación → rechazar.
6. **Plan B** si el laboratorio falla: `scripts/arrancar.sh --mock` (todas las pestañas con datos de ejemplo coherentes) y capturas o vídeo grabados antes.

> Consejo: arrancar el equipo con antelación (el reloj puede ir adelantado al arrancar y Prometheus tarda en ver datos) y haber pasado ya la carrera de «UE antes que gNB» con «Reiniciar todo».

---

## 18. Preguntas probables del tribunal

| Pregunta | Respuesta corta |
|---|---|
| ¿Por qué no Grafana y ya está? | Grafana sigue para el análisis técnico; NEMOTEL añade estados interpretados, acciones con control, logs con evidencias e IA. |
| ¿Por qué sondeo cada 1 s y no WebSocket al navegador? | Un `snapshot` único ya es coherente y el sondeo basta; el empuje quedó aplazado a propósito. |
| ¿Qué pasa si el modelo de IA se equivoca? | No puede ejecutar nada: propone y una persona aprueba; además, cifras sin consultar se corrigen y las preguntas ajenas se rechazan. |
| ¿Es seguro arrancar la red desde una web? | La API no tiene privilegios; hay seis capas (bloque 14), y la última es la contraseña de `sudo` escrita en el propio equipo. |
| ¿Funciona con radio real? | Está probado con ZMQ. Los umbrales del diseño (SNR 15/8 dB) están guardados para radio real; los de ZMQ son una calibración. |
| ¿Y con varios UEs? | El control los distingue, pero ZMQ es punto a punto: falta el broker de GNU Radio. Es trabajo futuro. |
| ¿Cómo se ha validado? | 781 pruebas automáticas (94 % de cobertura), CI en GitHub, verificación contra el sistema (`df`, `ps`, `/proc`) y revisión con herramientas externas (ECC: seguridad, Python/FastAPI, accesibilidad y navegador). |
| ¿Por qué ese modelo de IA? | Comparativa con 9 preguntas fijas: `qwen3.5:9b` sin razonamiento acierta 9/9 en 21 s y cabe en 8 GB de GPU. |
| ¿Por qué la detección por reglas y no aprendizaje automático? | Las reglas son explicables y dan evidencias; el aprendizaje automático necesitaría datos etiquetados que el laboratorio aún no tiene. |
