import React from "react";
import { Composition, CalculateMetadataFunction } from "remotion";
import { TechReelV2, TechReelV2Props } from "./compositions/TechReelV2";
import { TimelineSchema } from "../schema/timeline";
import dummyTimelineJson from "../schema/dummy_timeline.json";

const defaultTimeline = TimelineSchema.parse(dummyTimelineJson);

const calculateMetadata: CalculateMetadataFunction<TechReelV2Props> = ({
  props,
}) => {
  const parsed = TimelineSchema.parse(props.timeline);
  return {
    fps: parsed.fps,
    width: parsed.width,
    height: parsed.height,
    durationInFrames: Math.max(1, Math.round((parsed.duration_ms / 1000) * parsed.fps)),
    props: {
      ...props,
      timeline: parsed,
    },
  };
};

export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="TechReelV2"
      component={TechReelV2}
      durationInFrames={Math.round((defaultTimeline.duration_ms / 1000) * defaultTimeline.fps)}
      fps={defaultTimeline.fps}
      width={defaultTimeline.width}
      height={defaultTimeline.height}
      defaultProps={{
        timeline: defaultTimeline,
        showSafeZoneDebug: false,
        auditSafeZone: false,
      } satisfies TechReelV2Props}
      calculateMetadata={calculateMetadata}
    />
  );
};
