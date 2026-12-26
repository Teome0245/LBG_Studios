import React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import {
  AdvancingMatte,
  BeatPulseGrid,
  InkName,
  KineticType,
  ResolutionCut,
  resolveInkPalette,
} from "./cineticPrimitives";

export interface CineticShowcaseProps {
  brand: string;
  hook: string;
  highlightWords: string[];
  subtitle: string;
  cta: string;
  ink?: InkName;
  bpm?: number;
  day: number;
  active_npcs: number;
  colonies_count: number;
  buildings_count: number;
  trails_count: number;
  featureTitle: string;
  featureLines: string[];
}

export const CineticShowcase: React.FC<CineticShowcaseProps> = ({
  brand,
  hook,
  highlightWords,
  subtitle,
  cta,
  ink = "cyan",
  bpm = 124,
  day,
  active_npcs,
  colonies_count,
  buildings_count,
  trails_count,
  featureTitle,
  featureLines,
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const isPortrait = height > width;
  const palette = resolveInkPalette(ink);
  const pad = isPortrait ? "96px 64px" : "64px 96px";

  const metrics = [
    { label: "JOUR", value: `J+${day}` },
    { label: "PNJ VIVANTS", value: `${Math.round(interpolate(frame, [66, 130], [0, active_npcs], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }))}` },
    { label: "COLONIES", value: `${colonies_count}` },
    { label: "BÂTIMENTS", value: `${buildings_count}` },
    { label: "PISTES", value: `${Math.round(interpolate(frame, [72, 138], [0, trails_count], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }))}` },
  ];

  return (
    <AbsoluteFill
      style={{
        background: "linear-gradient(155deg, #04070d 0%, #09111f 55%, #040509 100%)",
        color: palette.text,
        fontFamily: "Inter, system-ui, sans-serif",
      }}
    >
      <BeatPulseGrid bpm={bpm} palette={palette} gridSize={isPortrait ? 72 : 64} />

      {/* Acte 1 (0–64 f) : Hook en action */}
      <ResolutionCut startFrame={0} endFrame={64} transitionFrames={8} palette={palette}>
        <AbsoluteFill style={{ padding: pad, justifyContent: "center", gap: 36 }}>
          <AdvancingMatte startFrame={0} durationFrames={16} direction="left" palette={palette}>
            <div style={{ display: "flex", flexDirection: "column", gap: 28 }}>
              <div
                style={{
                  alignSelf: "flex-start",
                  padding: "10px 22px",
                  borderRadius: 999,
                  border: `1.5px solid ${palette.border}`,
                  background: palette.surface,
                  color: palette.accent,
                  fontSize: isPortrait ? 24 : 20,
                  letterSpacing: 3,
                  fontWeight: 800,
                }}
              >
                {brand}
              </div>
              <KineticType
                text={hook}
                startFrame={4}
                staggerFrames={4}
                highlightWords={highlightWords}
                palette={palette}
                fontSize={isPortrait ? 82 : 76}
              />
              <p style={{ margin: 0, fontSize: isPortrait ? 34 : 28, color: palette.muted, maxWidth: 920 }}>
                {subtitle}
              </p>
            </div>
          </AdvancingMatte>
        </AbsoluteFill>
      </ResolutionCut>

      {/* Acte 2 (58–186 f) : Métriques live rythmées */}
      <ResolutionCut startFrame={58} endFrame={186} transitionFrames={9} palette={palette}>
        <AbsoluteFill style={{ padding: pad, justifyContent: "center", gap: 40 }}>
          <div style={{ fontSize: isPortrait ? 28 : 24, letterSpacing: 3, fontWeight: 800, color: palette.accent }}>
            MÉTRIQUES LIVE · SCRAPALTAÏ
          </div>
          <div
            style={{
              display: "grid",
              gridTemplateColumns: isPortrait ? "1fr 1fr" : "repeat(5, 1fr)",
              gap: 24,
            }}
          >
            {metrics.map((m, idx) => {
              const pop = spring({
                frame: Math.max(0, frame - (66 + idx * 6)),
                fps,
                config: { damping: 13, stiffness: 160 },
              });
              const accent = idx % 2 === 0 ? palette.accent : palette.secondary;
              return (
                <div
                  key={m.label}
                  style={{
                    background: palette.surface,
                    border: `1.5px solid ${accent}66`,
                    borderRadius: 22,
                    padding: isPortrait ? "34px 26px" : "28px 22px",
                    opacity: pop,
                    transform: `translateY(${interpolate(pop, [0, 1], [28, 0])}px) scale(${interpolate(pop, [0, 1], [0.9, 1])})`,
                    boxShadow: `0 12px 32px rgba(0,0,0,0.35)`,
                  }}
                >
                  <div style={{ fontSize: 18, letterSpacing: 2, color: palette.muted, fontWeight: 700 }}>
                    {m.label}
                  </div>
                  <div style={{ fontSize: isPortrait ? 58 : 48, fontWeight: 900, color: accent, marginTop: 10 }}>
                    {m.value}
                  </div>
                </div>
              );
            })}
          </div>
        </AbsoluteFill>
      </ResolutionCut>

      {/* Acte 3 (180–258 f) : Focus transformation */}
      <ResolutionCut startFrame={180} endFrame={258} transitionFrames={8} palette={palette}>
        <AbsoluteFill style={{ padding: pad, justifyContent: "center", gap: 32 }}>
          <AdvancingMatte startFrame={184} durationFrames={18} direction="up" palette={palette}>
            <div style={{ display: "flex", flexDirection: "column", gap: 26 }}>
              <KineticType
                text={featureTitle}
                startFrame={186}
                staggerFrames={3}
                highlightWords={highlightWords}
                palette={palette}
                fontSize={isPortrait ? 68 : 60}
              />
              {featureLines.slice(0, 3).map((line, idx) => {
                const slide = spring({
                  frame: Math.max(0, frame - (196 + idx * 9)),
                  fps,
                  config: { damping: 16, stiffness: 150 },
                });
                return (
                  <div
                    key={idx}
                    style={{
                      background: palette.surface,
                      borderLeft: `6px solid ${palette.accent}`,
                      borderRadius: 14,
                      padding: "20px 26px",
                      fontSize: isPortrait ? 32 : 26,
                      opacity: slide,
                      transform: `translateX(${interpolate(slide, [0, 1], [-40, 0])}px)`,
                    }}
                  >
                    {line}
                  </div>
                );
              })}
            </div>
          </AdvancingMatte>
        </AbsoluteFill>
      </ResolutionCut>

      {/* Acte 4 (252–300 f) : Clôture */}
      <ResolutionCut startFrame={252} endFrame={300} transitionFrames={6} palette={palette}>
        <AbsoluteFill style={{ padding: pad, justifyContent: "center", alignItems: "center", gap: 28, textAlign: "center" }}>
          <div style={{ fontSize: isPortrait ? 30 : 24, letterSpacing: 4, fontWeight: 800, color: palette.accent }}>
            {brand}
          </div>
          <KineticType
            text={cta}
            startFrame={256}
            staggerFrames={4}
            highlightWords={["LBG", "Scrapaltaï", "Lia", "local"]}
            palette={palette}
            fontSize={isPortrait ? 66 : 62}
            align="center"
          />
          <div
            style={{
              width: 180,
              height: 6,
              borderRadius: 99,
              background: palette.accent,
              boxShadow: `0 0 24px ${palette.glow}`,
            }}
          />
        </AbsoluteFill>
      </ResolutionCut>
    </AbsoluteFill>
  );
};
