import React from "react";
import { AbsoluteFill } from "remotion";
import type { EditingSkill } from "./skillSchema";
import { SkillMotion } from "./SkillMotion";

export type SkillPreviewProps = {
  skill: EditingSkill;
  triggerFrame?: number;
};

/** Deterministic 4s reproduction stage applying a compiled EditingSkill to sample UI footage. */
export const SkillPreview: React.FC<SkillPreviewProps> = ({
  skill,
  triggerFrame = 15,
}) => {
  return (
    <AbsoluteFill className="bg-[#090B10] p-12 text-slate-50">
      <SkillMotion skill={skill} triggerFrame={triggerFrame}>
        <div className="flex h-full w-full flex-col justify-between rounded-xl border border-slate-700/70 bg-slate-900/95 p-10 shadow-2xl">
          <div className="flex items-center justify-between border-b border-slate-800 pb-4">
            <span className="font-mono text-lg font-semibold tracking-wider text-cyan-400 uppercase">
              {skill.skill_id}
            </span>
            <span className="rounded-md border border-emerald-500/40 bg-emerald-500/15 px-3 py-1 font-mono text-sm text-emerald-300">
              {skill.compiler_target}
            </span>
          </div>
          <div className="my-auto flex flex-col gap-4">
            <h2 className="text-5xl font-extrabold tracking-tight text-slate-50">
              {skill.name}
            </h2>
            <p className="font-mono text-xl text-slate-300">
              {skill.implementation_notes}
            </p>
          </div>
          <div className="grid grid-cols-3 gap-4 border-t border-slate-800 pt-6 font-mono text-sm text-slate-400">
            <div>NLE: {skill.source_nle}</div>
            <div>Transforms: {skill.transforms.length}</div>
            <div>Audio Cues: {skill.audio_cues.length}</div>
          </div>
        </div>
      </SkillMotion>
    </AbsoluteFill>
  );
};
