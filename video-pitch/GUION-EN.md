# Production Script — NEMOTEL (English Investor Pitch · Apple Keynote Style)

- **Format:** `1920 × 1080` · `30 fps` · `H.264` (`CRF 18`) + `AAC 48 kHz` stereo · Live interactive demos recorded directly from the app (`1920 × 1080`, `30 fps`) and Retina `3840 × 2160` captures (`*-2560.jpg` for fast rendering)
- **Total Duration:** `111.4 s` (`3,342` frames) · Composition ID: `NemotelPitchEn`
- **Voiceover:** `en-US-AndrewNeural` (`rate="+2%"`, `pitch="-1Hz"`) + warm minimal stereo synth bed (`audio-en/ambient_bed.wav`)
- **Visual Identity (Single Source of Truth from `frontend/css/tokens.css`):**
  - Canvas: `#0d0d0d` · Surface: `#1a1a19` · Tile: `#141413`
  - Ink: `#f0efec` / `#c3c2b7` · Orbital accent: `#9085e9`
  - 5G entities: gNB `#3987e5` · Core `#d95926` · UE `#199e70` · Warning `#fab219` · Critical `#d03b3b`
  - Typography: `Inter` (kinetic headlines & body) + `JetBrains Mono` (telemetry, commands & KPIs)
- **Verified Product Metrics (Single Source of Truth):**
  - Initial load: `~250 ms`
  - Automated tests: `899` passing
  - Accessibility: `WCAG 2.2 AA` (dark/light theme, keyboard, screen reader, mobile)
  - User validation: `50` beta-tester profiles (RAN, Core, Wireshark, SecOps, QA, accessibility)
  - Hardware-free demo mode (`--mock`): `< 2 min`
  - Resilient AI: `Cloud → Fog → Edge` continuum with mandatory human approval

---

## Act Breakdown & Exact Voiceover

### Act I · The Hook — *The private 5G blind spot* (`act1_hook.mp3`)
- **Visual:** `#0d0d0d` canvas. 8 scrolling terminals streaming `[PHY1-NR]`, `[MAC]`, `docker logs`, and `tshark` pcap traces while `Registration Reject` flashes critical red. Kinetic title: **"Too critical to fly blind."** The 8 terminals collapse with spring physics into the `#9085e9` orbital dot, revealing `<NemotelLockup />`.
- **Voiceover:**
  > *"Factories, ports, hospitals, and defense sites are deploying their own private 5G networks. Yet when something breaks at three in the morning, operating them still looks like this. Eight open terminals, gigabytes of radio noise, and zero bridge between radio, core, and cybersecurity. Until today. This is NEMOTEL."*

### Act II · Clarity in Three Seconds — *From complexity to control* (`act2_clarity.mp3`)
- **Visual:** Live interactive demo (`demos-en/demo-01-navegacion.mp4`: `#resumen` → `Health` → `Connection and network` → `Lab`) paired with English Retina captures (`captures-en/02-salud-estado-2560.jpg` → `captures-en/03-salud-laboratorio-2560.jpg`) inside a Keynote glass frame with floating badge **"Rootless API · 9-step verified startup"**.
- **Voiceover:**
  > *"NEMOTEL unifies the base station, the 5G core, and every connected device into one precision web console. In three seconds, you know what is healthy, what needs your attention, and where to act. And it never runs the web interface as root: every startup and critical action is isolated by design and verified step by step."*

### Act III · Byte-Level Explainable Security — *Zero black boxes* (`act3_security.mp3`)
- **Visual:** Live demo `demos-en/demo-02-seguridad.mp4` (`UE 4603 · Risk 90/100`, *"Why was it flagged?"* breakdown, and opening/closing `Evidence`) → live demo `demos-en/demo-03-wireshark.mp4` (packet clicks in `#logs/capturas`, `tshark -V` tree, `nas-5gs || mac-nr` filter, and copying the Wireshark command) → `captures-en/07-seguridad-politicas-2560.jpg` (3 graduated policy levels).
- **Voiceover:**
  > *"In critical infrastructure, an alert without proof is useless. When a device floods or attacks the cell, NEMOTEL scores its risk in real time and breaks down the exact rules and thresholds triggered. In two clicks, you jump from the anomaly straight to the exact log line and the decoded Wireshark packet, containing the threat with graduated policies."*

### Act IV · "One More Thing…" — *Edge–Cloud Continuum with Human Approval* (`act4_continuum.mp3`)
- **Visual:** Dramatic black pause: **"One more thing."** Animated `Cloud → Fog → Edge` topology diagram: `Cloud` goes `OFFLINE` in red (`#d03b3b`) and routes seamlessly to `LOCAL EDGE` (`Ollama on rack`). Transition to live demo `demos-en/demo-05-asistente.mp4` showing the active `Edge` chip, two-click human confirmation on **"Block UE ue-4603"**, verification status, and final assistant confirmation.
- **Voiceover:**
  > *"One more thing. What happens if your external link drops in the middle of an incident? Inside NEMOTEL lives an assistant running on a Cloud, Fog, and Edge continuum. When the cloud goes down, it automatically fails over to a local model right at the edge without losing the conversation. It diagnoses the network and proposes action plans, with one unbreakable rule: no AI ever touches your network without your explicit human approval."*

### Act V · The Engineering Moat — *Apple Bento Grid* (`act5_bento.mp3`)
- **Visual:** 6 staggered Bento Grid cards (`~250 ms` native initial load, `899` automated tests, `WCAG 2.2 AA` accessibility, `50` beta tester profiles, `< 2 min` Instant Demo Mode with live `<OffthreadVideo>` thumbnail `demos-en/demo-04-mapa.mp4`, and `Edge–Cloud` AI sovereignty).
- **Voiceover:**
  > *"Two hundred fifty milliseconds initial load. Nearly nine hundred automated tests. Certified accessibility, full bilingual support, and an instant simulation mode to demo and sell the product in two minutes without physical hardware."*

### Act VI · Investor Close (`act6_close.mp3`)
- **Visual:** `<NemotelLockup />` with gentle `#9085e9` orbital satellite, headline **"The visual operating system for private 5G networks."**, and tech stack `Open5GS · OCUDU gNB · ZeroMQ / RF · Edge–Cloud AI`.
- **Voiceover:**
  > *"Private 5G already has the speed. With NEMOTEL, it finally has control."*
