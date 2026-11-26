import React from "react";
import { useCurrentFrame, useVideoConfig } from "remotion";
import type { EditingSkill } from "./skillSchema";
import {
  clampStageMotionState,
  evaluateSkillMotion,
  resolveAudioSchedule,
} from "./skillMotionMath";

export type SkillMotionProps = {
  skill: EditingSkill;
  triggerFrame?: number;
  stageMode?: boolean;
  domCardMode?: boolean;
  children: React.ReactNode;
};

/**
 * Generic Remotion motion wrapper compiling any EditingSkill JSON into frame-accurate
 * transforms, CSS filters, and audio cue trigger timestamps.
 */
export const SkillMotion: React.FC<SkillMotionProps> = ({
  skill,
  triggerFrame = 0,
  stageMode = false,
  domCardMode = false,
  children,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const rawState = evaluateSkillMotion(skill, frame, fps, triggerFrame);
  const state = domCardMode
    ? clampStageMotionState(rawState, 0.93, 1.0, 4, -8, 12)
    : stageMode
      ? clampStageMotionState(rawState)
      : rawState;
  const cues = resolveAudioSchedule(skill, fps, triggerFrame);

  const transformCss = [
    `translate3d(${state.x.toFixed(2)}px, ${state.y.toFixed(2)}px, 0px)`,
    `scale(${state.scale.toFixed(4)})`,
    `rotate(${state.rotation.toFixed(2)}deg)`,
  ].join(" ");

  const filterCss = state.blur_px > 0.05 ? `blur(${state.blur_px.toFixed(2)}px)` : undefined;
  const clipCss =
    state.crop_y > 0.05 ? `inset(${Math.min(48, state.crop_y).toFixed(2)}% 0px)` : undefined;

  return (
    <div
      data-skill-id={skill.skill_id}
      data-skill-scale={state.scale.toFixed(3)}
      data-skill-stage-mode={stageMode ? "true" : "false"}
      data-skill-audio-cues={JSON.stringify(cues.map((c) => ({ sfx: c.sfx_type, fromFrame: c.fromFrame })))}
      style={{
        width: "100%",
        height: "100%",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        transform: transformCss,
        transformOrigin: "center center",
        opacity: state.opacity,
        filter: filterCss,
        clipPath: clipCss,
        willChange: "transform, opacity",
      }}
    >
      {children}
    </div>
  );
};
