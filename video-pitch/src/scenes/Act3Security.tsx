import React from "react";
import { AbsoluteFill, Audio, Sequence, staticFile } from "remotion";
import { AppShowcaseFrame } from "../components/AppShowcaseFrame";
import { CaptionPill } from "../components/CaptionPill";
import { KineticTitle } from "../components/KineticTitle";
import { THEME } from "../theme";

export const Act3Security: React.FC<{ audioFile: string; durationFrames: number }> = ({
  audioFile,
  durationFrames,
}) => {
  const s1End = Math.round(durationFrames * 0.36);
  const s2End = Math.round(durationFrames * 0.68);

  return (
    <AbsoluteFill style={{ backgroundColor: THEME.canvas }}>
      <Audio src={staticFile(audioFile)} volume={1.0} />

      <Sequence from={0} durationInFrames={s1End}>
        <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", paddingTop: 66 }}>
          <div style={{ position: "absolute", top: 34, left: 96, right: 96 }}>
            <KineticTitle
              eyebrow="Detección explicable · Reglas con umbrales"
              title="Seguridad explicable. Cero cajas negras."
              fontSize={46}
              align="left"
            />
          </div>
          <AppShowcaseFrame
            videoSrc="demos/demo-02-seguridad.mp4"
            width={1540}
            height={840}
            fromFocus={{ scale: 1.0, panX: 0, panY: 0 }}
            toFocus={{ scale: 1.06, panX: 0, panY: 0 }}
            zoomStart={20}
            zoomDuration={140}
            badgeText="UE 4603 · Riesgo 90/100"
          />
        </AbsoluteFill>
      </Sequence>

      <Sequence from={s1End} durationInFrames={s2End - s1End}>
        <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", paddingTop: 66 }}>
          <div style={{ position: "absolute", top: 34, left: 96, right: 96 }}>
            <KineticTitle
              eyebrow="Trazabilidad total"
              title="De la anomalía al paquete Wireshark en dos clics."
              fontSize={44}
              align="left"
            />
          </div>
          <AppShowcaseFrame
            videoSrc="demos/demo-03-wireshark.mp4"
            width={1540}
            height={840}
            fromFocus={{ scale: 1.0, panX: 0, panY: 0 }}
            toFocus={{ scale: 1.06, panX: 0, panY: 0 }}
            zoomStart={15}
            zoomDuration={130}
            badgeText="tshark -V + orden Wireshark"
          />
        </AbsoluteFill>
      </Sequence>

      <Sequence from={s2End} durationInFrames={durationFrames - s2End}>
        <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", paddingTop: 66 }}>
          <div style={{ position: "absolute", top: 34, left: 96, right: 96 }}>
            <KineticTitle
              eyebrow="Gobernanza graduable"
              title="Tú decides: avisar, aprobar o contener al instante."
              fontSize={44}
              align="left"
            />
          </div>
          <AppShowcaseFrame
            src="captures/07-seguridad-politicas-2560.jpg"
            width={1540}
            height={840}
            fromFocus={{ scale: 1.02, panX: 0, panY: -4 }}
            toFocus={{ scale: 1.15, panX: 4, panY: -8 }}
            zoomStart={15}
            zoomDuration={120}
          />
        </AbsoluteFill>
      </Sequence>

      <CaptionPill
        cues={[
          { from: 10, to: s1End, text: "Riesgo calculado en tiempo real con reglas, puntos y línea exacta de log." },
          { from: s1End + 10, to: s2End, text: "Salto directo al árbol tshark y a la orden de Wireshark ya filtrada." },
          { from: s2End + 10, to: durationFrames - 10, text: "Políticas graduables: Solo avisar, Semiautomático o Automático." },
        ]}
      />
    </AbsoluteFill>
  );
};
