import React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";

export type InkName = "cyan" | "amber" | "coral" | "emerald";

export interface InkPalette {
  name: InkName;
  accent: string;
  secondary: string;
  glow: string;
  surface: string;
  border: string;
  text: string;
  muted: string;
}

export const INK_PALETTES: Record<InkName, InkPalette> = {
  cyan: {
    name: "cyan",
    accent: "#22d3ee",
    secondary: "#f59e0b",
    glow: "rgba(34, 211, 238, 0.35)",
    surface: "rgba(12, 22, 38, 0.84)",
    border: "rgba(34, 211, 238, 0.45)",
    text: "#f8fafc",
    muted: "#94a3b8",
  },
  amber: {
    name: "amber",
    accent: "#f59e0b",
    secondary: "#38bdf8",
    glow: "rgba(245, 158, 11, 0.35)",
    surface: "rgba(30, 20, 10, 0.84)",
    border: "rgba(245, 158, 11, 0.48)",
    text: "#fffbeb",
    muted: "#cbd5e1",
  },
  coral: {
    name: "coral",
    accent: "#fb7185",
    secondary: "#38bdf8",
    glow: "rgba(251, 113, 133, 0.35)",
    surface: "rgba(34, 14, 24, 0.84)",
    border: "rgba(251, 113, 133, 0.48)",
    text: "#fff1f2",
    muted: "#cbd5e1",
  },
  emerald: {
    name: "emerald",
    accent: "#34d399",
    secondary: "#fbbf24",
    glow: "rgba(52, 211, 153, 0.35)",
    surface: "rgba(10, 28, 24, 0.84)",
    border: "rgba(52, 211, 153, 0.46)",
    text: "#ecfdf5",
    muted: "#94a3b8",
  },
};

export function resolveInkPalette(ink?: string): InkPalette {
  const key = (ink || "cyan").toLowerCase() as InkName;
  return INK_PALETTES[key] ?? INK_PALETTES.cyan;
}

export const BeatPulseGrid: React.FC<{
  bpm?: number;
  palette: InkPalette;
  gridSize?: number;
}> = ({ bpm = 120, palette, gridSize = 64 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const framesPerBeat = Math.max(6, (fps * 60) / Math.max(40, bpm));
  const beatPhase = (frame % framesPerBeat) / framesPerBeat;
  const pulse = Math.pow(1 - beatPhase, 3);
  const opacity = interpolate(pulse, [0, 1], [0.1, 0.28]);
  const shiftY = (frame * 0.45) % gridSize;

  return (
    <AbsoluteFill style={{ pointerEvents: "none", overflow: "hidden" }}>
      <div
        style={{
          position: "absolute",
          inset: -gridSize,
          transform: `translateY(${shiftY}px)`,
          backgroundImage: `linear-gradient(to right, ${palette.accent} 1px, transparent 1px), linear-gradient(to bottom, ${palette.accent} 1px, transparent 1px)`,
          backgroundSize: `${gridSize}px ${gridSize}px`,
          opacity,
        }}
      />
      <div
        style={{
          position: "absolute",
          inset: 0,
          background: `radial-gradient(circle at 50% 40%, ${palette.glow} 0%, rgba(4,6,10,0) ${58 + pulse * 14}%)`,
          opacity: 0.45 + pulse * 0.35,
        }}
      />
    </AbsoluteFill>
  );
};

export const AdvancingMatte: React.FC<{
  startFrame: number;
  durationFrames?: number;
  direction?: "left" | "right" | "up" | "down";
  palette: InkPalette;
  children: React.ReactNode;
}> = ({ startFrame, durationFrames = 18, direction = "left", palette, children }) => {
  const frame = useCurrentFrame();
  const progress = interpolate(frame, [startFrame, startFrame + Math.max(1, durationFrames)], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const eased = 1 - Math.pow(1 - progress, 3);
  const pct = eased * 100;

  let clipPath = `inset(0 ${100 - pct}% 0 0)`;
  let edgeStyle: React.CSSProperties = {
    top: 0,
    bottom: 0,
    left: `${pct}%`,
    width: 4,
  };
  if (direction === "right") {
    clipPath = `inset(0 0 0 ${100 - pct}%)`;
    edgeStyle = { top: 0, bottom: 0, right: `${pct}%`, width: 4 };
  } else if (direction === "up") {
    clipPath = `inset(${100 - pct}% 0 0 0)`;
    edgeStyle = { left: 0, right: 0, top: `${100 - pct}%`, height: 4 };
  } else if (direction === "down") {
    clipPath = `inset(0 0 ${100 - pct}% 0)`;
    edgeStyle = { left: 0, right: 0, top: `${pct}%`, height: 4 };
  }

  const showEdge = progress > 0.01 && progress < 0.99;

  return (
    <div style={{ position: "relative", width: "100%", height: "100%" }}>
      <div style={{ width: "100%", height: "100%", clipPath }}>{children}</div>
      {showEdge && (
        <div
          style={{
            position: "absolute",
            background: palette.accent,
            boxShadow: `0 0 24px 4px ${palette.glow}`,
            pointerEvents: "none",
            ...edgeStyle,
          }}
        />
      )}
    </div>
  );
};

export const ResolutionCut: React.FC<{
  startFrame: number;
  endFrame: number;
  transitionFrames?: number;
  palette: InkPalette;
  children: React.ReactNode;
}> = ({ startFrame, endFrame, transitionFrames = 10, palette, children }) => {
  const frame = useCurrentFrame();
  if (frame < startFrame || frame > endFrame) {
    return null;
  }

  const inProgress = interpolate(frame, [startFrame, startFrame + transitionFrames], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const outProgress = interpolate(frame, [endFrame - transitionFrames, endFrame], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  const distortion = Math.max(1 - inProgress, outProgress);
  const scale = interpolate(distortion, [0, 1], [1, 0.94]);
  const opacity = interpolate(distortion, [0, 1], [1, 0.15]);
  const gridOpacity = distortion * 0.65;

  return (
    <AbsoluteFill style={{ opacity, transform: `scale(${scale})` }}>
      {children}
      {gridOpacity > 0.04 && (
        <AbsoluteFill
          style={{
            pointerEvents: "none",
            backgroundImage: `radial-gradient(${palette.accent} 2px, transparent 2px)`,
            backgroundSize: `${Math.round(12 + distortion * 28)}px ${Math.round(12 + distortion * 28)}px`,
            backgroundColor: `rgba(4, 6, 10, ${distortion * 0.45})`,
            opacity: gridOpacity,
          }}
        />
      )}
    </AbsoluteFill>
  );
};

export const KineticType: React.FC<{
  text: string;
  startFrame?: number;
  staggerFrames?: number;
  highlightWords?: string[];
  palette: InkPalette;
  fontSize: number;
  align?: "left" | "center";
}> = ({ text, startFrame = 0, staggerFrames = 4, highlightWords = [], palette, fontSize, align = "left" }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const words = text.split(/\s+/).filter(Boolean);
  const hlSet = new Set(highlightWords.map((w) => w.toLowerCase().replace(/[.,!?:;]/g, "")));

  return (
    <div
      style={{
        display: "flex",
        flexWrap: "wrap",
        gap: `${Math.round(fontSize * 0.22)}px ${Math.round(fontSize * 0.28)}px`,
        justifyContent: align === "center" ? "center" : "flex-start",
        lineHeight: 1.05,
        fontWeight: 800,
      }}
    >
      {words.map((word, idx) => {
        const localFrame = Math.max(0, frame - (startFrame + idx * staggerFrames));
        const enter = spring({
          frame: localFrame,
          fps,
          config: { damping: 14, stiffness: 180 },
        });
        const normalized = word.toLowerCase().replace(/[.,!?:;]/g, "");
        const isHighlighted = hlSet.has(normalized);
        return (
          <span
            key={`${word}-${idx}`}
            style={{
              display: "inline-block",
              fontSize,
              color: isHighlighted ? palette.accent : palette.text,
              textShadow: isHighlighted ? `0 0 28px ${palette.glow}` : "none",
              opacity: enter,
              transform: `translateY(${interpolate(enter, [0, 1], [34, 0])}px) scale(${interpolate(enter, [0, 1], [0.92, 1])})`,
            }}
          >
            {word}
          </span>
        );
      })}
    </div>
  );
};
