import React from "react";
import { AbsoluteFill, Audio, OffthreadVideo, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { CaptionPill } from "../components/CaptionPill";
import { KineticTitle } from "../components/KineticTitle";
import { THEME } from "../theme";

const CARDS = [
  {
    kpi: "~250 ms",
    label: "Carga inicial nativa",
    detail: "HTML/ES Modules sin bloat · Bilingüe ES / EN",
    color: THEME.gnb,
  },
  {
    kpi: "899",
    label: "Pruebas automatizadas",
    detail: "Arquitectura modular SOLID y regresión continua",
    color: THEME.ue,
  },
  {
    kpi: "WCAG 2.2",
    label: "Accesibilidad AA",
    detail: "Teclado, lector de pantalla, móvil y tema claro/oscuro",
    color: THEME.accent,
  },
  {
    kpi: "50",
    label: "Perfiles de beta testers",
    detail: "Validado con perfiles RAN, Core, SecOps, QA y NOC",
    color: THEME.warning,
  },
  {
    kpi: "< 2 min",
    label: "Modo Demo instantáneo",
    detail: "Evalúa y vende el producto con --mock sin hardware 5G",
    color: THEME.core,
    thumb: "demos/demo-04-mapa.mp4",
  },
  {
    kpi: "Edge–Cloud",
    label: "Soberanía total de IA",
    detail: "Continuo Cloud → Fog → Edge con auditoría inalterable",
    color: THEME.accent,
  },
];

export const Act5Bento: React.FC<{ audioFile: string; durationFrames: number }> = ({
  audioFile,
  durationFrames,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  return (
    <AbsoluteFill style={{ backgroundColor: THEME.canvas, padding: "64px 110px", justifyContent: "space-between" }}>
      <Audio src={staticFile(audioFile)} volume={1.0} />

      <KineticTitle
        eyebrow="Ingeniería lista para producción y escala"
        title="Construido con rigor. Listo para enseñar hoy."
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
        {CARDS.map((card, i) => {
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
          { from: 10, to: 250, text: "250 ms de carga, 899 pruebas en verde y accesibilidad WCAG 2.2 AA." },
          { from: 255, to: durationFrames - 10, text: "Validado por 50 perfiles y demostrable en 2 minutos con --mock." },
        ]}
      />
    </AbsoluteFill>
  );
};
