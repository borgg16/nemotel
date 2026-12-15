import React from "react";
import { AbsoluteFill, Audio, Sequence, staticFile } from "remotion";
import { AppShowcaseFrame } from "../components/AppShowcaseFrame";
import { CaptionPill } from "../components/CaptionPill";
import { KineticTitle } from "../components/KineticTitle";
import { COPY, Locale } from "../copy";
import { THEME } from "../theme";

export const Act2Clarity: React.FC<{ audioFile: string; durationFrames: number; locale?: Locale }> = ({
  audioFile,
  durationFrames,
  locale = "es",
}) => {
  const copy = COPY[locale].act2;
  const s1End = Math.round(durationFrames * 0.34);
  const s2End = Math.round(durationFrames * 0.68);

  return (
    <AbsoluteFill style={{ backgroundColor: THEME.canvas }}>
      <Audio src={staticFile(audioFile)} volume={1.0} />

      <Sequence from={0} durationInFrames={s1End}>
        <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", paddingTop: 66 }}>
          <div style={{ position: "absolute", top: 34, left: 96, right: 96 }}>
            <KineticTitle
              eyebrow={copy.seg1.eyebrow}
              title={copy.seg1.title}
              fontSize={46}
              align="left"
            />
          </div>
          <AppShowcaseFrame
            videoSrc={copy.seg1.videoSrc}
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
              eyebrow={copy.seg2.eyebrow}
              title={copy.seg2.title}
              fontSize={44}
              align="left"
            />
          </div>
          <AppShowcaseFrame
            src={copy.seg2.src}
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
              eyebrow={copy.seg3.eyebrow}
              title={copy.seg3.title}
              fontSize={44}
              align="left"
            />
          </div>
          <AppShowcaseFrame
            src={copy.seg3.src}
            width={1540}
            height={840}
            fromFocus={{ scale: 1.02, panX: 0, panY: 6 }}
            toFocus={{ scale: 1.16, panX: 2, panY: 12 }}
            zoomStart={15}
            zoomDuration={120}
            badgeText={copy.seg3.badgeText}
          />
        </AbsoluteFill>
      </Sequence>

      <CaptionPill
        cues={[
          { from: 10, to: s1End, text: copy.cues[0] },
          { from: s1End + 10, to: s2End, text: copy.cues[1] },
          { from: s2End + 10, to: durationFrames - 10, text: copy.cues[2] },
        ]}
      />
    </AbsoluteFill>
  );
};
