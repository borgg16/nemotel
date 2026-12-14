import React from "react";
import { Composition, registerRoot } from "remotion";
import manifest from "./audio-manifest.json";
import { NemotelPitch } from "./NemotelPitch";

const RemotionRoot: React.FC = () =>
  React.createElement(Composition, {
    id: "NemotelPitch",
    component: NemotelPitch,
    durationInFrames: manifest.totalFrames,
    fps: manifest.fps,
    width: 1920,
    height: 1080,
  });

registerRoot(RemotionRoot);
