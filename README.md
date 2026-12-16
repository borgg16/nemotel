<div align="center">

<img src="presentacion-inversores/assets/nemotel-logo-orbit.gif" alt="NEMOTEL Logo Animado" width="460" />

<h3>El sistema operativo visual para operar, proteger y automatizar redes 5G privadas</h3>

<p>
  Consola NOC unificada sobre <strong>OCUDU gNB</strong> · <strong>Open5GS Core</strong> · <strong>srsUE</strong> · <strong>ZeroMQ / RF</strong><br/>
  Observabilidad en tiempo real · Trazabilidad Wireshark · Seguridad UE explicable (NIS2) · Asistente IA soberano Edge–Fog–Cloud
</p>

<p>
  <a href="https://github.com/borgg16/nemotel/actions/workflows/pruebas.yml"><img src="https://github.com/borgg16/nemotel/actions/workflows/pruebas.yml/badge.svg?branch=main" alt="CI Pruebas" /></a>
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/5G_SA-Open5GS_%C2%B7_OCUDU_%C2%B7_srsUE-6C5CE7" alt="5G SA" />
  <img src="https://img.shields.io/badge/Tests-932_%C2%B7_93%25_cov-199E70" alt="Tests 932 · 93% cobertura" />
  <img src="https://img.shields.io/badge/WCAG_2.2-AA_%C2%B7_ES%2FEN-3987E5" alt="WCAG 2.2 AA ES/EN" />
  <img src="https://img.shields.io/badge/Seguridad-Zero--Root_Web-D95926" alt="Zero-Root Web" />
</p>

<p>
  <a href="#capacidades-clave">Capacidades</a> ·
  <a href="#video-teasers-y-demos">Video Teasers</a> ·
  <a href="#arquitectura-y-diagramas">Arquitectura</a> ·
  <a href="#los-6-modulos-de-la-consola">Módulos</a> ·
  <a href="#inicio-rapido-en-2-minutos---mock">Inicio Rápido</a> ·
  <a href="#despliegue-con-el-laboratorio-5g-real">Laboratorio Real</a> ·
  <a href="#pruebas-y-validacion-real">Pruebas</a> ·
  <a href="#equipo-y-documentacion">Equipo</a>
</p>

<br/>

<img src="video-pitch/public/captures/01-resumen-2560.jpg" alt="NEMOTEL · Vista Resumen de la Consola NOC 5G" width="96%" />

</div>

---

## ¿Qué problema resuelve NEMOTEL?

Operar una red 5G privada basada en stacks abiertos (**OCUDU + Open5GS + srsUE**) suele exigir saltar entre ocho terminales a las 3 de la mañana: `tmux` del gNB, `docker logs` del core, Grafana/Prometheus para métricas crudas y volcados manuales con `tshark`. El gNB habla en `C-RNTI`, el core en sesiones PDU y los ficheros en `IMSI`, sin ningún puente ni trazabilidad ante auditorías **NIS2**.

**NEMOTEL** sustituye esa fragmentación por **una única consola web nativa** (`~250 ms` de carga, sin paso de compilación en runtime) donde cada afirmación tiene su **evidencia exacta** (línea de log, muestra de métrica o comando ejecutado) y la API web **jamás corre como `root`**.

---

## Capacidades clave

| Pilar | Qué aporta NEMOTEL | Cifra / Evidencia real |
|---|---|---|
| **Una sola verdad en servidor** | Contratos **Pydantic** estrictos y escala de **6 estados** (`ok`, `warning`, `serious`, `critical`, `nodata`, `na`). «Sin datos» nunca se pinta en verde. | Snapshot atómico cada **`1 s`** desde 4 fuentes |
| **Lectura de logs + Wireshark** | Lectura incremental por *offset* en bytes, descarte temprano de ruido PHY/SCHED y **12 filtros rápidos** sincronizados con `tshark -Y`. | **`41,9 MB`** de `gnb.log` leídos en **`0,16 s`** |
| **Seguridad UE explicable** | Puntuación **`0–100`** en 3 reglas auditables (exceso de subida vs p95, tormenta de señalización y fallos de registro) + simulador `iperf3`. | Evidencia al byte en SQLite + contención `tc tbf` |
| **Control sin `root` (6 capas)** | Host local, cabecera `X-Nemotel`, token `0600` (`R7`), lista cerrada de acciones, terminal presencial `sudo -k` (`scripts/lab.sh`) y auditoría. | Arranque completo en **9 pasos** (`~15 s`) |
| **Asistente IA soberano** | Grafo **LangGraph** con filtro de alcance, failover **`Cloud → Fog → Edge`** (`qwen3.5:9b` en Ollama local), verificación y `interrupt()` humano. | **`0`** acciones ejecutadas sin aprobación |
| **Demo y portabilidad total** | Modo **`--mock`** coherente sin hardware y configuración declarativa única (`nemotel.env`) para Linux nativo o VM (`8 vCPU / 8 GB`). | Arranque demo en **`< 2 min`** · **ES / EN** · **WCAG 2.2 AA** |

---

## Video Teasers y Demos

> Haz clic en cualquier tarjeta para abrir o descargar el clip `.mp4` grabado directamente sobre la consola funcionando:

<table>
  <tr>
    <td align="center" width="33%">
      <a href="video-pitch/public/demos/demo-01-navegacion.mp4">
        <img src="video-pitch/public/captures/02-salud-estado-2560.jpg" alt="Teaser Salud y Navegación" width="100%" />
      </a>
      <br/>
      <strong>1. Salud, Conexión y Laboratorio</strong><br/>
      <sub>Snapshot 1 s · 4 tarjetas · Arranque en 9 pasos</sub><br/>
      <a href="video-pitch/public/demos/demo-01-navegacion.mp4">▶ Ver teaser (`demo-01-navegacion.mp4`)</a>
    </td>
    <td align="center" width="33%">
      <a href="video-pitch/public/demos/demo-02-seguridad.mp4">
        <img src="video-pitch/public/captures/05-seguridad-ues-2560.jpg" alt="Teaser Seguridad UE Explicable" width="100%" />
      </a>
      <br/>
      <strong>2. Seguridad UE Explicable (0–100)</strong><br/>
      <sub>Simulador `iperf3` · Evidencia · Contención</sub><br/>
      <a href="video-pitch/public/demos/demo-02-seguridad.mp4">▶ Ver teaser (`demo-02-seguridad.mp4`)</a>
    </td>
    <td align="center" width="33%">
      <a href="video-pitch/public/demos/demo-03-wireshark.mp4">
        <img src="video-pitch/public/captures/09-logs-capturas-2560.jpg" alt="Teaser Logs y Wireshark" width="100%" />
      </a>
      <br/>
      <strong>3. Logs y Capturas Wireshark</strong><br/>
      <sub>41,9 MB en 0,16 s · 12 filtros · Árbol `tshark -V`</sub><br/>
      <a href="video-pitch/public/demos/demo-03-wireshark.mp4">▶ Ver teaser (`demo-03-wireshark.mp4`)</a>
    </td>
  </tr>
  <tr>
    <td align="center" width="33%">
      <a href="video-pitch/public/demos/demo-04-mapa.mp4">
        <img src="video-pitch/public/captures/10-mapa-2560.jpg" alt="Teaser Mapa Interactivo" width="100%" />
      </a>
      <br/>
      <strong>4. Mapa Interactivo de Planta</strong><br/>
      <sub>SVG offline · Ruta configurable YAML · Sincronía por reloj</sub><br/>
      <a href="video-pitch/public/demos/demo-04-mapa.mp4">▶ Ver teaser (`demo-04-mapa.mp4`)</a>
    </td>
    <td align="center" width="33%">
      <a href="video-pitch/public/demos/demo-05-asistente.mp4">
        <img src="video-pitch/public/captures/11-asistente-propuesta-2560.jpg" alt="Teaser Asistente IA Edge-Cloud" width="100%" />
      </a>
      <br/>
      <strong>5. Asistente IA Edge–Fog–Cloud</strong><br/>
      <sub>LangGraph · `interrupt()` humano · Auditoría SQLite</sub><br/>
      <a href="video-pitch/public/demos/demo-05-asistente.mp4">▶ Ver teaser (`demo-05-asistente.mp4`)</a>
    </td>
    <td align="center" width="33%">
      <a href="presentacion-inversores/NEMOTEL-Pitch-Inversores.pptx">
        <img src="presentacion-inversores/preview/slide-01.png" alt="Pitch Deck y Vídeo Keynote" width="100%" />
      </a>
      <br/>
      <strong>6. Pitch Keynote (ES / EN) + Deck</strong><br/>
      <sub>Remotion MP4 bilingüe · 16 slides · Guion 13 min</sub><br/>
      <a href="video-pitch/README.md">Vídeo Pitch</a> · <a href="presentacion-inversores/README.md">Presentación</a>
    </td>
  </tr>
</table>

> **Regenerar los vídeos pitch maestros (ES / EN):** los ficheros finales de >65 MB en `video-pitch/out/` se excluyen en `.gitignore` y se construyen en un comando desde [`video-pitch/`](video-pitch/README.md):
> ```bash
> cd video-pitch && npm install && npm run build     # o npm run build:en
> ```
> Guiones completos: [Guion ES](video-pitch/GUION.md) · [Script EN](video-pitch/GUION-EN.md) · [Guion Pitch 13 min](presentacion-inversores/GUION-PRESENTACION-13MIN.md).

---

## Arquitectura y diagramas

### 1. Cadena 5G SA, colectores y arquitectura modular

```mermaid
flowchart LR
    UE["UE (srsUE · netns ue1)"] -->|"Radio ZMQ / RF"| GNB["gNB (OCUDU · N2/N3)"]
    GNB -->|"NGAP SCTP 38412 / GTP-U 2152"| CORE["Core Open5GS (12 procesos Docker)"]

    CORE -->|"docker exec SMF/PCF"| COL["Colectores FastAPI (core/ + modules/)"]
    GNB -->|"WebSocket 172.19.1.1:8001"| COL
    PROM["Prometheus + node/process-exporter"] -->|"PromQL 5s / 24h"| COL
    LOGS["Logs y PCAP (gnb, ue, core)"] -->|"Offset + tshark -Y/-V"| COL

    COL -->|"Contratos Pydantic + Snapshot 1s"| UI["Frontend Web Vanilla (HTML/CSS/JS · 6 pestañas)"]
    UI <-->|"SSE + interrupt()"| IA["Asistente LangGraph (Edge-Fog-Cloud)"]
```

### 2. Defensa en 6 capas sin `root` en la web (`Opción F`)

```mermaid
flowchart LR
    WEB["Navegador (127.0.0.1:8000)"] -->|"1. Host local anti DNS-rebinding"| API["FastAPI sin privilegios"]
    API -->|"2. Cabecera X-Nemotel: 1 anti-CSRF"| TOK["3. Token 0600 en X-Nemotel-Token"]
    TOK -->|"4. Enum / lista cerrada sin shell"| TERM["5. Terminal presencial sudo -k (lab.sh / simular.sh)"]
    TERM -->|"6. Evidencia por paso"| AUD["Logs: pasos.jsonl + nemotel_control.log + SQLite"]
```

### 3. Continuo IA `Cloud → Fog → Edge` y guardarraíles

```mermaid
flowchart LR
    Q["Consulta del operador"] --> FILTRO["Filtro de alcance (rechaza fuera de dominio)"]
    FILTRO --> TIER{"Failover automático"}
    TIER -->|"Disponible"| CLOUD["Cloud (modelo grande)"]
    TIER -->|"Sin salida / error"| FOG["Fog (servidor de laboratorio)"]
    TIER -->|"Offline / fallback"| EDGE["Edge (Ollama local qwen3.5:9b)"]
    CLOUD & FOG & EDGE --> TOOLS["Herramientas solo lectura (Salud, Logs, Seguridad)"]
    TOOLS -->|"Propuesta de acción"| INT["interrupt() · Aprobación humana 2 clics"]
    INT -->|"Ruta protegida"| EXEC["Ejecución + Verificación + Auditoría SQLite"]
```

### Diagramas interactivos Archify (`architecture/`)

El repositorio mantiene un modelo estructural analizado con **Archify** (**0 errores, 0 avisos**):

- [`architecture/nemotel-arquitectura.html`](architecture/nemotel-arquitectura.html) — Vista general de módulos y `core/`.
- [`architecture/nemotel-salud.html`](architecture/nemotel-salud.html) · [`architecture/nemotel-logs.html`](architecture/nemotel-logs.html) · [`architecture/nemotel-seguridad-ue.html`](architecture/nemotel-seguridad-ue.html) · [`architecture/nemotel-asistente.html`](architecture/nemotel-asistente.html) — Detalle por módulo.
- [`architecture/nemotel-analisis.html`](architecture/nemotel-analisis.html) — Informe de dependencias y complejidad (regenerable con `architecture/analizar.sh`).

---

## Los 6 módulos de la consola

Cada pestaña se divide en **subpestañas** enrutadas por URL (`#pestana/subpestana`) para mostrar una sola cosa cada vez y conservar enlaces y foco de teclado:

| Pestaña | Subpestañas | Propósito |
|---|---|---|
| **Resumen** | *(vista única)* | Estado global en 10 s, 4 tarjetas clave, direcciones N2/N3/N6 y «Qué mirar ahora» con **Evidencia**. |
| **Salud** | `Estado` · `Laboratorio` · `Conexión y red` · `Detalle técnico` | Evaluación de gNB, Core (12 procesos), UEs y Host; control en 9 pasos; fases de registro; métricas `SNR`/`BLER`/`MCS`. |
| **Mapa** | *(vista única)* | Plano SVG offline configurable (`escenario.yaml`) con gNB fijo y UE sincronizado por reloj (`×1 / ×2 / ×4`). |
| **Seguridad UE** | `UEs` · `Simulador` · `Historial` · `Ajustes` | Motor explicable `0–100`, generador `iperf3`, políticas graduables, evidencias y contención (`tc tbf` / bloqueo). |
| **Logs** | `Registros` · `Capturas · Wireshark` · `Sesiones guardadas` | Lectura incremental ultrarrápida, 12 filtros con gemelo `tshark`, árbol `tshark -V` y archivo automático al parar. |
| **Asistente** | `Conversación` · `Auditoría` | Consultas en lenguaje natural, diagnóstico correlado y propuestas verificadas bajo aprobación humana. |

<details>
<summary><strong>Ver detalles y capturas por módulo</strong></summary>

#### Resumen y Salud (`Estado`, `Laboratorio`, `Conexión y red`, `Detalle técnico`)
- **Escala común de 6 estados** (`backend/app/core/estado.py`): `ok` (verde), `nodata` (gris — *pesa más que `ok`* para evitar falsos verdes), `warning` (ámbar), `serious` (naranja), `critical` (rojo) y `na` (*No aplica* — p. ej. `GPS/1PPS`, `RRU` o latencia `N3` en ZeroMQ).
- **Control en 9 pasos (`scripts/lab.sh`)**: arranca Core Open5GS → gNB OCUDU en `tmux` → espera `"gNB started"` → asociación N2 (`SCTP 38412`) → `netns ue1` → `srsUE` → IP `10.45.1.2` → ruta por defecto → `ping` túnel a `10.45.1.1`.
- Capturas: [Estado](video-pitch/public/captures/02-salud-estado-2560.jpg) · [Laboratorio](video-pitch/public/captures/03-salud-laboratorio-2560.jpg) · [Conexión y red](video-pitch/public/captures/04-salud-conexion-2560.jpg)

#### Seguridad UE (`UEs`, `Simulador`, `Historial`, `Ajustes`)
- **Tres reglas explicables (`0–100`)**: exceso de subida respecto al percentil 95 habitual ($\ge 2\,\text{Mb/s}$, piso $0{,}5\,\text{Mb/s}$; $\times 3 \rightarrow 35$ pts, $\times 6 \rightarrow 60$ pts), tormenta de señalización ($5/\text{min} \rightarrow 25$ pts, $10/\text{min} \rightarrow 40$ pts) y fallos repetidos de registro ($3/\text{min} \rightarrow 30$ pts, $6/\text{min} \rightarrow 50$ pts).
- **Clasificación y recomendación**: `< 25` Normal · `25–49` En observación · `50–74` Sospechoso (limitar a `1 Mb/s` con `tc tbf`) · `>= 75` Riesgo crítico (bloquear).
- **Políticas**: *Solo avisar*, *Semiautomática* (por defecto: requiere aprobación) o *Automática*. Simulador `iperf3` integrado (`scripts/simular.sh`).
- Capturas: [UEs](video-pitch/public/captures/05-seguridad-ues-2560.jpg) · [Visor de Evidencia](video-pitch/public/captures/06-seguridad-evidencia-2560.jpg) · [Políticas](video-pitch/public/captures/07-seguridad-politicas-2560.jpg)

#### Logs y Capturas Wireshark
- **Lectura incremental**: primer pase lee la ventana final (hasta `48 MB`) y luego solo los *bytes nuevos* desde el último *offset*, descartando capas ruidosas (`PHY`, `SCHED`, `MAC`, `FAPI`, `OFH`) antes de parsear y agrupando idénticos consecutivos (`×N`).
- **12 filtros rápidos gemelos**: aplican a la vez sobre los logs de texto y sobre `tshark -Y` (con perfil 5G pasado por línea de comandos, timeout `20 s`, máx. `2` procesos concurrentes y botón para copiar la orden exacta de Wireshark).
- Capturas: [Registros](video-pitch/public/captures/08-logs-registros-2560.jpg) · [Capturas PCAP](video-pitch/public/captures/09-logs-capturas-2560.jpg)

#### Mapa y Asistente IA
- **Mapa**: plano configurable `backend/app/modules/mapa/escenario.yaml` (`NEMOTEL_MAPA`), movimiento visual sincronizado por reloj (`GET /api/mapa/posicion?t=`), sin efecto sobre la radio ZeroMQ.
- **Asistente**: LangGraph + Ollama (`qwen3.5:9b` en local o niveles `Fog`/`Cloud` vía `NEMOTEL_FOG_OLLAMA_*` y `NEMOTEL_CLOUD_OLLAMA_*`). Comandos:
  ```bash
  ollama serve &
  ollama pull qwen3.5:9b
  ```
  Documentación completa de herramientas y evaluación: [`backend/app/modules/asistente/README.md`](backend/app/modules/asistente/README.md) y `scripts/evaluar_asistente.sh`.

</details>

---

## Inicio rápido en 2 minutos (`--mock`)

Ideal para probar toda la interfaz, el flujo de evidencias, el mapa, los logs y las demos sin necesidad de Docker ni hardware 5G. **Requisitos:** Python 3.11 o superior.

```bash
cd backend
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt
cd ..
scripts/arrancar.sh --mock
```

- Consola web: **<http://127.0.0.1:8000/>**
- Documentación OpenAPI (Swagger): **<http://127.0.0.1:8000/docs>**
- Comprobación de vida: **<http://127.0.0.1:8000/api/health>**
- Detener con `Ctrl+C` en la terminal.

---

## Despliegue con el laboratorio 5G real

Compatible con instalación **Linux nativa** (Debian 12/13, Ubuntu 22.04/24.04) o **máquina virtual** (`8 vCPU` y `8 GB RAM` recomendados; acceso remoto mediante túnel SSH a `127.0.0.1:8000`).

1. **Configurar variables de entorno** (solo lo que difiera de los valores por defecto):
   ```bash
   cp nemotel.env.example nemotel.env
   ~/nemotel/backend/app/modules/seguridad_ue/lab.sh config   # verifica rutas en verde/rojo
   ```
2. **Arrancar el portal y la pila de monitorización** (`Prometheus`, `node_exporter`, `process-exporter`):
   ```bash
   scripts/arrancar.sh
   ```
   *(Opcional para demos rápidas sin ventanas de contraseña: `sudo env NEMOTEL_SEGURIDAD_CONTROL=1 scripts/arrancar.sh`.)*
3. **Abrir la URL con token de sesión** que imprime el arranque en consola (`http://127.0.0.1:8000/#token=…`). El token se guarda con permisos `0600` en `~/.config/nemotel/token`.
4. **Arrancar el laboratorio 5G** desde **Salud → Laboratorio** o por CLI:
   ```bash
   scripts/lab.sh iniciar_todo        # también: parar_todo, reiniciar_todo, parar_ue ue1…
   ./deploy/verificar_fase2.sh        # verifica Prometheus (127.0.0.1:9091) y exporters
   scripts/parar.sh                   # detiene la pila de monitorización
   ```

<details>
<summary><strong>Plan de direcciones y puertos por defecto del laboratorio</strong></summary>

| Elemento | Dirección / Puerto | Uso |
|---|---|---|
| Host en puente Docker | `10.53.1.1` (`10.53.1.0/24`) | Extremo gNB de N2 y N3 |
| Core `open5gs_5gc` | `10.53.1.2` | AMF (`N2` NGAP/SCTP `38412`) y UPF (`N3` GTP-U/UDP `2152`) |
| Red de datos UE (`N6`) | `10.45.0.0/16` · GW `10.45.1.1` (`ogstun`) | Salida UPF con NAT |
| UE (`srsUE` en `netns ue1`) | `10.45.1.2` (`tun_srsue`) | IP asignada por el SMF en la sesión PDU |
| Radio ZeroMQ | `127.0.0.1:2000` / `2001` | Muestras I/Q DL / UL entre gNB y UE |
| WebSocket de métricas gNB | `ws://172.19.1.1:8001` | Métricas JSON por celda y por UE |
| Prometheus / Exporters | `127.0.0.1:9091` · `9100` · `9256` | Métricas host y procesos (`5 s`, `24 h`) |
| Grafana / **NEMOTEL** | `127.0.0.1:3300` · **`127.0.0.1:8000`** | Dashboards radio y Consola NOC + REST API |

Guía completa paso a paso (incluyendo instalación offline en VM): [`docs/INSTALAR.md`](docs/INSTALAR.md).

</details>

---

## Atajos de teclado y accesibilidad (WCAG 2.2 AA)

| Atajo | Acción |
|---|---|
| `g` luego `r` / `s` / `m` / `u` / `l` / `a` | Ir a Resumen, Salud, Mapa, Seguridad UE, Logs o Asistente |
| `Espacio` | Pausar o reanudar el refresco en vivo |
| `/` | Ir al buscador de Logs |
| `←` / `→` (`Inicio` / `Fin`) | Cambiar entre subpestañas con el foco en la barra |
| `↑` / `↓` | Seleccionar UE anterior / siguiente en Seguridad UE |
| `a` | Saltar al botón de acción recomendada del UE seleccionado |
| `?` / `Esc` | Abrir ayuda + glosario 5G / cerrar diálogos |

Contraste mínimo `4,5:1` en ambos temas (oscuro y claro), objetivos táctiles $\ge 24\times 24\text{ px}$, foco visible, soporte móvil sin scroll horizontal (`320–375 px`) y respeto de `prefers-reduced-motion`.

---

## Pruebas y validación real

```bash
cd backend
./.venv/bin/python -m pytest -q
```

- **Suite automatizada:** **932 pruebas** (**93 %** de cobertura de sentencias en backend) ejecutadas en GitHub Actions ([`.github/workflows/pruebas.yml`](.github/workflows/pruebas.yml)) usando *fixtures* grabados del laboratorio real, sin necesitar `sudo` ni red. Incluye comprobaciones estáticas del frontend (`backend/tests/js/` con `gjs` cuando está instalado).
- **Validación de experiencia y usabilidad:** campañas con 5 personas clave y **50 perfiles simulados** en navegador real (`32` contra laboratorio en vivo y `18` en `--mock`), dando lugar a pruebas de regresión específicas (`tests/test_mejoras_beta.py`).
- **Validado contra hardware y laboratorio real:** cazados y resueltos fallos ambientales reales como saltos de reloj NTP (ventana *out-of-order* de `2 h` en Prometheus), reclasificación de `gnb` tras `exec()` (`--recheck` en `process-exporter`), prioridad de `SNR PUSCH` frente a `PUCCH (-99.9)` en ZeroMQ y filtrado del timestamp negativo inicial de Go (`-62135596800`).

---

## Estructura del repositorio

```text
nemotel/
├─ backend/                     # API FastAPI y suite de 932 pruebas
│  ├─ app/
│  │  ├─ core/                  # entorno, config_lab, estado, evidencia, seguridad, gnb_ws
│  │  └─ modules/               # Auto-descubiertos bajo /api/<modulo>:
│  │                            # resumen, salud, laboratorio, mapa, seguridad_ue, logs, asistente (+ _plantilla)
│  └─ tests/                    # Pruebas unitarias, integración, fixtures reales y JS
├─ frontend/                    # Web nativa sin build step (HTML, CSS tokens, JS modular ES/EN)
├─ scripts/                     # arrancar.sh, parar.sh, lab.sh, simular.sh, nemotel-env.sh, evaluar_asistente.sh
├─ deploy/                      # compose.monitoring.yml (Prometheus, node_exporter, process-exporter)
├─ architecture/                # Modelos y diagramas interactivos Archify
├─ design/                      # Identidad visual, SVG del logo y guía DESIGN.md
├─ video-pitch/                 # Vídeo pitch Keynote en Remotion (ES/EN), demos .mp4 y capturas
├─ presentacion-inversores/     # Deck .pptx (PptxGenJS), assets animados y guion de 13 min
├─ docs/                        # INSTALAR.md y MODULOS.md
├─ informe.md                   # Memoria técnica detallada del desarrollo
└─ resumen-por-bloques.md       # Resumen estructurado por bloques
```

---

## Equipo y documentación

Desarrollado por el **Equipo NEMO** (*Vendor Team* para **PrivNet5**) en la asignatura **Arquitectura de Redes Móviles** — Máster en Telemática y Redes de Telecomunicaciones, **ETSI Telecomunicación, Universidad de Málaga**:

| Integrante | Responsabilidad principal |
|---|---|
| **Fernando Chiliquinga** | Dirección de proyecto, planificación, seguimiento y gestión de riesgos |
| **Francisco de Borja Morón Fernández** | Arquitectura e integración, API base, módulo **Salud**, control rootless y despliegue |
| **Jacob Pérez Wibe** | Interfaz UX/accesibilidad, **Mapa** y módulo **Seguridad UE** |
| **Raúl Vega Sánchez** | Colectores de procesos/logs, módulo **Logs**, **Asistente IA** y calidad/documentación |

### Documentación adicional

- [Guía de instalación nativa y en VM](docs/INSTALAR.md)
- [Guía de desarrollo modular](docs/MODULOS.md) y plantilla [`_plantilla`](backend/app/modules/_plantilla/README.md)
- [Guía de contribución](CONTRIBUTING.md)
- [Informe técnico completo (`informe.md`)](informe.md) · [Resumen por bloques](resumen-por-bloques.md)
- READMEs específicos: [Asistente IA](backend/app/modules/asistente/README.md) · [Seguridad UE](backend/app/modules/seguridad_ue/README.md) · [Mapa](backend/app/modules/mapa/README.md)
- Material de presentación: [Vídeo Pitch (`video-pitch/`)](video-pitch/README.md) · [Presentación Inversores (`presentacion-inversores/`)](presentacion-inversores/README.md)
- Diseño e identidad: [Logo (`design/logo/`)](design/logo/README.md) · [Sistema de diseño (`DESIGN.md`)](design/stitch/5g_noc_precision_console/DESIGN.md)
