import React from "react";

const COLORS = {
  ink: "#e9e9ed",
  halo: "#0d0d0d",
  dot: "#9184d9",
};

interface LogoProps {
  size?: number;
  orbitAngleDeg?: number;
  dotScale?: number;
  wordmarkOpacity?: number;
}

/** Logotipo oficial NEMO / NEMOTEL adaptado de design/logo/react/NemoLogo.tsx con órbita animable. */
export const NemotelLockupAnimated: React.FC<LogoProps> = ({
  size = 460,
  orbitAngleDeg = -45,
  dotScale = 1,
  wordmarkOpacity = 1,
}) => {
  const height = size / 2.25;
  const rad = (orbitAngleDeg * Math.PI) / 180;
  const dotX = 295 + 35 * Math.cos(rad);
  const dotY = 40 + 35 * Math.sin(rad);

  return (
    <svg viewBox="0 0 360 160" width={size} height={height} role="img" aria-label="NEMOTEL">
      <svg x={0} y={0} width={360} height={100} viewBox="-10 -10 360 100">
        <g
          fill="none"
          stroke={COLORS.ink}
          strokeWidth={10}
          strokeLinejoin="round"
          strokeLinecap="round"
          opacity={wordmarkOpacity}
        >
          <path d="M10 75V5L50 75V5" />
          <path d="M135 5H95V75H135M95 40H128" />
          <path d="M180 75V5L200 48L220 5V75" />
        </g>
        <circle
          cx={295}
          cy={40}
          r={35}
          fill="none"
          stroke={COLORS.ink}
          strokeWidth={10}
        />
        <circle
          cx={dotX}
          cy={dotY}
          r={11 * dotScale}
          fill={COLORS.dot}
          stroke={COLORS.halo}
          strokeWidth={5}
        />
      </svg>
      <text
        x={180}
        y={146}
        textAnchor="middle"
        fill={COLORS.ink}
        opacity={wordmarkOpacity}
        fontFamily="Inter, system-ui, sans-serif"
        fontWeight={500}
        fontSize={18}
        letterSpacing={9.9}
      >
        NEMOTEL
      </text>
    </svg>
  );
};
