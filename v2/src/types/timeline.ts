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
export type ShotType =
  | "laptop_3d"
  | "mobile_device"
  | "kinetic_hook"
  | "flow_diagram"
  | "editorial_card"
  | "bento_metrics"
  | "split_compare"
  | "card_stack"
  | "hero_metric"
  | "kinetic_statement";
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
export type SkillId = string | null;
export type AnchorWord = string;
export type Action =
  "tap_ripple" | "card_deal" | "tile_spotlight" | "gauge_sweep" | "scroll_to_item" | "badge_pop" | "highlight_sweep";
export type TargetIndex = number;
export type SfxHint = "soft_tap" | "ui_pop" | "tick" | "none";
export type CueMs = number | null;
export type MicroCues = MicroCue[];
export type ShowCallout = boolean;
export type SurfaceMode = "default" | "inverted";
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
export type SchemaVersion = string;
/**
 * snake_case unique identifier, e.g., punch_in_emphasis_v1
 */
export type SkillId1 = string;
export type Name = string;
export type Category =
  "transition" | "motion_graphics" | "kinetic_typography" | "camera_move" | "pacing_cut" | "color_grade";
export type SourceUrl = string;
export type SourceNle = "premiere" | "after_effects" | "davinci" | "capcut" | "final_cut" | "other";
/**
 * @minItems 1
 */
export type NarrativeIntent = [string, ...string[]];
export type TriggerCondition = string;
/**
 * @minItems 1
 */
export type AntiPatterns = [string, ...string[]];
/**
 * @minItems 1
 */
export type Transforms = [KeyframeTransform, ...KeyframeTransform[]];
export type Property = "scale" | "x" | "y" | "rotation" | "opacity" | "blur_px" | "crop_y";
export type FromVal = number;
export type ToVal = number;
/**
 * Start delay in milliseconds relative to skill trigger (enables multi-phase sequences)
 */
export type DelayMs = number;
export type DurationMs1 = number;
/**
 * CSS cubic-bezier(...) or 'linear' or 'spring'
 */
export type Easing = string;
export type HoldMs = number;
export type SfxType = "whoosh" | "riser" | "hit" | "pop" | "click" | "glitch" | "none";
/**
 * Milliseconds relative to visual trigger (negative = before cut)
 */
export type OffsetMs = number;
export type GainDb1 = number;
export type AudioCues = AudioCue[];
/**
 * [start, end]
 */
export type BeforeWindowSec = number[] | null;
/**
 * [start, end] of the final result preview
 */
export type AfterWindowSec = number[];
export type CompilerTarget = "remotion_spring" | "remotion_interpolate" | "ffmpeg_filter" | "shader_glsl";
export type ImplementationNotes = string;
export type StyleId = string;
export type Name1 = string;
export type SurfacePolarity = "dark" | "light" | "warm_paper";
export type BackgroundHex = string;
export type SurfaceCardHex = string;
export type SurfaceBorderHex = string;
export type TextPrimaryHex = string;
export type TextMutedHex = string;
export type BackdropTexture =
  "none" | "subtle_grid" | "dot_grid" | "paper_grain" | "blueprint_grid" | "radial_glow" | "soft_mesh";
export type FontFamilyHeading = "sans" | "serif" | "mono";
export type CaptionStyle =
  "figma_box" | "marker_highlight" | "word_pop_block" | "minimal_underline" | "clean_subtitle" | "brutalist_sticker";
export type CaptionUppercase = boolean;
export type CardBorderPx = number;
export type CardShadowStyle = "soft" | "hard_offset" | "glass" | "none";
export type CalloutSkin =
  "notification_pill" | "stat_badge" | "editorial_footnote" | "brutalist_sticker" | "glass_chip" | "none";
export type TransitionStyle = "spring_cut" | "slide_wipe" | "radial_mask" | "cross_zoom_blur" | "card_shuffle";
export type LetterboxBars = boolean;
export type DefaultEasing = string;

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
  skills?: Skills;
  style?: VideoStyleSpec | null;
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
  skill_id?: SkillId;
  micro_cues?: MicroCues;
  show_callout?: ShowCallout;
  surface_mode?: SurfaceMode;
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
export interface MicroCue {
  anchor_word: AnchorWord;
  action: Action;
  target_index?: TargetIndex;
  sfx_hint?: SfxHint;
  cue_ms?: CueMs;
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
export interface Skills {
  [k: string]: EditingSkill;
}
export interface EditingSkill {
  schema_version?: SchemaVersion;
  skill_id: SkillId1;
  name: Name;
  category: Category;
  source_url: SourceUrl;
  source_nle: SourceNle;
  narrative_intent: NarrativeIntent;
  trigger_condition: TriggerCondition;
  anti_patterns: AntiPatterns;
  transforms: Transforms;
  hold_ms?: HoldMs;
  audio_cues?: AudioCues;
  before_window_sec?: BeforeWindowSec;
  after_window_sec: AfterWindowSec;
  compiler_target: CompilerTarget;
  implementation_notes: ImplementationNotes;
  [k: string]: unknown;
}
export interface KeyframeTransform {
  property: Property;
  from_val: FromVal;
  to_val: ToVal;
  delay_ms?: DelayMs;
  duration_ms: DurationMs1;
  easing: Easing;
  [k: string]: unknown;
}
export interface AudioCue {
  sfx_type: SfxType;
  offset_ms: OffsetMs;
  gain_db?: GainDb1;
  [k: string]: unknown;
}
export interface VideoStyleSpec {
  style_id: StyleId;
  name: Name1;
  surface_polarity?: SurfacePolarity;
  background_hex: BackgroundHex;
  surface_card_hex: SurfaceCardHex;
  surface_border_hex: SurfaceBorderHex;
  text_primary_hex: TextPrimaryHex;
  text_muted_hex: TextMutedHex;
  backdrop_texture?: BackdropTexture;
  font_family_heading?: FontFamilyHeading;
  caption_style?: CaptionStyle;
  caption_uppercase?: CaptionUppercase;
  card_border_px?: CardBorderPx;
  card_shadow_style?: CardShadowStyle;
  callout_skin?: CalloutSkin;
  transition_style?: TransitionStyle;
  letterbox_bars?: LetterboxBars;
  default_easing?: DefaultEasing;
}
