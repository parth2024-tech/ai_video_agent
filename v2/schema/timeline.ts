import { z } from "zod";

export const SafeZoneSchema = z.object({
  top: z.number().int().min(0).default(180),
  bottom: z.number().int().max(1920).default(1480),
  left: z.number().int().min(0).default(48),
  right: z.number().int().max(1080).default(920),
});

export const ScreenLineSchema = z.object({
  label: z.string().max(48),
  detail: z.string().max(72),
  tone: z.enum(["cyan", "emerald", "amber", "rose", "slate"]),
});

export const ScreenSchema = z.object({
  window_title: z.string().min(1).max(64),
  mode: z.enum([
    "terminal_remotes",
    "cloud_transfer",
    "finder_mount",
    "crypt_vault",
    "backup_check",
    "cta_dm",
  ]),
  command: z.string().max(96),
  subtitle: z.string().max(96).optional(),
  metric_label: z.string().max(48).optional(),
  metric_value: z.string().max(48).optional(),
  progress_pct: z.number().min(0).max(100).optional(),
  lines: z.array(ScreenLineSchema),
});

export const BeatSchema = z.object({
  id: z.number().int().min(1),
  start_ms: z.number().int().min(0),
  end_ms: z.number().int().min(1),
  camera_mode: z.enum([
    "HERO_ISOMETRIC",
    "SCREEN_FOCUS",
    "KEYBOARD_MACRO",
    "WIDE_DESK",
  ]),
  accent_color: z.string().regex(/^#[0-9a-fA-F]{6}$/),
  headline: z.string().min(1).max(140),
  highlight_phrase: z.string().min(1),
  notification: z
    .object({
      title: z.string().max(48),
      body: z.string().max(72),
    })
    .optional(),
  screen: ScreenSchema,
});

export const WordTimingSchema = z.object({
  word: z.string().min(1),
  start_ms: z.number().int().min(0),
  end_ms: z.number().int().min(1),
  beat_id: z.number().int().min(1),
  emphasis: z.boolean().default(false),
});

export const SfxEventSchema = z.object({
  type: z.enum([
    "keystroke",
    "ui_pop",
    "whoosh_in",
    "notify_chime",
    "success_tick",
  ]),
  at_ms: z.number().int().min(0),
  gain_db: z.number().min(-48).max(6),
});

export const TimelineSchema = z.object({
  version: z.literal("2.0"),
  topic: z.string().min(1),
  fps: z.union([z.literal(30), z.literal(60)]).default(60),
  width: z.literal(1080),
  height: z.literal(1920),
  duration_ms: z.number().int().min(500),
  safe_zone: SafeZoneSchema,
  beats: z.array(BeatSchema).min(1),
  words: z.array(WordTimingSchema),
  sfx_events: z.array(SfxEventSchema),
});

export type SafeZone = z.infer<typeof SafeZoneSchema>;
export type ScreenLine = z.infer<typeof ScreenLineSchema>;
export type Beat = z.infer<typeof BeatSchema>;
export type WordTiming = z.infer<typeof WordTimingSchema>;
export type SfxEvent = z.infer<typeof SfxEventSchema>;
export type Timeline = z.infer<typeof TimelineSchema>;
