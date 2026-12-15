import React from "react";
import { Composition, registerRoot } from "remotion";
import manifestEn from "./audio-manifest-en.json";
import manifestEs from "./audio-manifest.json";
import { NemotelPitch } from "./NemotelPitch";

const RemotionRoot: React.FC = () =>
  React.createElement(
    React.Fragment,
    null,
    React.createElement(Composition, {
      id: "NemotelPitch",
      component: NemotelPitch,
      durationInFrames: manifestEs.totalFrames,
      fps: manifestEs.fps,
      width: 1920,
      height: 1080,
      defaultProps: { locale: "es" as const },
    }),
    React.createElement(Composition, {
      id: "NemotelPitchEn",
      component: NemotelPitch,
      durationInFrames: manifestEn.totalFrames,
      fps: manifestEn.fps,
      width: 1920,
      height: 1080,
      defaultProps: { locale: "en" as const },
    }),
  );

registerRoot(RemotionRoot);
