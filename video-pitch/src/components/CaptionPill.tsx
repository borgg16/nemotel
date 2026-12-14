import React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { THEME } from "../theme";

export interface CaptionCue {
  from: number;
  to: number;
  text: string;
}

export const CaptionPill: React.FC<{ cues: CaptionCue[] }> = ({ cues }) => {
  const frame = useCurrentFrame();
  const active = cues.find((c) => frame >= c.from && frame <= c.to);
  if (!active) return null;

  const fadeIn = interpolate(frame, [active.from, active.from + 8], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const fadeOut = interpolate(frame, [active.to - 8, active.to], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <div
      style={{
        position: "absolute",
        bottom: 34,
        left: 0,
        right: 0,
        display: "flex",
        justifyContent: "center",
        pointerEvents: "none",
        opacity: Math.min(fadeIn, fadeOut),
      }}
    >
      <div
        style={{
          padding: "10px 24px",
          borderRadius: 999,
          backgroundColor: "rgba(13, 13, 13, 0.88)",
          border: `1px solid ${THEME.border}`,
          color: THEME.text,
          fontFamily: THEME.fontSans,
          fontSize: 21,
          fontWeight: 500,
          letterSpacing: "-0.01em",
          maxWidth: 1220,
          textAlign: "center",
          boxShadow: "0 12px 32px rgba(0,0,0,0.55)",
        }}
      >
        {active.text}
      </div>
    </div>
  );
};
