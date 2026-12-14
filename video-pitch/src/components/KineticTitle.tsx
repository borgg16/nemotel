import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { THEME } from "../theme";

interface KineticTitleProps {
  eyebrow?: string;
  title: string;
  subtitle?: string;
  startFrame?: number;
  align?: "center" | "left";
  fontSize?: number;
}

export const KineticTitle: React.FC<KineticTitleProps> = ({
  eyebrow,
  title,
  subtitle,
  startFrame = 0,
  align = "center",
  fontSize = 68,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const local = Math.max(0, frame - startFrame);

  const p = spring({
    frame: local,
    fps,
    config: { damping: 22, stiffness: 110, mass: 0.8 },
  });

  const opacity = interpolate(p, [0, 0.4, 1], [0, 0.9, 1]);
  const y = interpolate(p, [0, 1], [24, 0]);
  const scale = interpolate(p, [0, 1], [0.97, 1]);

  return (
    <div
      style={{
        textAlign: align,
        opacity,
        transform: `translateY(${y}px) scale(${scale})`,
        display: "flex",
        flexDirection: "column",
        alignItems: align === "center" ? "center" : "flex-start",
        gap: 14,
      }}
    >
      {eyebrow ? (
        <span
          style={{
            fontFamily: THEME.fontMono,
            fontSize: 16,
            fontWeight: 600,
            letterSpacing: "0.14em",
            textTransform: "uppercase",
            color: THEME.accent,
          }}
        >
          {eyebrow}
        </span>
      ) : null}
      <h1
        style={{
          margin: 0,
          fontFamily: THEME.fontSans,
          fontSize,
          fontWeight: 700,
          lineHeight: 1.08,
          letterSpacing: "-0.03em",
          color: THEME.text,
          maxWidth: 1320,
        }}
      >
        {title}
      </h1>
      {subtitle ? (
        <p
          style={{
            margin: 0,
            fontFamily: THEME.fontSans,
            fontSize: 26,
            fontWeight: 400,
            lineHeight: 1.38,
            color: THEME.text2,
            maxWidth: 960,
          }}
        >
          {subtitle}
        </p>
      ) : null}
    </div>
  );
};
