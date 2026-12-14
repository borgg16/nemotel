import React from "react";
import { Img, OffthreadVideo, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { THEME } from "../theme";

export interface FocusTarget {
  scale: number;
  /** Porcentaje de desplazamiento horizontal (-50..50), positivo mueve la cámara hacia la derecha */
  panX: number;
  /** Porcentaje de desplazamiento vertical (-50..50), positivo mueve la cámara hacia abajo */
  panY: number;
}

interface AppShowcaseFrameProps {
  src?: string;
  videoSrc?: string;
  videoStartSec?: number;
  startFrame?: number;
  fromFocus?: FocusTarget;
  toFocus?: FocusTarget;
  zoomStart?: number;
  zoomDuration?: number;
  width?: number;
  height?: number;
  badgeText?: string;
}

/** Marco estilo Apple Keynote para capturas y demos en vídeo de NEMOTEL con cámara spring suave. */
export const AppShowcaseFrame: React.FC<AppShowcaseFrameProps> = ({
  src,
  videoSrc,
  videoStartSec = 0,
  startFrame = 0,
  fromFocus = { scale: 1.0, panX: 0, panY: 0 },
  toFocus = { scale: 1.04, panX: 0, panY: 0 },
  zoomStart = 18,
  zoomDuration = 70,
  width = 1600,
  height = 900,
  badgeText,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const local = Math.max(0, frame - startFrame);

  const enter = spring({
    frame: local,
    fps,
    config: { damping: 20, stiffness: 90, mass: 0.9 },
  });

  const camProgress = interpolate(local, [zoomStart, zoomStart + zoomDuration], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  // Suavizado cúbico estilo Apple easeInOut
  const eased = camProgress * camProgress * (3 - 2 * camProgress);

  const scale = interpolate(eased, [0, 1], [fromFocus.scale, toFocus.scale]);
  const panX = interpolate(eased, [0, 1], [fromFocus.panX, toFocus.panX]);
  const panY = interpolate(eased, [0, 1], [fromFocus.panY, toFocus.panY]);

  const frameY = interpolate(enter, [0, 1], [44, 0]);
  const frameScale = interpolate(enter, [0, 1], [0.95, 1]);
  const opacity = interpolate(enter, [0, 0.35, 1], [0, 0.85, 1]);

  return (
    <div
      style={{
        width,
        height,
        opacity,
        transform: `translateY(${frameY}px) scale(${frameScale})`,
        borderRadius: 20,
        overflow: "hidden",
        position: "relative",
        backgroundColor: THEME.canvas,
        border: `1px solid ${THEME.border}`,
        boxShadow:
          "0 40px 100px rgba(0,0,0,0.75), 0 0 0 1px rgba(255,255,255,0.06), 0 0 80px rgba(144,133,233,0.12)",
      }}
    >
      {videoSrc ? (
        <OffthreadVideo
          src={staticFile(videoSrc)}
          startFrom={Math.round(videoStartSec * fps)}
          muted
          style={{
            width: "100%",
            height: "100%",
            objectFit: "cover",
            transform: `scale(${scale}) translate(${-panX}%, ${-panY}%)`,
            transformOrigin: "center center",
            display: "block",
          }}
        />
      ) : (
        <Img
          src={staticFile(src ?? "")}
          style={{
            width: "100%",
            height: "100%",
            objectFit: "cover",
            transform: `scale(${scale}) translate(${-panX}%, ${-panY}%)`,
            transformOrigin: "center center",
            display: "block",
          }}
        />
      )}
      {/* Sutil reflejo superior de cristal */}
      <div
        style={{
          position: "absolute",
          inset: 0,
          pointerEvents: "none",
          background:
            "linear-gradient(180deg, rgba(255,255,255,0.05) 0%, rgba(255,255,255,0) 14%)",
          borderRadius: 20,
        }}
      />
      {badgeText ? (
        <div
          style={{
            position: "absolute",
            top: 22,
            right: 22,
            padding: "8px 16px",
            borderRadius: 999,
            backgroundColor: "rgba(13, 13, 13, 0.86)",
            border: `1px solid ${THEME.accent}`,
            color: THEME.text,
            fontFamily: THEME.fontMono,
            fontSize: 15,
            fontWeight: 600,
            letterSpacing: "0.04em",
            boxShadow: `0 10px 30px rgba(0,0,0,0.5), 0 0 20px ${THEME.accentGlow}`,
          }}
        >
          {badgeText}
        </div>
      ) : null}
    </div>
  );
};
