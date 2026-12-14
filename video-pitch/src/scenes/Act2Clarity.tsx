import React from "react";
import { AbsoluteFill, Audio, Sequence, staticFile } from "remotion";
import { AppShowcaseFrame } from "../components/AppShowcaseFrame";
import { CaptionPill } from "../components/CaptionPill";
import { KineticTitle } from "../components/KineticTitle";
import { THEME } from "../theme";

export const Act2Clarity: React.FC<{ audioFile: string; durationFrames: number }> = ({
  audioFile,
  durationFrames,
}) => {
  const s1End = Math.round(durationFrames * 0.34);
  const s2End = Math.round(durationFrames * 0.68);

  return (
    <AbsoluteFill style={{ backgroundColor: THEME.canvas }}>
      <Audio src={staticFile(audioFile)} volume={1.0} />

      <Sequence from={0} durationInFrames={s1End}>
        <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", paddingTop: 66 }}>
          <div style={{ position: "absolute", top: 34, left: 96, right: 96 }}>
            <KineticTitle
              eyebrow="Visión unificada · 250 ms"
              title="Toda tu red 5G. En un vistazo."
              fontSize={46}
              align="left"
            />
          </div>
          <AppShowcaseFrame
            videoSrc="demos/demo-01-navegacion.mp4"
            width={1540}
            height={840}
            fromFocus={{ scale: 1.0, panX: 0, panY: 0 }}
            toFocus={{ scale: 1.05, panX: 0, panY: 0 }}
            zoomStart={20}
            zoomDuration={120}
          />
        </AbsoluteFill>
      </Sequence>

      <Sequence from={s1End} durationInFrames={s2End - s1End}>
        <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", paddingTop: 66 }}>
          <div style={{ position: "absolute", top: 34, left: 96, right: 96 }}>
            <KineticTitle
              eyebrow="gNB OCUDU · Core Open5GS · UEs · Host"
              title="Del estado global a cada interfaz N2, N3 y N6."
              fontSize={44}
              align="left"
            />
          </div>
          <AppShowcaseFrame
            src="captures/02-salud-estado-2560.jpg"
            width={1540}
            height={840}
            fromFocus={{ scale: 1.02, panX: 0, panY: 0 }}
            toFocus={{ scale: 1.18, panX: -4, panY: -2 }}
            zoomStart={15}
            zoomDuration={130}
          />
        </AbsoluteFill>
      </Sequence>

      <Sequence from={s2End} durationInFrames={durationFrames - s2End}>
        <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", paddingTop: 66 }}>
          <div style={{ position: "absolute", top: 34, left: 96, right: 96 }}>
            <KineticTitle
              eyebrow="Arquitectura segura por diseño"
              title="Cero privilegios root en la interfaz web."
              fontSize={44}
              align="left"
            />
          </div>
          <AppShowcaseFrame
            src="captures/03-salud-laboratorio-2560.jpg"
            width={1540}
            height={840}
            fromFocus={{ scale: 1.02, panX: 0, panY: 6 }}
            toFocus={{ scale: 1.16, panX: 2, panY: 12 }}
            zoomStart={15}
            zoomDuration={120}
            badgeText="API sin root · Arranque verificado en 9 pasos"
          />
        </AbsoluteFill>
      </Sequence>

      <CaptionPill
        cues={[
          { from: 10, to: s1End, text: "Estación base, core 5G y dispositivos en una consola de precisión." },
          { from: s1End + 10, to: s2End, text: "En 3 segundos sabes qué funciona y qué exige atención." },
          { from: s2End + 10, to: durationFrames - 10, text: "La web jamás corre como root: acciones aisladas y verificadas." },
        ]}
      />
    </AbsoluteFill>
  );
};
