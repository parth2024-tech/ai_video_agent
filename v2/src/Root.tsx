import React from "react";
import { Composition, CalculateMetadataFunction } from "remotion";
import { TechReelV2, TechReelV2Props } from "./compositions/TechReelV2";
import { SkillPreview, SkillPreviewProps } from "./skills/SkillPreview";
import { parseEditingSkill } from "./skills/skillSchema";
import { TimelineSchema } from "../schema/timeline";
import dummyTimelineJson from "../schema/dummy_timeline.json";

const defaultTimeline = TimelineSchema.parse(dummyTimelineJson);

const defaultPreviewSkill = parseEditingSkill({
  skill_id: "default_skill_preview",
  name: "Punch-In Scale Preview",
  category: "camera_move",
  source_url: "local://default",
  source_nle: "premiere",
  narrative_intent: ["emphasize_metric"],
  trigger_condition: "Highlight focal UI element",
  anti_patterns: ["Abrupt un-eased snap"],
  transforms: [
    {
      property: "scale",
      from_val: 1.0,
      to_val: 1.45,
      delay_ms: 0,
      duration_ms: 500,
      easing: "cubic-bezier(0.16, 1, 0.3, 1)",
    },
  ],
  hold_ms: 1000,
  audio_cues: [{ sfx_type: "whoosh", offset_ms: -60, gain_db: -14 }],
  after_window_sec: [0, 4],
  compiler_target: "remotion_interpolate",
  implementation_notes: "Default fallback fixture for Remotion SkillPreview composition.",
});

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
    <>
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
      <Composition
        id="SkillPreview"
        component={SkillPreview}
        durationInFrames={120}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={{
          skill: defaultPreviewSkill,
          triggerFrame: 15,
        } satisfies SkillPreviewProps}
      />
    </>
  );
};
