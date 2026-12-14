import React from "react";
import { AbsoluteFill, Audio, Sequence, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { AppShowcaseFrame } from "../components/AppShowcaseFrame";
import { CaptionPill } from "../components/CaptionPill";
import { KineticTitle } from "../components/KineticTitle";
import { THEME } from "../theme";

const ContinuumDiagram: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const intro = spring({ frame, fps, config: { damping: 18, stiffness: 90 } });
  const failoverFrame = 150;
  const failover = spring({
    frame: Math.max(0, frame - failoverFrame),
    fps,
    config: { damping: 16, stiffness: 100 },
  });

  const cloudDead = frame >= failoverFrame;
  const nodes = [
    {
      name: "CLOUD",
      model: "qwen3.5:32b · Remoto",
      status: cloudDead ? "SIN ENLACE" : "ACTIVO",
      color: cloudDead ? THEME.critical : THEME.gnb,
      active: !cloudDead,
    },
    {
      name: "FOG",
      model: "qwen3.5:14b · Campus",
      status: "DISPONIBLE",
      color: THEME.warning,
      active: false,
    },
    {
      name: "EDGE LOCAL",
      model: "qwen3.5:9b · Ollama en el rack",
      status: cloudDead ? "CONMUTADO · EN USO" : "PRECARGADO",
      color: THEME.ue,
      active: cloudDead,
    },
  ];

  return (
    <AbsoluteFill
      style={{
        backgroundColor: THEME.canvas,
        justifyContent: "center",
        alignItems: "center",
        padding: "0 120px",
      }}
    >
      <div style={{ marginBottom: 56 }}>
        <KineticTitle
          eyebrow="Continuo Edge · Fog · Cloud"
          title={cloudDead ? "Cae la nube. El Edge toma el relevo al instante." : "Resiliencia total ante cortes externos."}
          subtitle="La misma conversación continúa sin pérdida de contexto en tu servidor local."
          fontSize={52}
        />
      </div>

      <div
        style={{
          display: "flex",
          alignItems: "center",
          gap: 32,
          opacity: interpolate(intro, [0, 1], [0, 1]),
          transform: `translateY(${interpolate(intro, [0, 1], [30, 0])}px)`,
        }}
      >
        {nodes.map((node, i) => {
          const glow = node.active ? `0 0 42px ${node.color}55` : "none";
          return (
            <React.Fragment key={node.name}>
              <div
                style={{
                  width: 340,
                  padding: "28px 26px",
                  borderRadius: 18,
                  backgroundColor: THEME.surface,
                  border: `2px solid ${node.active ? node.color : node.name === "CLOUD" && cloudDead ? THEME.critical : THEME.border}`,
                  boxShadow: glow,
                  display: "flex",
                  flexDirection: "column",
                  gap: 12,
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <span style={{ fontFamily: THEME.fontMono, fontSize: 16, fontWeight: 700, color: node.color }}>
                    {node.name}
                  </span>
                  <span
                    style={{
                      fontFamily: THEME.fontMono,
                      fontSize: 12,
                      padding: "4px 10px",
                      borderRadius: 999,
                      backgroundColor: `${node.color}22`,
                      color: node.color,
                      fontWeight: 600,
                    }}
                  >
                    {node.status}
                  </span>
                </div>
                <div style={{ fontFamily: THEME.fontSans, fontSize: 22, fontWeight: 600, color: THEME.text }}>
                  {node.model}
                </div>
              </div>
              {i < nodes.length - 1 ? (
                <div
                  style={{
                    width: 64,
                    height: 3,
                    background: `linear-gradient(90deg, ${nodes[i].color}, ${nodes[i + 1].color})`,
                    opacity: i === 0 && cloudDead ? interpolate(failover, [0, 1], [0.9, 0.25]) : 0.9,
                  }}
                />
              ) : null}
            </React.Fragment>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};

export const Act4Continuum: React.FC<{ audioFile: string; durationFrames: number }> = ({
  audioFile,
  durationFrames,
}) => {
  const pauseEnd = 66; // ~2.2 s pausa "Pero aún falta algo."
  const diagramEnd = Math.round(durationFrames * 0.56);

  return (
    <AbsoluteFill style={{ backgroundColor: THEME.canvas }}>
      <Audio src={staticFile(audioFile)} volume={1.0} />

      <Sequence from={0} durationInFrames={pauseEnd}>
        <AbsoluteFill style={{ justifyContent: "center", alignItems: "center" }}>
          <KineticTitle
            eyebrow="One more thing…"
            title="Pero aún falta algo."
            subtitle="¿Qué ocurre cuando cae la nube en mitad de una incidencia?"
            fontSize={72}
          />
        </AbsoluteFill>
      </Sequence>

      <Sequence from={pauseEnd} durationInFrames={diagramEnd - pauseEnd}>
        <ContinuumDiagram />
      </Sequence>

      <Sequence from={diagramEnd} durationInFrames={durationFrames - diagramEnd}>
        <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", paddingTop: 66 }}>
          <div style={{ position: "absolute", top: 34, left: 96, right: 96 }}>
            <KineticTitle
              eyebrow="Asistente con aprobación humana obligatoria"
              title="Ninguna IA toca tu red sin tu clic de aprobación."
              fontSize={44}
              align="left"
            />
          </div>
          <AppShowcaseFrame
            videoSrc="demos/demo-05-asistente.mp4"
            width={1540}
            height={840}
            fromFocus={{ scale: 1.0, panX: 0, panY: 0 }}
            toFocus={{ scale: 1.05, panX: 0, panY: 0 }}
            zoomStart={15}
            zoomDuration={140}
            badgeText="Edge local · Aprobación humana verificada"
          />
        </AbsoluteFill>
      </Sequence>

      <CaptionPill
        cues={[
          { from: 5, to: pauseEnd, text: "Pero aún falta algo…" },
          { from: pauseEnd + 10, to: diagramEnd, text: "Si cae Cloud, conmuta automáticamente a Ollama local en el Edge." },
          { from: diagramEnd + 10, to: durationFrames - 10, text: "Propone acciones auditadas, siempre bajo aprobación humana explícita." },
        ]}
      />
    </AbsoluteFill>
  );
};
