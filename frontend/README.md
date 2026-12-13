# Frontend de NEMOTEL

Interfaz web hecha con HTML, CSS y JavaScript nativo (módulos ES). **No necesita Node ni compilar nada**:
el servidor del backend la sirve desde la raíz.

```bash
cd backend && source .venv/bin/activate && uvicorn app.main:app --reload
```

Después, abrir <http://127.0.0.1:8000/>. Editar un fichero de `frontend/` y recargar el navegador basta.

La referencia visual estricta es `design/stitch/5g_noc_precision_console/DESIGN.md`.

## Estructura

```
frontend/
├─ index.html          Esqueleto: barra lateral, cabecera y zona de contenido
├─ css/
│  ├─ tokens.css       Colores, tipografías y radios del diseño (temas oscuro y claro)
│  ├─ base.css         Reinicio, tipografía y utilidades
│  ├─ shell.css        Barra lateral, cabecera y distribución general
│  ├─ components.css   Botones, insignias, tablas, barras, mensajes de estado
│  └─ salud.css        Pantalla de Salud
├─ assets/             Logotipo NEMO / NEMOTEL
└─ js/
   ├─ main.js          Arranque y enrutado por módulos (#salud, #logs…)
   ├─ config.js        Ajustes (dirección de la API, URL de Grafana…)
   ├─ core/            api, stream, store, dom, iconos, formato, estados, tema, estilos
   ├─ shared/          Componentes que usa más de un módulo
   ├─ shell/           Cabecera, barra lateral, atajos de teclado, avisos
   └─ modules/         Una carpeta por pestaña
```

## Cómo se conecta todo

```
API ──fetch cada 1 s──► core/stream.js ──evento "data"──► modules/salud/index.js
                                                              │
                          pinta ◄─────────────────────────────┤
                (banner, cards, process, checks, ues)         │
                                                              ▼ publica
                                                         core/store.js
                                                  (aviso global, topología,
                                                   conexión, meta, datos de ejemplo)
                                                      │              ▲
                                                      ▼              │ escribe
                                       shell/header.js · shell/sidebar.js
                                                  (pausa, gNB, tema)
```

- `core/api.js` es el único fichero que conoce las rutas de la API.
- `core/stream.js` es el único que decide cuándo se piden datos. En la Fase 5 se cambiará por un WebSocket
  sin tocar a quien lo usa: los eventos son los mismos.
- `core/store.js` es el tablón común. La cabecera y la barra lateral nunca piden nada a la API: leen del store.
- Todo texto entra con `textContent` (`core/dom.js`). No se usa `innerHTML` con datos; una prueba lo vigila.

## Añadir un módulo (pestaña)

1. Lo más rápido: copiar `js/modules/_plantilla/` a `js/modules/<id>/` (es un ejemplo que funciona y no es una pestaña).
   O crear `js/modules/<id>/index.js` desde cero, que exporte por defecto:

   ```js
   export default {
     styles: ["css/<id>.css"], // opcional: hojas de estilo propias, las carga main.js antes de mount
     mount(container, { store, toast }) {
       // dibujar dentro de `container`
       return { unmount() { /* parar temporizadores y suscripciones */ } };
     },
   };
   ```

2. Añadir una línea en `js/modules/registry.js`:

   ```js
   { id: "logs", title: "Logs", shortcut: "l", loader: () => import("./logs/index.js") },
   ```

3. Reutilizar los componentes de `js/shared/` y las clases de `css/components.css` en lugar de inventar estilos.
4. Si el módulo necesita estilos propios, crear `css/<id>.css` y declararlo en `styles` (paso 1). **No se edita `index.html`.**
5. La guía completa del equipo, con el flujo de ramas y pull requests, está en `docs/MODULOS.md`.

Las cuatro pestañas (Salud, Logs, Seguridad UE y Asistente) tienen ya su pantalla. Para un módulo nuevo,
`js/shared/pendiente.js` sirve de vista provisional «en desarrollo» hasta que tenga su `index.js`.

## Pruebas

Las comprobaciones automáticas están en `backend/tests/test_frontend.py` y no necesitan Node:

- la interfaz se sirve y la API sigue funcionando,
- todos los `import` de `js/` apuntan a ficheros que existen,
- cada módulo del registro tiene su `index.js`,
- ningún fichero inserta HTML con datos (solo `icons.js` asigna `innerHTML`, con constantes propias).

```bash
cd backend && pytest
```
