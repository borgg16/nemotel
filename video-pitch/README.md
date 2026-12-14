# NEMOTEL — Vídeo Pitch para Inversores (Remotion)

Proyecto completo y autocontenido del vídeo de presentación estilo *Apple Keynote* para NEMOTEL (`1920 × 1080`, `30 fps`, `123,46 s`) con **demos interactivas grabadas en vivo** sobre la app, capturas Retina y locución neuronal en español.

## Contenido de la carpeta

- `GUION.md`: guion completo de producción por actos (hook, narrativa, métricas verificadas y locución).
- `scripts/capture_app.mjs`: arranca temporalmente el backend NEMOTEL (`--mock`), abre Chrome a `1920 × 1080` (`deviceScaleFactor: 2` → `3840 × 2160`) y guarda las 11 capturas reales en `public/captures/`.
- `scripts/record_demos.mjs`: convierte las capturas estáticas a `2560 × 1440` (`*-2560.jpg`) y graba 5 demos interactivas en vivo (`1920 × 1080`, `30 fps`, `H.264`) en `public/demos/` con cursor estilo Keynote y clics reales sobre la interfaz (`Navegación`, `Seguridad UE + Evidencia`, `Logs + Wireshark`, `Mapa` y `Asistente Edge-Cloud con doble confirmación`).
- `scripts/generate_audio.py`: genera las 6 pistas de locución en español (`es-ES-AlvaroNeural` con `edge-tts`), sintetiza la pista ambiental estéreo `public/audio/ambient_bed.wav` y mide los tiempos exactos con `ffprobe` para escribir `src/audio-manifest.json`.
- `src/`: escenas en React/TypeScript para Remotion (`Act1Hook` … `Act6Close`), reproducción nativa por hardware con `<OffthreadVideo>`, paleta oficial de `frontend/css/tokens.css` y logotipo animado desde `design/logo/react/NemoLogo.tsx`.
- `out/nemotel-investor-pitch.mp4`: vídeo maestro renderizado (`H.264` CRF 18 + `AAC` 48 kHz, ~73 MB; ignorado en Git para mantener el repositorio ligero y regenerable con `npm run build`).
- `out/preview/`: fotogramas de control extraídos de cada acto y de las demos.

## Comandos

```bash
cd video-pitch

# 1. Regenerar capturas Retina desde la app actual
npm run capture

# 2. Grabar las 5 demos interactivas en vivo y generar los JPEG 2560x1440
npm run demos

# 3. Regenerar locución y cama musical
npm run audio

# 4. Abrir el estudio interactivo de Remotion para ajustar tiempos o zooms
npm run studio

# 5. Renderizar el MP4 final (1920x1080, 30 fps)
npm run build
```
