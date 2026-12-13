# NEMOTEL

Consola web de control para una red 5G privada de laboratorio (gNB OCUDU + Core Open5GS + UEs srsue).
Unifica cuatro módulos, cada uno en su pestaña:

| Pestaña | Estado | Rama de trabajo |
|---|---|---|
| Salud | En desarrollo | `main` |
| Logs | Hecho: registros y capturas con filtros rápidos (informe §4.40) | `logs` |
| Seguridad UE | Integrado | `feat/seguridad-ue` |
| Asistente | Hecho: consultas, diagnóstico con los logs, acciones con aprobación y verificación, cambios de configuración, planes y continuo Edge-Cloud (necesita al menos un nivel con Ollama o una API compatible con OpenAI; ver `backend/app/modules/asistente/README.md`) | `feat/asistente` |

## Estructura

```
nemotel/
├─ backend/        API en FastAPI. Un paquete por módulo en app/modules/
├─ frontend/       Interfaz web: una carpeta por pestaña (HTML, CSS y JavaScript sin compilar)
├─ deploy/         Pila de monitorización: Prometheus y exporters (Fase 2)
├─ design/         Referencia visual: DESIGN.md, pantallas y logo
├─ docs/           Guías: cómo desarrollar un módulo (MODULOS.md)
├─ .github/        Revisores (CODEOWNERS), pruebas automáticas y plantilla de pull request
├─ CONTRIBUTING.md Cómo colaborar (ramas, módulos, convenciones)
└─ README.md
```

## Configuración

Todo se configura con variables `NEMOTEL_*`, escritas en un fichero `.env` en la raíz del repositorio. El
backend lo carga al arrancar, así que vale igual con `scripts/arrancar.sh`, con `uvicorn` directamente y con
`sudo`. Lo que se pase en la línea de comandos tiene prioridad. El `.env` no se sube a Git (puede llevar
tokens); la plantilla, con todas las variables y sus valores por defecto, es `.env.example`:

```bash
cp .env.example .env      # deja el asistente con Edge = el Ollama local
```

## Arrancar el backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

- Documentación interactiva de la API: <http://127.0.0.1:8000/docs>
- Comprobación de vida: <http://127.0.0.1:8000/api/health>
- **Interfaz de NEMOTEL: <http://127.0.0.1:8000/>** (el mismo servidor sirve la API y la interfaz; no hace falta Node)

### Arranque con un solo comando

```bash
scripts/arrancar.sh          # datos reales: levanta la pila de monitorización y la API
scripts/arrancar.sh --mock   # datos de ejemplo: sin laboratorio ni Docker
scripts/parar.sh             # para la pila de monitorización (no toca el laboratorio)
scripts/evaluar_asistente.sh # evalúa el asistente contra cada nivel de Ollama del .env (modelos reales)
```

Fuente de datos: variable `NEMOTEL_SOURCE` (`mock` por defecto, `real` para el laboratorio). El backend corre
en el equipo, no en un contenedor, porque lee `/proc` y habla con Docker. El core, el gNB y el UE se arrancan aparte.

## Arquitectura

En `architecture/` hay un diagrama interactivo del proyecto (ábrelo con doble clic): `nemotel-arquitectura.html` es la vista general (con los módulos Laboratorio y Logs) y de ahí se entra al detalle de Salud, Logs, Seguridad UE y Asistente. Para usar el botón **Code Analysis**, que analiza el código Python del backend, ejecuta `architecture/analizar.sh` y abre la dirección que imprime (hace falta Node.js, la herramienta Archify y tener fusionados los tres módulos en la rama activa). Más detalle en la sección 4.34 del informe.

## Control del laboratorio

En la pantalla de Salud, el panel «Control del laboratorio» arranca, para y reinicia el core, el gNB, el UE o toda la arquitectura. Cada acción abre una terminal en el equipo y pide la contraseña de `sudo` (la API no tiene privilegios), así que solo puede hacerlo quien la conozca. Necesita datos reales y una sesión gráfica; también se puede ejecutar a mano: `scripts/lab.sh reiniciar_todo`. Admite varios UEs (una configuración `ue_zmq*.conf` por UE, cada una con su `netns`): `scripts/lab.sh parar_ue ue2`. Detalle en la sección 4.38 del informe.

## Probar

```bash
cd backend
pytest
```

## Monitorización (Fase 2)

Prometheus, `node_exporter` y `process-exporter` en contenedores. Con el laboratorio en marcha:

```bash
docker compose -f deploy/compose.monitoring.yml up -d
```

```bash
./deploy/verificar_fase2.sh
```

Prometheus queda en <http://127.0.0.1:9091>. Antes de arrancar, comprobad en `deploy/process-exporter/config.yml`
que los nombres de proceso coinciden con los de vuestro equipo (`ps -eo comm | sort -u | grep -E "gnb|srsue|5gc|mongod"`).

## Diseño

La referencia visual estricta es `design/stitch/5g_noc_precision_console/DESIGN.md`.
El logo (NEMO / NEMOTEL) está en `design/logo/`.
