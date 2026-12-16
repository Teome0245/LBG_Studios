import React from "react";
import { Composition } from "remotion";
import { PrimeWorldPulse, PrimeWorldProps } from "./PrimeWorldPulse";
import defaultProps from "../props.example.json";

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="PrimeWorldPulsePortrait"
        component={PrimeWorldPulse}
        durationInFrames={300}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={defaultProps as PrimeWorldProps}
      />
      <Composition
        id="PrimeWorldPulseLandscape"
        component={PrimeWorldPulse}
        durationInFrames={300}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={defaultProps as PrimeWorldProps}
      />
    </>
  );
};
