# NEMOTEL — Vídeo Pitch para Inversores (Remotion · ES / EN)

Proyecto completo y autocontenido del vídeo de presentación estilo *Apple Keynote* para NEMOTEL en **español** (`NemotelPitch`, `1920 × 1080`, `30 fps`, `123,46 s`) e **inglés** (`NemotelPitchEn`, `1920 × 1080`, `30 fps`, `111,45 s`) con **demos interactivas grabadas en vivo** sobre la app, capturas Retina y locución neuronal en ambos idiomas.

## Contenido de la carpeta

- `GUION.md` / `GUION-EN.md`: guion completo de producción por actos en español e inglés (hook, narrativa, métricas verificadas y locución).
- `scripts/capture_app.mjs`: arranca temporalmente el backend NEMOTEL (`--mock`), abre Chrome a `1920 × 1080` (`deviceScaleFactor: 2` → `3840 × 2160`) y guarda las 11 capturas reales en `public/captures/` (o `public/captures-en/` con `--lang=en`).
- `scripts/record_demos.mjs`: convierte las capturas estáticas a `2560 × 1440` (`*-2560.jpg`) y graba 5 demos interactivas en vivo (`1920 × 1080`, `30 fps`, `H.264`) en `public/demos/` (o `public/demos-en/` con `--lang=en`) con cursor estilo Keynote y clics reales sobre la interfaz (`Navegación`, `Seguridad UE + Evidencia`, `Logs + Wireshark`, `Mapa` y `Asistente Edge-Cloud con doble confirmación`).
- `scripts/generate_audio.py`: genera las 6 pistas de locución (`es-ES-AlvaroNeural` con `--lang es`, `en-US-AndrewNeural` con `--lang en` mediante `edge-tts`), sintetiza la pista ambiental estéreo `ambient_bed.wav` y mide los tiempos exactos con `ffprobe` para escribir `src/audio-manifest.json` y `src/audio-manifest-en.json`.
- `src/`: escenas en React/TypeScript para Remotion (`Act1Hook` … `Act6Close`) parametrizadas mediante `src/copy.ts` (`es` / `en`), reproducción nativa por hardware con `<OffthreadVideo>`, paleta oficial de `frontend/css/tokens.css` y logotipo animado desde `design/logo/react/NemoLogo.tsx`.
- `out/nemotel-investor-pitch.mp4` y `out/nemotel-investor-pitch-en.mp4`: vídeos maestros renderizados (`H.264` CRF 18 + `AAC` 48 kHz; ignorados en Git para mantener el repositorio ligero y regenerables con `npm run build` / `npm run build:en`).
- `out/preview/` y `out/preview-en/`: fotogramas de control extraídos de cada acto y de las demos.

## Comandos

```bash
cd video-pitch

# Versión en español
npm run capture
npm run demos
npm run audio
npm run build

# Versión en inglés
npm run capture:en
npm run demos:en
npm run audio:en
npm run build:en

# Estudio interactivo de Remotion (incluye NemotelPitch y NemotelPitchEn)
npm run studio
```
