import React from "react";
import { AbsoluteFill, Audio, OffthreadVideo, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { CaptionPill } from "../components/CaptionPill";
import { KineticTitle } from "../components/KineticTitle";
import { COPY, Locale } from "../copy";
import { THEME } from "../theme";

export const Act5Bento: React.FC<{ audioFile: string; durationFrames: number; locale?: Locale }> = ({
  audioFile,
  durationFrames,
  locale = "es",
}) => {
  const copy = COPY[locale].act5;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  return (
    <AbsoluteFill style={{ backgroundColor: THEME.canvas, padding: "64px 110px", justifyContent: "space-between" }}>
      <Audio src={staticFile(audioFile)} volume={1.0} />

      <KineticTitle
        eyebrow={copy.eyebrow}
        title={copy.title}
        fontSize={52}
        align="left"
      />

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(3, 1fr)",
          gridTemplateRows: "repeat(2, 1fr)",
          gap: 22,
          height: 670,
          marginBottom: 42,
        }}
      >
        {copy.cards.map((card, i) => {
          const pop = spring({
            frame: Math.max(0, frame - (10 + i * 14)),
            fps,
            config: { damping: 18, stiffness: 120, mass: 0.8 },
          });
          const opacity = interpolate(pop, [0, 1], [0, 1]);
          const scale = interpolate(pop, [0, 1], [0.9, 1]);
          const y = interpolate(pop, [0, 1], [24, 0]);

          return (
            <div
              key={card.label}
              style={{
                opacity,
                transform: `translateY(${y}px) scale(${scale})`,
                backgroundColor: THEME.surface,
                borderRadius: 20,
                border: `1px solid ${THEME.border}`,
                padding: "28px 30px",
                display: "flex",
                flexDirection: "column",
                justifyContent: "space-between",
                position: "relative",
                overflow: "hidden",
                boxShadow: "0 18px 40px rgba(0,0,0,0.45)",
              }}
            >
              <div
                style={{
                  position: "absolute",
                  top: 0,
                  left: 0,
                  right: 0,
                  height: 3,
                  backgroundColor: card.color,
                }}
              />
              <div>
                <div
                  style={{
                    fontFamily: THEME.fontMono,
                    fontSize: 52,
                    fontWeight: 700,
                    color: card.color,
                    letterSpacing: "-0.03em",
                  }}
                >
                  {card.kpi}
                </div>
                <div
                  style={{
                    marginTop: 8,
                    fontFamily: THEME.fontSans,
                    fontSize: 26,
                    fontWeight: 600,
                    color: THEME.text,
                  }}
                >
                  {card.label}
                </div>
              </div>
              {card.thumb ? (
                <div
                  style={{
                    height: 112,
                    borderRadius: 10,
                    overflow: "hidden",
                    border: `1px solid ${THEME.border}`,
                    marginTop: 10,
                  }}
                >
                  <OffthreadVideo src={staticFile(card.thumb)} muted style={{ width: "100%", height: "100%", objectFit: "cover" }} />
                </div>
              ) : (
                <div style={{ fontFamily: THEME.fontSans, fontSize: 19, lineHeight: 1.4, color: THEME.text2 }}>
                  {card.detail}
                </div>
              )}
            </div>
          );
        })}
      </div>

      <CaptionPill
        cues={[
          { from: 10, to: 250, text: copy.cues[0] },
          { from: 255, to: durationFrames - 10, text: copy.cues[1] },
        ]}
      />
    </AbsoluteFill>
  );
};
