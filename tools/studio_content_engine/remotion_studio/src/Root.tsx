import React from "react";
import { Composition } from "remotion";
import { PrimeWorldPulse } from "./PrimeWorldPulse";
import { CineticShowcase } from "./CineticShowcase";
import defaultProps from "../props.example.json";
import cineticDefaultProps from "../cinetic_props.example.json";

const PrimeWorldPulseComp = PrimeWorldPulse as unknown as React.FC<Record<string, unknown>>;
const CineticShowcaseComp = CineticShowcase as unknown as React.FC<Record<string, unknown>>;

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="PrimeWorldPulsePortrait"
        component={PrimeWorldPulseComp}
        durationInFrames={300}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={defaultProps as unknown as Record<string, unknown>}
      />
      <Composition
        id="PrimeWorldPulseLandscape"
        component={PrimeWorldPulseComp}
        durationInFrames={300}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={defaultProps as unknown as Record<string, unknown>}
      />
      <Composition
        id="CineticShowcasePortrait"
        component={CineticShowcaseComp}
        durationInFrames={300}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={cineticDefaultProps as unknown as Record<string, unknown>}
      />
      <Composition
        id="CineticShowcaseLandscape"
        component={CineticShowcaseComp}
        durationInFrames={300}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={cineticDefaultProps as unknown as Record<string, unknown>}
      />
    </>
  );
};
