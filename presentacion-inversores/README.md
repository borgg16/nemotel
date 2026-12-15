# NEMOTEL — Presentación para Inversores (`13 min · 4 ponentes`)

Carpeta autocontenida con el **Pitch Deck `.pptx` editable** (inspirado en el vídeo demo de `video-pitch/`, incluyendo la animación orbital del logotipo y las 5 demos interactivas en vídeo embebidas) y la **guía completa de exposición de 13 minutos**.

## Contenido

- `NEMOTEL-Pitch-Inversores.pptx`: presentación panorámica `16:9` (16 diapositivas) generada con `PptxGenJS`, gráficos nativos editables (Mercado 2025–2030 y Proyección ARR Año 1–3), tablas comparativas, capturas Retina, vídeos de demo embebidos y notas del ponente en cada diapositiva.
- `GUION-PRESENTACION-13MIN.md`: guion completo de 13 minutos repartido exactamente en **3 min 15 s** por ponente (`Borja · Salud`, `Edison · Logs`, `Jacobs · Seguridad UE`, `Raúl · IA`), plan de demo A/B, **25 preguntas probables con respuestas por bloque** y fuentes verificadas.
- `assets/nemotel-logo-orbit.gif`: animación orbital continua a `24 fps` fiel a `video-pitch/src/components/NemoLogo.tsx` (para Portada y Cierre).
- `assets/nemotel-lockup-dark.png` y `assets/nemo-symbol-dark.png`: logotipos rasterizados en alta resolución con fondo transparente.
- `scripts/rasterize_logos.mjs`, `scripts/generate_logo_gif.mjs` y `scripts/build_deck.mjs`: scripts reproducibles para regenerar gráficos y el `.pptx`.
- `preview/slide-01.png` … `slide-16.png`: capturas de control visual generadas con LibreOffice + `pdftoppm`.

## Comandos útiles

```bash
cd presentacion-inversores

# Regenerar logotipos PNG y el GIF animado orbital del logo
npm run logos

# Reconstruir NEMOTEL-Pitch-Inversores.pptx
npm run build

# Generar vistas previas PNG de las 16 diapositivas
npm run preview
```

> **Nota para PowerPoint / Keynote / Google Slides:** al abrir `NEMOTEL-Pitch-Inversores.pptx` en PowerPoint o Keynote, tanto el satélite orbital del logo (`nemotel-logo-orbit.gif`) como las 5 demos interactivas (`▶ Demo en vídeo`) se reproducen dentro de la propia diapositiva. En visor estático PDF o LibreOffice headless se muestra la carátula Retina nítida de cada vídeo.
