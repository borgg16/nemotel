# NEMOTEL

Consola web de operación para una red 5G privada de laboratorio: gNB **OCUDU**, core **Open5GS** y
uno o varios UEs **srsue** unidos por ZeroMQ. Desde un solo sitio se ve la salud de la red, se
vigila el comportamiento de cada UE, se leen los logs y las capturas, y se puede preguntar a un
asistente (modelos propios en un continuo Edge-Cloud) que propone acciones que siempre aprueba una persona.

Esta guía va de menos a más: primero se arranca con datos de ejemplo (no hace falta laboratorio),
luego se recorre cada pestaña y al final se explica cómo pasar al laboratorio real.

---

## Índice

1. [Primeros pasos en 2 minutos (datos de ejemplo)](#1-primeros-pasos-en-2-minutos-datos-de-ejemplo)
2. [La pantalla de un vistazo](#2-la-pantalla-de-un-vistazo)
3. [Guía de cada pestaña](#3-guía-de-cada-pestaña)
4. [Con el laboratorio real](#4-con-el-laboratorio-real)
5. [Atajos de teclado y accesibilidad](#5-atajos-de-teclado-y-accesibilidad)
6. [Pruebas](#6-pruebas)
7. [Arquitectura y análisis del código](#7-arquitectura-y-análisis-del-código)
8. [Estructura del repositorio](#8-estructura-del-repositorio)
9. [Más documentación](#9-más-documentación)

---

## 1. Primeros pasos en 2 minutos (datos de ejemplo)

Requisitos: Python 3.11 o superior. No hace falta Node, Docker ni el laboratorio.

```bash
cd backend
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt
cd ..
scripts/arrancar.sh --mock
```

Abre **<http://127.0.0.1:8000/>**. En la cabecera aparece la etiqueta «Datos de ejemplo»: todo lo
que ves está simulado (un gNB, el core, seis UEs, una ruta en el mapa, logs y una captura). Es la
forma más rápida de aprender a usar la consola sin riesgo.

- Documentación interactiva de la API: <http://127.0.0.1:8000/docs>
- Comprobación de vida: <http://127.0.0.1:8000/api/health>
- `Ctrl+C` en la terminal para pararlo.

> El mismo servidor (FastAPI) sirve la API y la interfaz; la interfaz es HTML, CSS y JavaScript sin
> compilar, así que no hay paso de construcción.

## 2. La pantalla de un vistazo

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Consola NOC  ARM-LAB  PLMN 00101  [estado global]   ● En vivo  ⏸ ☼ EN ? ⚙ 👤 │ ← cabecera
│ Resumen  Salud  Mapa  Seguridad UE  Logs  Asistente                          │ ← pestañas
│ Nodo gNB: [gnb0 ▾]   Ventana: [En vivo|15 min|1 h|24 h]                      │ ← filtros
├──────────────────────────────────────────────────────────────────────────────┤
│ Salud                                                                        │ ← título y qué
│ Cómo está cada pieza de la red, y desde dónde arrancarla o pararla.          │   se hace aquí
│ [Estado] [Laboratorio] [Conexión y red] [Detalle técnico]                    │ ← subpestañas
│                       contenido de la subpestaña elegida                     │
└──────────────────────────────────────────────────────────────────────────────┘
```

**Una cosa cada vez.** Cada pestaña se divide en **subpestañas** y solo se ve una a la vez, para no
abrumar con todos los datos de golpe. Cada subpestaña tiene su propia dirección (por ejemplo
`#salud/laboratorio`): se puede enlazar, guardar en marcadores y volver atrás con el navegador.

- **Estado global** (la píldora de color): resume lo peor que está pasando ahora, p. ej.
  «Aviso · RAM del gNB al 87 %». Verde = todo bien, ámbar = aviso, rojo = crítico.
- **En vivo / Actualizado hace…**: si los datos llegan. Si se corta la conexión lo dice aquí.
- **⏸ Pausar vista**: congela la pantalla para leer con calma; los datos se siguen recogiendo y al
  reanudar se pone al día.
- **☼** cambia entre tema oscuro y claro; **EN/ES** cambia el idioma.
- **?** abre la lista de **atajos de teclado**. Los atajos no se muestran junto a cada botón para
  no distraer: están todos en esa lista (también con la tecla `?`).
- **Ajustes** (⚙) y el **avatar** son marcadores de funciones futuras (aún no hay usuarios ni
  ajustes); no hacen nada todavía, a propósito.
- **Nodo gNB** y **Ventana** filtran lo que muestran las pestañas: «En vivo» sigue el tiempo real;
  15 min, 1 h y 24 h muestran el histórico.

En el móvil la cabecera se compacta y la pestaña y la subpestaña activas se desplazan solas a la vista.

## 3. Guía de cada pestaña

| Pestaña | Subpestañas |
|---|---|
| Resumen | — (una sola vista: la portada) |
| Salud | Estado · Laboratorio · Conexión y red · Detalle técnico |
| Mapa | — |
| Seguridad UE | UEs · Simulador · Historial · Ajustes |
| Logs | Registros · Capturas · Wireshark · Sesiones guardadas |
| Asistente | Conversación · Auditoría |

### Resumen — «¿todo bien o hay algo que mirar?»

Es la portada. En diez segundos dice si hay algo que hacer y lleva a donde se hace.

1. **Banda de estado**: una frase («Todo en orden», «Hay UEs que mirar», «Hay errores en los logs» o
   «El laboratorio está parado») y un botón con el siguiente paso (revisar los UEs, ver los logs,
   ir al control…).
2. **Cuatro cifras**: salud de la red, laboratorio, UEs y logs. Cada una es un enlace a la
   subpestaña donde se ve el detalle; el borde de color marca su estado. Con el laboratorio en
   marcha, la de logs cuenta **solo lo escrito desde que terminó el último arranque** (los logs
   guardan días de historia y el arranque deja errores normales); sin él, cuenta lo mismo que los
   contadores de la pestaña Logs. Con datos de ejemplo, la de laboratorio dice «Simulado».
3. **Qué mirar ahora**: como mucho cinco avisos, primero los UEs sospechosos y luego los errores de
   los logs. Cada UE lleva su botón **Evidencia (n)**, que abre exactamente las líneas que lo
   justifican. **Ver todo en Logs** lleva a la lista completa.
4. **¿Qué quieres hacer?**: accesos directos a las tareas más comunes (arrancar el laboratorio,
   probar la detección, buscar en los logs, preguntar al asistente).

### Salud — métricas y control del laboratorio

- **Estado**: el aviso global y una tarjeta por elemento (gNB, Core Open5GS, dispositivos UE,
  servidor host) con su color de estado, las métricas clave (RAM, CPU, disco, UEs registrados,
  sesiones PDU, bitrate, BLER, temperatura…), sus direcciones y las mini‑gráficas de tendencia,
  que siguen la ventana elegida arriba. Los umbrales de aviso y crítico están en el backend.
- **Laboratorio**: botones **Iniciar / Parar / Reiniciar** para toda la arquitectura o para el
  core, el gNB o un UE concreto. Cada acción abre una terminal en el equipo y pide la contraseña de
  `sudo` (la API no tiene privilegios), así que solo puede hacerlo quien la conozca. Solo con datos
  reales y sesión gráfica; el equivalente a mano es `scripts/lab.sh reiniciar_todo`. Mientras
  arranca, una línea de progreso muestra cada paso (gNB arrancado, N2, IP del UE…).
- **Conexión y red**: la **última conexión del UE** (los hitos del último registro: RRC,
  autenticación, sesión PDU, y en qué paso falló, con su evidencia) y las **direcciones e
  interfaces** (N2, N3, N6, radio ZMQ y métricas; las direcciones de cada pieza, plegadas).
- **Detalle técnico**: inspección del proceso del gNB (memoria, E/S, tiempo encendido), las
  **comprobaciones de salud** y los **UEs conectados en la celda** (alterna entre **Tabla** y
  **Gráficas**), y **Forzar sincronización**.

### Mapa — dónde está el UE

Plano del laboratorio con el gNB fijo y el UE recorriendo una ruta simulada. Debajo, la distancia
al gNB, el tramo y la vuelta. Los botones **×1 / ×2 / ×4** aceleran la animación y **Pausar** la
detiene. El plano y la ruta se cambian en `backend/app/modules/mapa/escenario.yaml` (ver su README).

### Seguridad UE — detectar y frenar un UE que se comporta mal

Arriba, junto al título, se ve siempre la **política activa** con un enlace para cambiarla. Junto a
la subpestaña **UEs** aparece cuántos hay que vigilar.

- **UEs**: la tabla de la celda (IP, riesgo, seguridad, caudal y registros). Pulsa un UE (p. ej.
  «UE 4603») para ver debajo su detalle. Con el teclado, `↑`/`↓` pasan de un UE a otro y `a` salta
  al botón de su acción recomendada:
  - **Subida frente a lo habitual**: la gráfica compara el caudal actual con su percentil 95
    habitual; la proporción dice cuántas veces lo supera.
  - **¿Por qué se marcó?**: los factores que dispararon la alerta, cada uno con su **Evidencia**.
  - **Recomendación**: **Bloquear**, **Volver a comprobar** o **Ir al control**. Las acciones con
    efecto real necesitan datos reales, el portal con `sudo` y `NEMOTEL_SEGURIDAD_CONTROL=1`; si
    falta algo, el botón explica qué.
- **Simulador**: para practicar. Elige dirección (subida/bajada), protocolo (UDP/TCP), caudal y
  duración, y pulsa **Iniciar simulación** (usa iperf3). En unos segundos el UE debería aparecer
  marcado en **UEs**: así se comprueba que la detección funciona.
- **Historial**: intentos de registro, eventos y acciones tomadas, y las **reglas de detección**.
- **Ajustes**:
  - **Política de mitigación**: **Solo avisar** (marca los UEs pero no propone acciones),
    **Semiautomático** (por defecto: propone la acción y espera a que un operador la apruebe) o
    **Automático** (la acción se aplicaría sola, visible en el historial y reversible).
  - **Configuración del laboratorio**: qué rutas, ejecutables y logs se han encontrado (útil
    cuando algo no aparece).

### Logs — registros, capturas y sesiones

- **Registros**: todas las líneas del gNB, el core, los UEs y el propio portal, en una lista.
  - **Filtros rápidos**: un botón que despliega los filtros de un clic, agrupados (diagnóstico,
    procedimientos y radio): «Errores y avisos», «Solo señalización», «Registro del UE», «Sesión
    PDU», «NGAP · N2», solo subida o bajada… Al elegir uno el menú se pliega y queda a la vista solo
    el filtro activo, con **Quitar filtro**. Filtran a la vez los registros y la captura.
  - Contadores por nivel (**Crítico / Grave / Aviso / Info**): pulsa uno para ver ese nivel o más grave.
  - Filtros por **fuente** y **capa**, y el buscador (tecla `/` para ir a él).
  - Al pulsar una línea se ve la **línea original** y los UEs según su consola.
- **Capturas · Wireshark**: los paquetes de la captura del laboratorio decodificados (protocolo,
  origen, destino, resumen), con los mismos filtros rápidos. Las capturas son los `.pcap` que
  escriben el gNB (`mac_enable`, `ngap_enable` en su sección `pcap`) y el UE; esos mismos ficheros
  se abren tal cual en Wireshark.
- **Sesiones guardadas**: cada vez que se para el laboratorio se archivan sus logs; aquí se
  consultan las sesiones anteriores (la casilla filtra las que tuvieron problemas).

### Asistente — preguntar en lenguaje natural

Un modelo de lenguaje que **consulta** Salud, Seguridad UE, el laboratorio, los logs y la configuración, y
puede **proponer** acciones, pero nunca ejecuta nada por su cuenta. Qué se puede hacer, cambiar y qué no:
`backend/app/modules/asistente/README.md`.

- **Conversación**:
  1. Escribe una pregunta o usa una sugerencia: «¿Cómo está el sistema?», «¿Hay algún UE
     sospechoso?», «¿Qué está en marcha en el laboratorio?», «Simula un ataque UDP de subida a 30 Mb/s».
  2. Si el modelo propone una acción, aparece una tarjeta con lo que haría y por qué. Pulsa
     **Aprobar y ejecutar** (se ejecuta con las mismas comprobaciones que Seguridad UE) o **Rechazar**.
     Después comprueba que ha surtido efecto (**Verificada**, **No verificada**…). Un cambio de
     configuración muestra el diff del fichero y se puede **Revertir**.
  3. **Nueva conversación** empieza de cero. Las preguntas que no tratan de la red se rechazan.
- **Auditoría**: todas las propuestas del asistente y qué se decidió con cada una.

Si dice «El asistente no está disponible», indica qué falta (dependencias, Ollama o el modelo) y
el botón **Reintentar** vuelve a comprobarlo. Para ponerlo en marcha:

```bash
ollama serve &               # en otra terminal
ollama pull qwen3.5:9b       # el modelo por defecto (debe admitir herramientas)
```

**Continuo Edge‑Cloud**: además del Ollama local (Edge) se pueden declarar un nivel Fog y uno
Cloud en `nemotel.env` (`NEMOTEL_FOG_OLLAMA_*` y `NEMOTEL_CLOUD_OLLAMA_*`, también con la API compatible
con OpenAI, p. ej. llama-swap); se usa el más alto disponible y, si cae, el siguiente, con la misma
conversación. Con Cloud o Fog hay además funciones avanzadas: cambios de configuración, planes de
varias acciones e informe de turno. Todas las variables están en `backend/app/modules/asistente/README.md`.
Para comprobar cómo responde cada nivel con los modelos reales: `scripts/evaluar_asistente.sh`.

## 4. Con el laboratorio real

1. **Configura** (solo lo que en tu equipo sea distinto de los valores por defecto):

   ```bash
   cp nemotel.env.example nemotel.env
   ```

   El fichero está comentado: usuario del laboratorio, carpeta `~/ARM` con `Config/` y `Logs/`,
   configuraciones del gNB y de cada UE (`ue_zmq*.conf`, una por UE), ejecutables, contenedores…
   Lo leen tanto el portal como `scripts/lab.sh`.

2. **Arranca el portal** con datos reales (levanta también Prometheus y los exporters en Docker):

   ```bash
   scripts/arrancar.sh
   ```

   El simulador de ataques no necesita nada más: al pulsar «Iniciar simulación» se abre una terminal que
   pide la contraseña de sudo, igual que al arrancar y parar el laboratorio. Para permitir también las
   acciones de Seguridad UE sobre los UEs (limitar, bloquear, liberar):

   ```bash
   sudo NEMOTEL_SEGURIDAD_CONTROL=1 scripts/arrancar.sh
   ```

3. **Abre el enlace con el token** que el portal escribe en la terminal al arrancar
   (`http://127.0.0.1:8000/#token=…`). La interfaz guarda el token en el navegador y lo envía en
   cada acción; sin él, las acciones se rechazan. Así, ni otra web ni otro usuario del equipo
   pueden disparar acciones. El token se guarda en `~/.config/nemotel/token` y se reutiliza.
   No lo compartas.

4. **Arranca el laboratorio** desde Salud → Laboratorio, o a mano:

   ```bash
   scripts/lab.sh iniciar_todo      # también: parar_todo, reiniciar_todo, parar_ue ue2…
   ```

5. Para parar la pila de monitorización: `scripts/parar.sh` (no toca el laboratorio).

Instalación detallada (nativo o máquina virtual, VM sin internet, problemas frecuentes):
[docs/INSTALAR.md](docs/INSTALAR.md). Monitorización: `./deploy/verificar_fase2.sh` comprueba
que Prometheus (<http://127.0.0.1:9091>) recibe datos; revisa que los nombres de proceso de
`deploy/process-exporter/config.yml` coinciden con los de tu equipo.

## 5. Atajos de teclado y accesibilidad

| Tecla | Qué hace |
|---|---|
| `g` y luego `r` / `s` / `m` / `u` / `l` / `a` | Ir a Resumen, Salud, Mapa, Seguridad UE, Logs o Asistente |
| `Espacio` | Pausar o reanudar la vista |
| `/` | Ir al buscador (en Logs) |
| `←` / `→` | Cambiar de subpestaña (con el foco en ellas; `Inicio` y `Fin`, a la primera y la última) |
| `↑` / `↓` | Pasar al UE anterior o siguiente (en la tabla de Seguridad UE) |
| `a` | Ir a la acción recomendada del UE elegido (bloquear, limitar…) |
| `?` | Abrir la lista de atajos (no se muestran en pantalla para no distraer) |
| `Esc` | Cerrar diálogos |

La interfaz sigue WCAG 2.2 AA: contraste de texto ≥ 4,5:1 en los dos temas, controles de al menos
24 px, foco visible con teclado, respeto de «reducir movimiento» y una escala tipográfica de siete
tamaños (nada por debajo de 11 px) definida en `frontend/css/tokens.css`.

## 6. Pruebas

```bash
cd backend
./.venv/bin/python -m pytest -q
```

Las pruebas del frontend (markdown del asistente y estado) están en `backend/tests/js/` y se
ejecutan desde las pruebas de Python cuando está instalado `gjs` (si no, se omiten). Las
pruebas automáticas de GitHub están en `.github/`.

## 7. Arquitectura y análisis del código

En `architecture/` hay diagramas interactivos hechos con Archify (se abren con doble clic):

- `nemotel-arquitectura.html`: vista general (núcleo común, los siete módulos y `scripts/lab.sh`);
  desde ella se entra al detalle de Salud, Logs, Seguridad UE y Asistente.
- `nemotel-analisis.html`: el análisis del código (módulos, dependencias, complejidad).
- `architecture/analizar.sh`: arranca Archify con el botón **Code Analysis** para volver a
  analizar el código de la rama activa (necesita Node.js y Archify).

## 8. Estructura del repositorio

```
nemotel/
├─ backend/           API en FastAPI
│  └─ app/
│     ├─ core/        Configuración, seguridad (token), WebSocket del gNB, utilidades comunes
│     └─ modules/     Un paquete por módulo, montado solo bajo /api/<módulo>:
│                     salud, mapa, seguridad_ue, logs, laboratorio, asistente (+ _plantilla)
├─ frontend/          Interfaz: index.html, css/ (tokens.css = colores y tipografía) y
│  └─ js/             main.js (enrutado #pestaña/subpestaña), core/ (estado, API), shell/
│                     (cabecera, atajos), shared/ (controles, subpestañas) y modules/<pestaña>/
├─ scripts/           arrancar.sh, parar.sh, lab.sh y el cargador de nemotel.env
├─ deploy/            Prometheus y exporters (Docker Compose)
├─ architecture/      Diagramas y análisis de Archify
├─ design/            Referencia visual (DESIGN.md, pantallas, logo)
├─ docs/              INSTALAR.md y MODULOS.md
├─ informe.md         Informe técnico del proyecto (decisiones, pruebas, pendientes)
└─ resumen-por-bloques.md  Resumen del informe por bloques
```

## 9. Más documentación

- [docs/INSTALAR.md](docs/INSTALAR.md): instalación en nativo o en una máquina virtual.
- [docs/MODULOS.md](docs/MODULOS.md): cómo crear un módulo nuevo (backend y pestaña).
- [CONTRIBUTING.md](CONTRIBUTING.md): ramas, convenciones y pull requests.
- README de cada módulo en `backend/app/modules/<módulo>/README.md`.
- [informe.md](informe.md): el detalle técnico de todo lo anterior.
- Diseño: `design/stitch/5g_noc_precision_console/DESIGN.md` y el logo en `design/logo/`.
