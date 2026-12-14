import React from "react";
import { AbsoluteFill, Audio, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { NemotelLockupAnimated } from "../components/NemoLogo";
import { THEME } from "../theme";

export const Act6Close: React.FC<{ audioFile: string; durationFrames: number }> = ({
  audioFile,
  durationFrames,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const enter = spring({ frame, fps, config: { damping: 20, stiffness: 85 } });
  const fadeOut = interpolate(frame, [durationFrames - 28, durationFrames], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const orbitDeg = -45 + frame * 0.65;

  return (
    <AbsoluteFill
      style={{
        backgroundColor: THEME.canvas,
        justifyContent: "center",
        alignItems: "center",
        opacity: Math.min(interpolate(enter, [0, 1], [0, 1]), fadeOut),
      }}
    >
      <Audio src={staticFile(audioFile)} volume={1.0} />
      <div
        style={{
          position: "absolute",
          width: 680,
          height: 680,
          borderRadius: "50%",
          background: `radial-gradient(circle, ${THEME.accentGlow} 0%, rgba(144,133,233,0) 70%)`,
        }}
      />
      <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 30, zIndex: 1 }}>
        <NemotelLockupAnimated size={540} orbitAngleDeg={orbitDeg} />
        <h2
          style={{
            margin: 0,
            fontFamily: THEME.fontSans,
            fontSize: 40,
            fontWeight: 600,
            letterSpacing: "-0.02em",
            color: THEME.text,
            textAlign: "center",
          }}
        >
          El sistema operativo visual para las redes 5G privadas.
        </h2>
        <div
          style={{
            fontFamily: THEME.fontMono,
            fontSize: 18,
            letterSpacing: "0.08em",
            color: THEME.text3,
            textTransform: "uppercase",
          }}
        >
          Open5GS · OCUDU gNB · ZeroMQ / RF · Edge–Cloud AI
        </div>
      </div>
    </AbsoluteFill>
  );
};
