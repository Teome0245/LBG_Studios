import React from "react";
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

export interface PrimeWorldProps {
  title: string;
  subtitle: string;
  day: number;
  active_npcs: number;
  target_npcs: number;
  colonies_count: number;
  buildings_count: number;
  trails_count: number;
  highlights: string[];
}

export const PrimeWorldPulse: React.FC<PrimeWorldProps> = ({
  title,
  subtitle,
  day,
  active_npcs,
  target_npcs,
  colonies_count,
  buildings_count,
  trails_count,
  highlights,
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isPortrait = height > width;

  const headerEnter = spring({ frame, fps, config: { damping: 16, stiffness: 120 } });
  const headerY = interpolate(headerEnter, [0, 1], [-40, 0]);
  const npcCount = Math.round(
    interpolate(frame, [15, 75], [0, active_npcs], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })
  );
  const bldgCount = Math.round(
    interpolate(frame, [25, 85], [0, buildings_count], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })
  );
  const trailCount = Math.round(
    interpolate(frame, [35, 95], [0, trails_count], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })
  );

  const cards = [
    { label: "JOUR SCRAPALTAÏ", value: `J+${day}`, accent: "#22d3ee" },
    { label: "PNJ VIVANTS", value: `${npcCount} / ${target_npcs}`, accent: "#f59e0b" },
    { label: "COLONIES", value: `${colonies_count}`, accent: "#22d3ee" },
    { label: "BÂTIMENTS ÉMERGENTS", value: `${bldgCount}`, accent: "#f59e0b" },
    { label: "PISTES CARAVANES", value: `${trailCount}`, accent: "#22d3ee" },
  ];

  return (
    <AbsoluteFill
      style={{
        background: "radial-gradient(circle at 25% 15%, #0f293a 0%, #070b12 65%, #04060a 100%)",
        color: "#e2e8f0",
        fontFamily: "Inter, system-ui, sans-serif",
        padding: isPortrait ? "90px 64px" : "64px 96px",
        justifyContent: "space-between",
      }}
    >
      <div style={{ transform: `translateY(${headerY}px)`, opacity: headerEnter }}>
        <div
          style={{
            display: "inline-block",
            padding: "8px 18px",
            borderRadius: 999,
            border: "1px solid rgba(34,211,238,0.45)",
            color: "#22d3ee",
            fontSize: isPortrait ? 24 : 20,
            letterSpacing: 3,
            fontWeight: 700,
          }}
        >
          LBG STUDIOS · PRIME PULSE
        </div>
        <h1
          style={{
            marginTop: 24,
            marginBottom: 12,
            fontSize: isPortrait ? 68 : 62,
            lineHeight: 1.05,
            fontWeight: 800,
            color: "#f8fafc",
          }}
        >
          {title}
        </h1>
        <p style={{ fontSize: isPortrait ? 32 : 28, color: "#94a3b8", margin: 0 }}>{subtitle}</p>
      </div>

      <div
        style={{
          display: "grid",
          gridTemplateColumns: isPortrait ? "1fr 1fr" : "repeat(5, 1fr)",
          gap: 24,
        }}
      >
        {cards.map((card, idx) => {
          const pop = spring({ frame: Math.max(0, frame - idx * 6), fps, config: { damping: 14 } });
          return (
            <div
              key={card.label}
              style={{
                background: "rgba(15, 23, 42, 0.78)",
                border: `1px solid ${card.accent}55`,
                borderRadius: 20,
                padding: isPortrait ? "28px 24px" : "24px 20px",
                transform: `scale(${interpolate(pop, [0, 1], [0.9, 1])})`,
                opacity: pop,
              }}
            >
              <div style={{ fontSize: 18, letterSpacing: 1.5, color: "#94a3b8", fontWeight: 600 }}>
                {card.label}
              </div>
              <div style={{ fontSize: isPortrait ? 46 : 40, fontWeight: 800, color: card.accent, marginTop: 10 }}>
                {card.value}
              </div>
            </div>
          );
        })}
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        {highlights.slice(0, 3).map((item, idx) => {
          const slide = spring({ frame: Math.max(0, frame - (45 + idx * 10)), fps, config: { damping: 18 } });
          return (
            <div
              key={idx}
              style={{
                background: "rgba(34, 211, 238, 0.08)",
                borderLeft: "5px solid #f59e0b",
                padding: "16px 24px",
                borderRadius: 12,
                fontSize: isPortrait ? 28 : 24,
                opacity: slide,
                transform: `translateX(${interpolate(slide, [0, 1], [-30, 0])}px)`,
              }}
            >
              {item}
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};
