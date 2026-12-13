// Registro de módulos: una línea por pestaña. Es el único fichero común que hay que tocar
// para añadir un módulo nuevo.
//
// Contrato de un módulo (el index.js de su carpeta exporta por defecto):
//   { styles?: ["css/<id>.css"], mount(container, { store, toast }) → { unmount() } }
//   - styles (opcional): hojas de estilo propias; main.js las carga antes de llamar a mount.
//   - mount dibuja el módulo dentro de `container` y devuelve cómo deshacerlo.
//   - unmount debe parar temporizadores y suscripciones al store.
//   - La carpeta js/modules/_plantilla/ es un punto de partida que no está en esta lista.

export const MODULES = [
  { id: "resumen", title: "Resumen", shortcut: "r", loader: () => import("./resumen/index.js") },
  { id: "salud", title: "Salud", shortcut: "s", loader: () => import("./salud/index.js") },
  { id: "mapa", title: "Mapa", shortcut: "m", loader: () => import("./mapa/index.js") },
  { id: "seguridad-ue", title: "Seguridad UE", shortcut: "u", loader: () => import("./seguridad-ue/index.js") },
  { id: "logs", title: "Logs", shortcut: "l", loader: () => import("./logs/index.js") },
  { id: "asistente", title: "Asistente", shortcut: "a", loader: () => import("./asistente/index.js") },
];
