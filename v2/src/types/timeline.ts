/* eslint-disable */ /* Auto-generated from v2/schema/timeline_model.py via just schema-gen. DO NOT EDIT BY HAND. */

export type Version = "2.0";
export type Topic = string;
export type Fps = 30 | 60;
export type Width = 1080;
export type Height = 1920;
export type DurationMs = number;
export type Top = number;
export type Bottom = number;
export type Left = number;
export type Right = number;
/**
 * @minItems 1
 */
export type Beats = [Beat, ...Beat[]];
export type Id = number;
export type StartMs = number;
export type EndMs = number;
export type Eyebrow = string;
export type ShotType = "laptop_3d" | "kinetic_hook" | "flow_diagram";
export type CameraMode = "HERO_ISOMETRIC" | "SCREEN_FOCUS" | "KEYBOARD_MACRO" | "WIDE_DESK";
export type AccentColor = string;
export type DisplayText = string;
export type SpokenText = string;
export type HighlightPhrase = string;
export type Title = string;
export type Body = string;
export type WindowTitle = string;
export type Mode = "terminal_remotes" | "cloud_transfer" | "finder_mount" | "crypt_vault" | "backup_check" | "cta_dm";
export type Command = string;
export type Prompt = string | null;
export type Subtitle = string | null;
export type MetricLabel = string | null;
export type MetricValue = string | null;
export type ProgressPct = number | null;
export type Label = string;
export type Detail = string;
export type Tone = "cyan" | "emerald" | "amber" | "rose" | "slate";
export type Lines = ScreenLine[];
export type Word = string;
export type StartMs1 = number;
export type EndMs1 = number;
export type BeatId = number;
export type Emphasis = boolean;
export type Words = WordTiming[];
export type Type = "keystroke" | "ui_pop" | "whoosh_in" | "notify_chime" | "success_tick";
export type AtMs = number;
export type GainDb = number;
export type SfxEvents = SfxEvent[];

/**
 * Canonical timeline manifest for the v2 Remotion + Audio/NVENC pipeline.
 */
export interface VideoTimelineV2 {
  version: Version;
  topic: Topic;
  fps: Fps;
  width: Width;
  height: Height;
  duration_ms: DurationMs;
  safe_zone: SafeZone;
  beats: Beats;
  words: Words;
  sfx_events: SfxEvents;
}
export interface SafeZone {
  top: Top;
  bottom: Bottom;
  left: Left;
  right: Right;
}
export interface Beat {
  id: Id;
  start_ms: StartMs;
  end_ms: EndMs;
  eyebrow: Eyebrow;
  shot_type: ShotType;
  camera_mode: CameraMode;
  accent_color: AccentColor;
  display_text: DisplayText;
  spoken_text: SpokenText;
  highlight_phrase: HighlightPhrase;
  notification?: Notification | null;
  screen: Screen;
}
export interface Notification {
  title: Title;
  body: Body;
}
export interface Screen {
  window_title: WindowTitle;
  mode: Mode;
  command: Command;
  prompt?: Prompt;
  subtitle?: Subtitle;
  metric_label?: MetricLabel;
  metric_value?: MetricValue;
  progress_pct?: ProgressPct;
  lines: Lines;
}
export interface ScreenLine {
  label: Label;
  detail: Detail;
  tone: Tone;
}
export interface WordTiming {
  word: Word;
  start_ms: StartMs1;
  end_ms: EndMs1;
  beat_id: BeatId;
  emphasis?: Emphasis;
}
export interface SfxEvent {
  type: Type;
  at_ms: AtMs;
  gain_db: GainDb;
}
