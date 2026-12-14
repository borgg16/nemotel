import React from "react";
import { AbsoluteFill, Audio, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { CaptionPill } from "../components/CaptionPill";
import { KineticTitle } from "../components/KineticTitle";
import { NemotelLockupAnimated } from "../components/NemoLogo";
import { THEME } from "../theme";

const TERMINAL_SAMPLES = [
  {
    title: "gnb-phy-01 · /tmp/gnb.log",
    lines: [
      "13:02:11.041 [PHY1-NR] [I] DL slot=412 prb=52 mcs=27",
      "13:02:11.042 [MAC    ] [I] rnti=0x4601 harq=0 rx_ok=1",
      "13:02:11.043 [PHY1-NR] [W] pusch_snr=4.2dB bler=0.14",
      "13:02:11.044 [SCHED  ] [I] ul_brate=28.9Mbps buffer=94%",
      "13:02:11.045 [PHY1-NR] [I] DL slot=414 prb=52 mcs=26",
    ],
  },
  {
    title: "open5gs_5gc · docker logs",
    lines: [
      "13:02:11.112 [amf] [I] UE[001010123456782] Registration Req",
      "13:02:11.118 [ausf] [W] Auth sync retry count=4",
      "13:02:11.124 [amf] [E] Registration Reject cause=11",
      "13:02:11.131 [upf] [W] GTP-U UL burst 28.9 Mbps ue=10.45.1.2",
      "13:02:11.138 [smf] [I] PDU session lookup rnti=0x4603",
    ],
  },
  {
    title: "srsue-02 · /arm/Logs/ue.log",
    lines: [
      "13:02:11.201 [NAS5G  ] [I] Sending Registration Request",
      "13:02:11.208 [RRC-NR ] [I] Random Access Complete c-rnti=0x4603",
      "13:02:11.219 [NAS5G  ] [E] Received Registration Reject",
      "13:02:11.231 [NAS5G  ] [I] Sending Registration Request",
      "13:02:11.240 [NAS5G  ] [E] Received Registration Reject",
    ],
  },
  {
    title: "tshark · gnb_ngap.pcap",
    lines: [
      "841 13:02:11.04 NGAP InitialUEMessage (RegistrationRequest)",
      "842 13:02:11.06 NGAP DownlinkNASTransport (AuthenticationReq)",
      "843 13:02:11.09 NGAP UplinkNASTransport (AuthenticationResp)",
      "844 13:02:11.12 NGAP DownlinkNASTransport (RegistrationReject)",
      "845 13:02:11.15 UDP  10.45.1.2:41202 -> 10.45.1.1:5202 Len=1400",
    ],
  },
];

export const Act1Hook: React.FC<{ audioFile: string; durationFrames: number }> = ({
  audioFile,
  durationFrames,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  // Fases: 0..430 caos de 8 terminales -> 430..530 colapso al punto morado -> 530..end revelación NEMOTEL
  const collapseStart = Math.round(durationFrames * 0.67);
  const collapse = spring({
    frame: Math.max(0, frame - collapseStart),
    fps,
    config: { damping: 18, stiffness: 110, mass: 0.9 },
  });

  const gridOpacity = interpolate(collapse, [0, 0.75], [1, 0], { extrapolateRight: "clamp" });
  const gridScale = interpolate(collapse, [0, 1], [1, 0.04]);

  const reveal = spring({
    frame: Math.max(0, frame - (collapseStart + 18)),
    fps,
    config: { damping: 20, stiffness: 90, mass: 0.95 },
  });
  const logoOpacity = interpolate(reveal, [0, 0.4, 1], [0, 0.9, 1]);
  const logoScale = interpolate(reveal, [0, 1], [0.88, 1]);
  const orbitDeg = -45 + Math.max(0, frame - (collapseStart + 18)) * 0.7;

  const warningPulse = 0.55 + 0.45 * Math.sin(frame * 0.25);

  return (
    <AbsoluteFill style={{ backgroundColor: THEME.canvas, justifyContent: "center", alignItems: "center" }}>
      <Audio src={staticFile(audioFile)} volume={1.0} />

      {/* Mosaico de 8 terminales ruidosas */}
      <div
        style={{
          position: "absolute",
          inset: 52,
          display: "grid",
          gridTemplateColumns: "repeat(4, 1fr)",
          gridTemplateRows: "repeat(2, 1fr)",
          gap: 14,
          opacity: gridOpacity,
          transform: `scale(${gridScale})`,
        }}
      >
        {Array.from({ length: 8 }).map((_, idx) => {
          const sample = TERMINAL_SAMPLES[idx % TERMINAL_SAMPLES.length];
          const scrollOffset = ((frame * (1.8 + (idx % 3) * 0.6)) % 180);
          const isAlert = idx === 2 || idx === 5;
          return (
            <div
              key={idx}
              style={{
                backgroundColor: "#111110",
                borderRadius: 12,
                border: `1px solid ${isAlert ? `rgba(208,59,59,${warningPulse})` : THEME.border}`,
                padding: 14,
                overflow: "hidden",
                display: "flex",
                flexDirection: "column",
                gap: 8,
              }}
            >
              <div
                style={{
                  fontFamily: THEME.fontMono,
                  fontSize: 12,
                  color: isAlert ? THEME.critical : THEME.text3,
                  borderBottom: `1px solid ${THEME.border}`,
                  paddingBottom: 6,
                }}
              >
                {sample.title}
              </div>
              <div
                style={{
                  fontFamily: THEME.fontMono,
                  fontSize: 12.5,
                  lineHeight: 1.55,
                  color: THEME.text2,
                  transform: `translateY(-${scrollOffset}px)`,
                }}
              >
                {[...sample.lines, ...sample.lines, ...sample.lines].map((ln, lIdx) => {
                  const red = ln.includes("Reject") || ln.includes("[E]") || ln.includes("burst");
                  return (
                    <div key={lIdx} style={{ color: red ? "#ff7b7b" : THEME.text2, whiteSpace: "nowrap" }}>
                      {ln}
                    </div>
                  );
                })}
              </div>
            </div>
          );
        })}

        {/* Titular sobre el caos (primeros segundos) */}
        <div
          style={{
            position: "absolute",
            inset: 0,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            background: "radial-gradient(circle, rgba(13,13,13,0.92) 0%, rgba(13,13,13,0.45) 65%)",
          }}
        >
          <KineticTitle
            eyebrow="El punto ciego del 5G privado"
            title="Demasiado crítico para ir a ciegas."
            subtitle="Ocho terminales abiertas. Gigabytes de ruido radioeléctrico. Cero correlación."
            startFrame={110}
            fontSize={64}
          />
        </div>
      </div>

      {/* Punto orbital luminoso + Revelación de marca */}
      {frame >= collapseStart ? (
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            gap: 28,
            opacity: logoOpacity,
            transform: `scale(${logoScale})`,
          }}
        >
          <div
            style={{
              position: "absolute",
              width: 520,
              height: 520,
              borderRadius: "50%",
              background: `radial-gradient(circle, ${THEME.accentGlow} 0%, rgba(144,133,233,0) 70%)`,
            }}
          />
          <NemotelLockupAnimated size={520} orbitAngleDeg={orbitDeg} />
          <div
            style={{
              fontFamily: THEME.fontSans,
              fontSize: 28,
              fontWeight: 500,
              color: THEME.text2,
              letterSpacing: "-0.01em",
            }}
          >
            Consola unificada para redes 5G privadas.
          </div>
        </div>
      ) : null}

      <CaptionPill
        cues={[
          { from: 15, to: 170, text: "Las redes 5G privadas crecen, pero operarlas sigue viéndose así." },
          { from: 185, to: 440, text: "8 terminales, ruido radioeléctrico y cero puente entre radio, core y seguridad." },
          { from: collapseStart + 15, to: durationFrames - 5, text: "Hasta hoy. Esto es NEMOTEL." },
        ]}
      />
    </AbsoluteFill>
  );
};
