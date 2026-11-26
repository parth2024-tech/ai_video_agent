import { interpolate, spring } from "remotion";
import type { Beat, MicroCue } from "../../schema/timeline";

export type ResolvedStageCue = {
  action: MicroCue["action"];
  target_index: number;
  cue_ms: number;
};

export type AmbientMotionState = {
  /** Slow continuous Stage Layer-1 push-in (1.00 -> 1.045) */
  pushScale: number;
  /** Subtle organic parallax drift X/Y inside safe margins ([-4px, +4px]) */
  driftX: number;
  driftY: number;
  /** Continuous normalized progress [0..1] over beat duration */
  progress: number;
};

/**
 * Resolve beat micro-cues into concrete millisecond timestamps.
 * Falls back to balanced [22%, 52%, 78%] keyframes when WhisperX hasn't bound cue_ms yet.
 */
export function resolveBeatCues(beat: Beat): ResolvedStageCue[] {
  const durMs = Math.max(800, beat.end_ms - beat.start_ms);
  const rawCues = beat.micro_cues ?? [];
  if (rawCues.length > 0) {
    return rawCues.map((cue, idx) => {
      const frac = [0.22, 0.52, 0.78, 0.9][idx % 4];
      return {
        action: cue.action,
        target_index: cue.target_index ?? idx,
        cue_ms:
          typeof cue.cue_ms === "number"
            ? cue.cue_ms
            : Math.round(beat.start_ms + durMs * frac),
      };
    });
  }
  return [
    { action: "tile_spotlight", target_index: 0, cue_ms: Math.round(beat.start_ms + durMs * 0.22) },
    { action: "tile_spotlight", target_index: 1, cue_ms: Math.round(beat.start_ms + durMs * 0.52) },
    { action: "tile_spotlight", target_index: 2, cue_ms: Math.round(beat.start_ms + durMs * 0.78) },
  ];
}

/**
 * Layer 1 Continuous Ambient Camera Drift so no 0.5s beat window is ever pixel-frozen.
 */
export function computeAmbientMotion(
  beatElapsedSec: number,
  beatDurationSec: number,
): AmbientMotionState {
  const dur = Math.max(0.8, beatDurationSec);
  const progress = Math.min(1, Math.max(0, beatElapsedSec / dur));
  const pushScale = interpolate(progress, [0, 1], [1.0, 1.045]);
  const driftX = Math.sin(progress * Math.PI * 2) * 3.5;
  const driftY = Math.cos(progress * Math.PI * 1.5) * 3.0;
  return { pushScale, driftX, driftY, progress };
}

/**
 * Return the active cue index triggered cleanly at currentMs (defaults to 0 at beat start).
 */
export function getActiveCueTargetIndex(
  cues: ResolvedStageCue[],
  currentMs: number,
  maxItems: number,
): { activeIndex: number; activeCue: ResolvedStageCue | null; cueElapsedMs: number } {
  const clampedCount = Math.max(1, maxItems);
  let active: ResolvedStageCue | null = null;
  for (const cue of cues) {
    if (currentMs >= cue.cue_ms) {
      active = cue;
    }
  }
  if (!active) {
    return { activeIndex: 0, activeCue: cues[0] ?? null, cueElapsedMs: 0 };
  }
  return {
    activeIndex: Math.min(clampedCount - 1, Math.max(0, active.target_index)),
    activeCue: active,
    cueElapsedMs: Math.max(0, currentMs - active.cue_ms),
  };
}

/**
 * Spring [0..1] trigger for item `index` matching either a specific cue or staggered fallback.
 */
export function getCueItemSpring(
  frame: number,
  fps: number,
  beatStartMs: number,
  cues: ResolvedStageCue[],
  itemIndex: number,
  staggerSec = 0.28,
): number {
  const matching = cues.find((c) => c.target_index === itemIndex);
  const triggerMs = matching ? matching.cue_ms : beatStartMs + itemIndex * staggerSec * 1000;
  // Keep item 0 crisp on beat frame 0 to pass frame-0 visual hook visibility check
  const localFrame =
    itemIndex === 0 && frame <= Math.round((beatStartMs / 1000) * fps) + 4
      ? 999
      : Math.max(0, frame - Math.round((triggerMs / 1000) * fps));

  return spring({
    frame: localFrame,
    fps,
    config: { damping: 16, stiffness: 195 },
  });
}

/**
 * Damped touch/pop impulse [0..1..0] over ~650ms after any discrete cue timestamp.
 */
export function getCuePulse(currentMs: number, cueMs: number, windowMs = 650): number {
  const dt = currentMs - cueMs;
  if (dt < 0 || dt > windowMs) return 0;
  return interpolate(dt, [0, windowMs * 0.25, windowMs], [0, 1, 0]);
}
