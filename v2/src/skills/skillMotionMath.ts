import { Easing, interpolate, spring } from "remotion";
import type { EditingSkill, KeyframeTransform } from "./skillSchema";

const CUBIC_BEZIER_RE =
  /^cubic-bezier\(\s*([-+]?\d*\.?\d+)\s*,\s*([-+]?\d*\.?\d+)\s*,\s*([-+]?\d*\.?\d+)\s*,\s*([-+]?\d*\.?\d+)\s*\)$/i;

export type EvaluatedMotionState = {
  scale: number;
  x: number;
  y: number;
  rotation: number;
  opacity: number;
  blur_px: number;
  crop_y: number;
};

export type ScheduledAudioCue = {
  sfx_type: EditingSkill["audio_cues"][number]["sfx_type"];
  rawFromFrame: number;
  fromFrame: number;
  offset_ms: number;
  gain_db: number;
  volumeLinear: number;
};

const DEFAULT_MOTION_STATE: EvaluatedMotionState = {
  scale: 1,
  x: 0,
  y: 0,
  rotation: 0,
  opacity: 1,
  blur_px: 0,
  crop_y: 0,
};

/** Parse CSS cubic-bezier / linear easing strings into a Remotion EasingFunction. */
export function parseEasingFunction(easingStr: string): (t: number) => number {
  const clean = easingStr.trim().toLowerCase();
  if (clean === "linear") {
    return Easing.linear;
  }
  const match = clean.match(CUBIC_BEZIER_RE);
  if (match) {
    const x1 = Number(match[1]);
    const y1 = Number(match[2]);
    const x2 = Number(match[3]);
    const y2 = Number(match[4]);
    return Easing.bezier(x1, y1, x2, y2);
  }
  return Easing.inOut(Easing.ease);
}

function evaluateSingleTransform(
  t: KeyframeTransform,
  frame: number,
  fps: number,
  triggerFrame: number,
): number {
  const startFrame = triggerFrame + Math.round((t.delay_ms / 1000) * fps);
  const durationFrames = Math.max(1, Math.round((t.duration_ms / 1000) * fps));
  const localFrame = frame - startFrame;

  if (localFrame <= 0) {
    return t.from_val;
  }

  if (t.easing.trim().toLowerCase() === "spring") {
    const progress = spring({
      frame: localFrame,
      fps,
      durationInFrames: durationFrames,
      config: { damping: 14, stiffness: 180 },
    });
    return interpolate(progress, [0, 1], [t.from_val, t.to_val]);
  }

  if (localFrame >= durationFrames) {
    return t.to_val;
  }

  const easingFn = parseEasingFunction(t.easing);
  return interpolate(localFrame, [0, durationFrames], [t.from_val, t.to_val], {
    easing: easingFn,
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
}

/**
 * Evaluate compound multi-phase KeyframeTransforms at a given frame.
 * Transforms on the same property are ordered by delay_ms so sequential segments
 * (e.g. zoom in -> hold -> zoom out) compose cleanly.
 */
export function evaluateSkillMotion(
  skill: EditingSkill,
  frame: number,
  fps: number,
  triggerFrame: number = 0,
): EvaluatedMotionState {
  const state: EvaluatedMotionState = { ...DEFAULT_MOTION_STATE };
  const byProp = new Map<KeyframeTransform["property"], KeyframeTransform[]>();

  for (const t of skill.transforms) {
    const list = byProp.get(t.property) ?? [];
    list.push(t);
    byProp.set(t.property, list);
  }

  for (const [prop, items] of byProp.entries()) {
    const ordered = [...items].sort((a, b) => a.delay_ms - b.delay_ms);
    let active = ordered[0];
    for (const candidate of ordered) {
      const candidateStart = triggerFrame + Math.round((candidate.delay_ms / 1000) * fps);
      if (frame >= candidateStart) {
        active = candidate;
      }
    }
    let val = evaluateSingleTransform(active, frame, fps, triggerFrame);
    // Premiere / After Effects Effect Controls emit absolute frame centers (e.g. 960x540 or 1920x1080).
    // Normalize large origins (>= 480px) to relative CSS transform deltas around the initial keyframe.
    if ((prop === "x" || prop === "y") && Math.abs(ordered[0].from_val) >= 480) {
      val -= ordered[0].from_val;
    }
    // Normalize Premiere-style 0..100 opacity percentage cleanly if emitted > 1
    state[prop] = prop === "opacity" && val > 1.0 ? Math.min(1, val / 100) : val;
  }

  return state;
}

/**
 * Clamp evaluated skill motion when wrapping full-bleed TechReelV2 stage compositions
 * so extreme tutorial values (e.g. 0.5x scale-down or -360px upward pan) never clip
 * top captions (kinetic captions sit above y~420px) or leave empty gutters.
 * Uses asymmetric y bounds [-16, +64] to protect top caption clearance while allowing downward drift.
 */
export function clampStageMotionState(
  state: EvaluatedMotionState,
  minScale: number = 0.85,
  maxScale: number = 1.25,
  maxX: number = 64,
  minY: number = -16,
  maxY: number = 64,
): EvaluatedMotionState {
  return {
    ...state,
    scale: Math.min(maxScale, Math.max(minScale, state.scale)),
    x: Math.min(maxX, Math.max(-maxX, state.x)),
    y: Math.min(maxY, Math.max(minY, state.y)),
    opacity: Math.max(0.85, Math.min(1, state.opacity)),
    blur_px: Math.min(4, Math.max(0, state.blur_px)),
    crop_y: Math.min(18, Math.max(0, state.crop_y)),
  };
}

/** Map audio_cues sfx_type values to existing WAV stems under v2/assets/sfx/. */
export const SFX_ASSET_MAP: Record<
  Exclude<EditingSkill["audio_cues"][number]["sfx_type"], "none">,
  string
> = {
  whoosh: "whoosh_01.wav",
  hit: "sub_drop_01.wav",
  pop: "ui_pop_01.wav",
  click: "ui_click_01.wav",
  riser: "notify_01.wav",
  glitch: "notify_02.wav",
};

export function resolveSfxAssetFilename(
  sfxType: EditingSkill["audio_cues"][number]["sfx_type"],
): string | null {
  if (sfxType === "none") {
    return null;
  }
  return SFX_ASSET_MAP[sfxType] ?? null;
}

/**
 * Map audio cues (offset_ms relative to triggerFrame) to frame numbers and linear gains.
 * Suppresses 'whoosh'/'hit' cues if an existing transition SFX already fires within +/-200ms.
 */
export function resolveAudioSchedule(
  skill: EditingSkill,
  fps: number,
  triggerFrame: number = 0,
  existingTransitionOffsetsMs: readonly number[] = [],
): ScheduledAudioCue[] {
  return skill.audio_cues
    .filter((cue) => cue.sfx_type !== "none")
    .filter((cue) => {
      if (cue.sfx_type !== "whoosh" && cue.sfx_type !== "hit") {
        return true;
      }
      return !existingTransitionOffsetsMs.some((existingMs) => Math.abs(existingMs - cue.offset_ms) <= 200);
    })
    .map((cue) => {
      const rawFromFrame = triggerFrame + Math.round((cue.offset_ms / 1000) * fps);
      return {
        sfx_type: cue.sfx_type,
        rawFromFrame,
        fromFrame: Math.max(0, rawFromFrame),
        offset_ms: cue.offset_ms,
        gain_db: cue.gain_db,
        volumeLinear: Math.min(1, Math.max(0, Math.pow(10, cue.gain_db / 20))),
      };
    });
}
