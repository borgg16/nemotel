import argparse
import asyncio
import json
import math
import struct
import subprocess
import wave
from pathlib import Path

import edge_tts

PITCH_DIR = Path(__file__).resolve().parent.parent
FFPROBE_BIN = (
    PITCH_DIR
    / "node_modules"
    / "ffprobe-static"
    / "bin"
    / "linux"
    / "x64"
    / "ffprobe"
)

FPS = 30

PROFILES = {
    "es": {
        "voice": "es-ES-AlvaroNeural",
        "rate": "+3%",
        "pitch": "-2Hz",
        "audio_subdir": "audio",
        "manifest_name": "audio-manifest.json",
        "acts": [
            (
                "act1",
                "act1_hook.mp3",
                1.6,
                "Las fábricas, los puertos, los hospitales y la defensa están desplegando sus propias redes cinco ge privadas. "
                "Pero cuando algo falla a las tres de la mañana, operarlas sigue viéndose así. "
                "Ocho terminales abiertas, gigabytes de ruido radioeléctrico, y ningún puente entre la radio, el núcleo y la ciberseguridad. "
                "Hasta hoy. Esto es NEMOTEL.",
            ),
            (
                "act2",
                "act2_clarity.mp3",
                1.4,
                "NEMOTEL unifica la estación base, el core cinco ge y cada dispositivo conectado en una única consola web de precisión. "
                "En tres segundos sabes qué funciona, qué exige tu atención y dónde actuar. "
                "Y lo hace sin ejecutar jamás la web como superusuario: cada arranque y cada acción crítica están aislados por diseño y verificados paso a paso.",
            ),
            (
                "act3",
                "act3_security.mp3",
                1.4,
                "En infraestructura crítica, una alerta sin pruebas no sirve. "
                "Cuando un terminal satura o ataca la celda, NEMOTEL calcula su riesgo en tiempo real y desglosa exactamente qué reglas y umbrales se han disparado. "
                "En dos clics pasas de la anomalía a la línea exacta del registro y al paquete decodificado para Wireshark, conteniendo la amenaza con políticas graduables.",
            ),
            (
                "act4",
                "act4_continuum.mp3",
                1.6,
                "Pero aún falta algo. ¿Qué ocurre si cae la conexión exterior en mitad de una emergencia? "
                "En NEMOTEL vive un asistente sobre un continuo Cloud, Fog y Edge. "
                "Si cae la nube, conmuta automáticamente a un modelo local en el propio borde sin perder la conversación. "
                "Diagnostica la red y propone planes de acción, con una regla inquebrantable: ninguna inteligencia artificial toca tu red sin tu aprobación humana explícita.",
            ),
            (
                "act5",
                "act5_bento.mp3",
                1.2,
                "Carga en doscientos cincuenta milisegundos. Casi novecientas pruebas automatizadas. "
                "Accesibilidad certificada, soporte bilingüe y un modo de simulación instantáneo para demostrar y vender el producto en dos minutos sin hardware físico.",
            ),
            (
                "act6",
                "act6_close.mp3",
                2.6,
                "El cinco ge privado ya tiene la velocidad. Con NEMOTEL, por fin tiene el control.",
            ),
        ],
    },
    "en": {
        "voice": "en-US-AndrewNeural",
        "rate": "+2%",
        "pitch": "-1Hz",
        "audio_subdir": "audio-en",
        "manifest_name": "audio-manifest-en.json",
        "acts": [
            (
                "act1",
                "act1_hook.mp3",
                1.6,
                "Factories, ports, hospitals, and defense sites are deploying their own private 5G networks. "
                "Yet when something breaks at three in the morning, operating them still looks like this. "
                "Eight open terminals, gigabytes of radio noise, and zero bridge between radio, core, and cybersecurity. "
                "Until today. This is NEMOTEL.",
            ),
            (
                "act2",
                "act2_clarity.mp3",
                1.4,
                "NEMOTEL unifies the base station, the 5G core, and every connected device into one precision web console. "
                "In three seconds, you know what is healthy, what needs your attention, and where to act. "
                "And it never runs the web interface as root: every startup and critical action is isolated by design and verified step by step.",
            ),
            (
                "act3",
                "act3_security.mp3",
                1.4,
                "In critical infrastructure, an alert without proof is useless. "
                "When a device floods or attacks the cell, NEMOTEL scores its risk in real time and breaks down the exact rules and thresholds triggered. "
                "In two clicks, you jump from the anomaly straight to the exact log line and the decoded Wireshark packet, containing the threat with graduated policies.",
            ),
            (
                "act4",
                "act4_continuum.mp3",
                1.6,
                "One more thing. What happens if your external link drops in the middle of an incident? "
                "Inside NEMOTEL lives an assistant running on a Cloud, Fog, and Edge continuum. "
                "When the cloud goes down, it automatically fails over to a local model right at the edge without losing the conversation. "
                "It diagnoses the network and proposes action plans, with one unbreakable rule: no AI ever touches your network without your explicit human approval.",
            ),
            (
                "act5",
                "act5_bento.mp3",
                1.2,
                "Two hundred fifty milliseconds initial load. Nearly nine hundred automated tests. "
                "Certified accessibility, full bilingual support, and an instant simulation mode to demo and sell the product in two minutes without physical hardware.",
            ),
            (
                "act6",
                "act6_close.mp3",
                2.6,
                "Private 5G already has the speed. With NEMOTEL, it finally has control.",
            ),
        ],
    },
}


def probe_duration(path: Path) -> float:
    out = subprocess.check_output(
        [
            str(FFPROBE_BIN),
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        text=True,
    )
    return float(out.strip())


def generate_ambient_bed(total_sec: float, act_starts_sec: list[float], dest: Path) -> None:
    """Genera una cama musical estéreo cálida en Re menor / Fa mayor con pulso grave sutil y chimes por acto."""
    sample_rate = 44100
    n_samples = int(total_sec * sample_rate)
    # Progresión Apple Keynote minimalista (Dmin9 -> Bbmaj7 -> Fmaj7 -> C6)
    chords = [
        (146.83, 220.00, 261.63, 329.63),
        (116.54, 174.61, 220.00, 293.66),
        (174.61, 261.63, 329.63, 440.00),
        (130.81, 196.00, 220.00, 329.63),
    ]
    bar_sec = 4.0

    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        chunk = bytearray()
        for i in range(n_samples):
            t = i / sample_rate
            fade_in = min(1.0, t / 1.5)
            fade_out = min(1.0, max(0.0, (total_sec - t) / 2.2))
            master_env = fade_in * fade_out

            chord_idx = int(t / bar_sec) % len(chords)
            bar_pos = (t % bar_sec) / bar_sec
            chord_env = math.sin(math.pi * min(1.0, bar_pos / 0.12)) if bar_pos < 0.12 else 1.0
            if bar_pos > 0.85:
                chord_env *= max(0.25, (1.0 - bar_pos) / 0.15)

            freqs = chords[chord_idx]
            pad_l = 0.0
            pad_r = 0.0
            for idx, f in enumerate(freqs):
                detune = 1.0 + (0.0018 if idx % 2 == 0 else -0.0018)
                v1 = math.sin(2.0 * math.pi * f * t)
                v2 = math.sin(2.0 * math.pi * f * detune * t + 0.7)
                pan = 0.35 + 0.1 * idx
                pad_l += (v1 * pan + v2 * (1.0 - pan)) * 0.14
                pad_r += (v2 * pan + v1 * (1.0 - pan)) * 0.14

            # Pulso grave sutil cada 0.5 s (120 BPM suave)
            beat_t = t % 0.5
            sub = math.sin(2.0 * math.pi * 55.0 * t) * math.exp(-beat_t * 6.5) * 0.16

            # Chime sutil al inicio de cada acto
            chime = 0.0
            for start in act_starts_sec:
                dt = t - start
                if 0.0 <= dt < 1.8:
                    chime += (
                        math.sin(2.0 * math.pi * 880.0 * dt) * 0.12
                        + math.sin(2.0 * math.pi * 1318.5 * dt) * 0.06
                    ) * math.exp(-dt * 2.8)

            l_val = max(-0.95, min(0.95, (pad_l + sub + chime) * chord_env * master_env))
            r_val = max(-0.95, min(0.95, (pad_r + sub + chime) * chord_env * master_env))
            chunk.extend(struct.pack("<hh", int(l_val * 32767), int(r_val * 32767)))
            if len(chunk) >= 65536:
                wf.writeframes(chunk)
                chunk.clear()
        if chunk:
            wf.writeframes(chunk)


async def main(lang: str) -> None:
    profile = PROFILES[lang]
    voice = profile["voice"]
    rate = profile["rate"]
    pitch = profile["pitch"]
    audio_subdir = profile["audio_subdir"]
    audio_dir = PITCH_DIR / "public" / audio_subdir
    manifest_path = PITCH_DIR / "src" / profile["manifest_name"]

    audio_dir.mkdir(parents=True, exist_ok=True)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)

    manifest = {"fps": FPS, "voice": voice, "acts": {}, "totalFrames": 0, "totalSec": 0.0}
    act_starts_sec = []
    cursor_sec = 0.0

    for act_id, filename, pad_sec, text in profile["acts"]:
        dest = audio_dir / filename
        last_err = None
        for attempt in range(1, 5):
            try:
                communicate = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
                await communicate.save(str(dest))
                last_err = None
                break
            except Exception as exc:
                last_err = exc
                wait_s = attempt * 2
                print(f"! Reintento {attempt}/4 para {filename} tras error transitorio ({type(exc).__name__}); esperando {wait_s}s...")
                await asyncio.sleep(wait_s)
        if last_err is not None:
            raise last_err
        await asyncio.sleep(0.7)
        voice_sec = probe_duration(dest)
        total_act_sec = round(voice_sec + pad_sec, 3)
        frames = math.ceil(total_act_sec * FPS)
        act_starts_sec.append(cursor_sec)
        manifest["acts"][act_id] = {
            "file": f"{audio_subdir}/{filename}",
            "voiceDurationSec": round(voice_sec, 3),
            "durationSec": total_act_sec,
            "frames": frames,
            "startFrame": manifest["totalFrames"],
        }
        manifest["totalFrames"] += frames
        cursor_sec += frames / FPS
        print(f"✓ [{lang}] {filename}: voz {voice_sec:.2f}s → acto {frames} frames ({frames / FPS:.2f}s)")

    manifest["totalSec"] = round(manifest["totalFrames"] / FPS, 3)
    ambient_path = audio_dir / "ambient_bed.wav"
    generate_ambient_bed(manifest["totalSec"], act_starts_sec, ambient_path)
    print(f"✓ [{lang}] ambient_bed.wav: {manifest['totalSec']:.2f}s ({manifest['totalFrames']} frames)")

    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"✓ Manifest guardado en {manifest_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Genera locución y cama musical del pitch de NEMOTEL")
    parser.add_argument("--lang", choices=sorted(PROFILES.keys()), default="es")
    args = parser.parse_args()
    asyncio.run(main(args.lang))
