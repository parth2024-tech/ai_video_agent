import { z } from "zod";

const CUBIC_BEZIER_RE =
  /^cubic-bezier\(\s*([-+]?\d*\.?\d+)\s*,\s*([-+]?\d*\.?\d+)\s*,\s*([-+]?\d*\.?\d+)\s*,\s*([-+]?\d*\.?\d+)\s*\)$/;

export const AudioCueSchema = z.object({
  sfx_type: z.enum(["whoosh", "riser", "hit", "pop", "click", "glitch", "none"]),
  offset_ms: z.number().int().min(-5000).max(5000),
  gain_db: z.number().min(-30).max(0).default(-14.0),
});

export const KeyframeTransformSchema = z.object({
  property: z.enum(["scale", "x", "y", "rotation", "opacity", "blur_px", "crop_y"]),
  from_val: z.number().finite(),
  to_val: z.number().finite(),
  delay_ms: z.number().int().min(0).max(30000).default(0),
  duration_ms: z.number().int().min(1).max(5000),
  easing: z
    .string()
    .refine(
      (val) => {
        const clean = val.trim().toLowerCase();
        if (clean === "linear" || clean === "spring") {
          return true;
        }
        const m = clean.match(CUBIC_BEZIER_RE);
        if (!m) {
          return false;
        }
        const x1 = Number(m[1]);
        const x2 = Number(m[3]);
        return (
          Number.isFinite(x1) &&
          Number.isFinite(Number(m[2])) &&
          Number.isFinite(x2) &&
          Number.isFinite(Number(m[4])) &&
          x1 >= 0 &&
          x1 <= 1 &&
          x2 >= 0 &&
          x2 <= 1
        );
      },
      { message: "Invalid easing: expected 'linear', 'spring', or 'cubic-bezier(x1,y1,x2,y2)'" },
    ),
});

export const EditingSkillSchema = z.object({
  schema_version: z.string().default("editing-skill-v1"),
  skill_id: z.string().regex(/^[a-z][a-z0-9_]{2,63}$/),
  name: z.string().min(3).max(120),
  category: z.enum([
    "transition",
    "motion_graphics",
    "kinetic_typography",
    "camera_move",
    "pacing_cut",
    "color_grade",
  ]),
  source_url: z.string().min(3),
  source_nle: z.enum([
    "premiere",
    "after_effects",
    "davinci",
    "capcut",
    "final_cut",
    "other",
  ]),
  narrative_intent: z.array(z.string().min(1)).min(1),
  trigger_condition: z.string().min(5).max(320),
  anti_patterns: z.array(z.string().min(1)).min(1),
  transforms: z.array(KeyframeTransformSchema).min(1),
  hold_ms: z.number().int().min(0).max(30000).default(0),
  audio_cues: z.array(AudioCueSchema).default([]),
  before_window_sec: z.tuple([z.number(), z.number()]).nullable().optional(),
  after_window_sec: z.tuple([z.number(), z.number()]),
  compiler_target: z.enum([
    "remotion_spring",
    "remotion_interpolate",
    "ffmpeg_filter",
    "shader_glsl",
  ]),
  implementation_notes: z.string().min(5).max(1000),
});

export type AudioCue = z.infer<typeof AudioCueSchema>;
export type KeyframeTransform = z.infer<typeof KeyframeTransformSchema>;
export type EditingSkill = z.infer<typeof EditingSkillSchema>;

export function parseEditingSkill(raw: unknown): EditingSkill {
  return EditingSkillSchema.parse(raw);
}
