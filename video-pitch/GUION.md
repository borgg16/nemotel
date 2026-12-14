# Guion de Producción — NEMOTEL (Pitch de Inversores · Estilo Apple Keynote)

- **Formato:** `1920 × 1080` · `30 fps` · `H.264` (`CRF 18`) + `AAC 48 kHz` estéreo · Demos grabadas en vivo (`1920 × 1080`, `30 fps`) y capturas Retina `3840 × 2160` (`*-2560.jpg` para renderizado rápido)
- **Identidad visual (Single Source of Truth de `frontend/css/tokens.css`):**
  - Lienzo: `#0d0d0d` · Superficie: `#1a1a19` · Baldosa: `#141413`
  - Tinta: `#f0efec` / `#c3c2b7` · Acento orbital: `#9085e9`
  - Entidades 5G: gNB `#3987e5` · Core `#d95926` · UE `#199e70` · Alerta `#fab219` · Crítico `#d03b3b`
  - Tipografía: `Inter` (titulares cinéticos y cuerpo) + `JetBrains Mono` (telemetría, comandos y cifras)
- **Métricas verificadas del producto (Single Source of Truth):**
  - Carga inicial: `~250 ms`
  - Pruebas automatizadas: `899` en verde
  - Accesibilidad: `WCAG 2.2 AA` (tema claro/oscuro, teclado, lector de pantalla, móvil)
  - Validación con usuarios: `50` perfiles evaluados (RAN, Core, Wireshark, SecOps, QA, accesibilidad)
  - Despliegue demo sin hardware (`--mock`): `< 2 min`
  - IA resiliente: Continuo `Cloud → Fog → Edge` con aprobación humana obligatoria

---

## Estructura por Actos y Locución Exacta

### Acto I · El Hook — *El punto ciego del 5G privado* (`act1_hook.mp3`)
- **Visual:** Pantalla negra `#0d0d0d`. Mosaico de 8 terminales oscuras escupiendo trazas `[PHY1-NR]`, `[MAC]`, `docker logs` y volcados `pcap` a gran velocidad mientras parpadea en rojo `Registration Reject`. Titular: **«Demasiado crítico para ir a ciegas.»** Las 8 terminales colapsan con física `spring()` hacia el punto luminoso `#9085e9` desplegando `<NemotelLockup />`.
- **Locución:**
  > *«Las fábricas, los puertos, los hospitales y la defensa están desplegando sus propias redes cinco ge privadas. Pero cuando algo falla a las tres de la mañana, operarlas sigue viéndose así. Ocho terminales abiertas, gigabytes de ruido radioeléctrico, y ningún puente entre la radio, el núcleo y la ciberseguridad. Hasta hoy. Esto es NEMOTEL.»*

### Acto II · Claridad en tres segundos — *De la complejidad al control* (`act2_clarity.mp3`)
- **Visual:** Demo en vivo interactiva (`demo-01-navegacion.mp4`: `#resumen` → `Salud` → `Conexión y red` → `Laboratorio`) combinada con capturas reales (`02-salud-estado-2560.jpg` → `03-salud-laboratorio-2560.jpg`) dentro de ventana Apple con sombra profunda e insignia flotante **«API sin root · Arranque verificado en 9 pasos»**.
- **Locución:**
  > *«NEMOTEL unifica la estación base, el core cinco ge y cada dispositivo conectado en una única consola web de precisión. En tres segundos sabes qué funciona, qué exige tu atención y dónde actuar. Y lo hace sin ejecutar jamás la web como superusuario: cada arranque y cada acción crítica están aislados por diseño y verificados paso a paso.»*

### Acto III · Seguridad explicable al byte — *Cero cajas negras* (`act3_security.mp3`)
- **Visual:** Demo en vivo `demo-02-seguridad.mp4` (`UE 4603 · Riesgo 90/100`, desglose `¿Por qué se marcó?` y apertura/cierre del modal `Evidencia`) → demo en vivo `demo-03-wireshark.mp4` (selección de paquetes en `#logs/capturas`, árbol `tshark -V`, filtro `nas-5gs || mac-nr` y copia de orden Wireshark) → captura `07-seguridad-politicas-2560.jpg` (comparador de las 3 políticas).
- **Locución:**
  > *«En infraestructura crítica, una alerta sin pruebas no sirve. Cuando un terminal satura o ataca la celda, NEMOTEL calcula su riesgo en tiempo real y desglosa exactamente qué reglas y umbrales se han disparado. En dos clics pasas de la anomalía a la línea exacta del registro y al paquete decodificado para Wireshark, conteniendo la amenaza con políticas graduables.»*

### Acto IV · «One More Thing…» — *Continuo Edge-Cloud con aprobación humana* (`act4_continuum.mp3`)
- **Visual:** Pausa dramática sobre negro: **«Pero aún falta algo.»** Diagrama animado `Cloud → Fog → Edge`: el nodo `Cloud` cae en rojo (`#d03b3b`) y la conexión salta automáticamente al nodo `Edge (Ollama local)`. Transición a la demo en vivo `demo-05-asistente.mp4` mostrando el chip `Edge` activo, doble clic de aprobación humana sobre **«Bloquear UE ue-4603»**, verificación en tiempo real (`VERIFICADA`) y respuesta final del asistente.
- **Locución:**
  > *«Pero aún falta algo. ¿Qué ocurre si cae la conexión exterior en mitad de una emergencia? En NEMOTEL vive un asistente sobre un continuo Cloud, Fog y Edge. Si cae la nube, conmuta automáticamente a un modelo local en el propio borde sin perder la conversación. Diagnostica la red y propone planes de acción, con una regla inquebrantable: ninguna inteligencia artificial toca tu red sin tu aprobación humana explícita.»*

### Acto V · El Foso Tecnológico — *Bento Grid Apple* (`act5_bento.mp3`)
- **Visual:** Bento Grid de 6 tarjetas animadas escalonadamente (`~250 ms` carga, `899` pruebas, `WCAG 2.2 AA`, `50` perfiles evaluados, `< 2 min` modo demo `--mock` con vídeo en vivo `demo-04-mapa.mp4` en la tarjeta del mapa, y `Edge-Fog-Cloud AI`).
- **Locución:**
  > *«Carga en doscientos cincuenta milisegundos. Casi novecientas pruebas automatizadas. Accesibilidad certificada, soporte bilingüe y un modo de simulación instantáneo para demostrar y vender el producto en dos minutos sin hardware físico.»*

### Acto VI · Cierre para Inversores (`act6_close.mp3`)
- **Visual:** `<NemotelLockup />` con órbita suave del satélite `#9085e9`, eslogan **«El sistema operativo visual para las redes 5G privadas.»** y stack técnico `Open5GS · OCUDU gNB · ZeroMQ / RF · Edge-Cloud AI`.
- **Locución:**
  > *«El cinco ge privado ya tiene la velocidad. Con NEMOTEL, por fin tiene el control.»*
