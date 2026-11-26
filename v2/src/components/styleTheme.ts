import type { CSSProperties } from "react";
import type { Timeline } from "../../schema/timeline";

export type ResolvedStyleTheme = {
  styleId: string;
  surfacePolarity: "dark" | "light" | "warm_paper";
  backgroundHex: string;
  surfaceCardHex: string;
  surfaceBorderHex: string;
  textPrimaryHex: string;
  textMutedHex: string;
  backdropTexture:
    | "none"
    | "subtle_grid"
    | "dot_grid"
    | "paper_grain"
    | "blueprint_grid"
    | "radial_glow"
    | "soft_mesh";
  headingFontFamily: string;
  captionStyle:
    | "figma_box"
    | "marker_highlight"
    | "word_pop_block"
    | "minimal_underline"
    | "clean_subtitle"
    | "brutalist_sticker";
  captionUppercase: boolean;
  cardBorderPx: number;
  cardShadowStyle: "soft" | "hard_offset" | "glass" | "none";
  calloutSkin:
    | "notification_pill"
    | "stat_badge"
    | "editorial_footnote"
    | "brutalist_sticker"
    | "glass_chip"
    | "none";
  transitionStyle:
    | "spring_cut"
    | "slide_wipe"
    | "radial_mask"
    | "cross_zoom_blur"
    | "card_shuffle";
  letterboxBars: boolean;
  isLightSurface: boolean;
};

const FONT_STACK: Record<"sans" | "serif" | "mono", string> = {
  sans: "'Inter', 'Helvetica Neue', system-ui, -apple-system, sans-serif",
  serif: "'Georgia', 'Iowan Old Style', 'Times New Roman', serif",
  mono: "'JetBrains Mono', ui-monospace, SFMono-Regular, monospace",
};

export function hexLuminance(hex: string): number {
  const clean = hex.replace("#", "");
  if (clean.length !== 6) return 0;
  const toLin = (c8: number) => {
    const c = c8 / 255;
    return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
  };
  const r = toLin(parseInt(clean.slice(0, 2), 16));
  const g = toLin(parseInt(clean.slice(2, 4), 16));
  const b = toLin(parseInt(clean.slice(4, 6), 16));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrastInkOn(bgHex: string): string {
  return hexLuminance(bgHex) > 0.42 ? "#090B10" : "#F8FAFC";
}

export function resolveCardChrome(
  theme: ResolvedStyleTheme,
  accentHex: string,
): CSSProperties {
  const borderColor =
    theme.cardShadowStyle === "hard_offset"
      ? theme.surfaceBorderHex
      : theme.isLightSurface
        ? theme.surfaceBorderHex
        : theme.cardShadowStyle === "glass"
          ? `${accentHex}44`
          : theme.surfaceBorderHex;

  const boxShadow =
    theme.cardShadowStyle === "hard_offset"
      ? `6px 6px 0px ${theme.surfaceBorderHex}`
      : theme.cardShadowStyle === "none"
        ? "none"
        : theme.cardShadowStyle === "glass"
          ? theme.isLightSurface
            ? "0 18px 46px -18px rgba(15, 23, 42, 0.14), inset 0 1px 0 rgba(255, 255, 255, 0.90)"
            : "0 20px 50px -18px rgba(0, 0, 0, 0.45), inset 0 1px 0 rgba(255, 255, 255, 0.10)"
          : theme.isLightSurface
            ? "0 16px 42px -18px rgba(15, 23, 42, 0.14)"
            : `0 20px 56px -22px ${accentHex}2A`;

  return {
    backgroundColor:
      theme.cardShadowStyle === "glass"
        ? theme.isLightSurface
          ? "rgba(255, 255, 255, 0.84)"
          : "rgba(19, 30, 54, 0.76)"
        : theme.surfaceCardHex,
    borderWidth: `${theme.cardBorderPx}px`,
    borderStyle: "solid",
    borderColor,
    boxShadow,
    backdropFilter: theme.cardShadowStyle === "glass" ? "blur(14px)" : undefined,
  };
}

export function toneColorForSurface(
  tone: string,
  isLightSurface: boolean,
): string {
  if (isLightSurface) {
    switch (tone) {
      case "cyan":
        return "#0369A1";
      case "emerald":
        return "#047857";
      case "amber":
        return "#B45309";
      case "rose":
        return "#BE123C";
      default:
        return "#334155";
    }
  }
  switch (tone) {
    case "cyan":
      return "#38BDF8";
    case "emerald":
      return "#34D399";
    case "amber":
      return "#FBBF24";
    case "rose":
      return "#FB7185";
    default:
      return "#94A3B8";
  }
}

export function resolveStyleTheme(style?: Timeline["style"] | null): ResolvedStyleTheme {
  if (!style) {
    return {
      styleId: "dev_macbook_3d",
      surfacePolarity: "dark",
      backgroundHex: "#090B10",
      surfaceCardHex: "#0B101A",
      surfaceBorderHex: "#1E293B",
      textPrimaryHex: "#F8FAFC",
      textMutedHex: "#94A3B8",
      backdropTexture: "dot_grid",
      headingFontFamily: FONT_STACK.mono,
      captionStyle: "figma_box",
      captionUppercase: false,
      cardBorderPx: 1,
      cardShadowStyle: "soft",
      calloutSkin: "notification_pill",
      transitionStyle: "spring_cut",
      letterboxBars: false,
      isLightSurface: false,
    };
  }
  const polarity = style.surface_polarity ?? "dark";
  return {
    styleId: style.style_id,
    surfacePolarity: polarity,
    backgroundHex: style.background_hex,
    surfaceCardHex: style.surface_card_hex,
    surfaceBorderHex: style.surface_border_hex,
    textPrimaryHex: style.text_primary_hex,
    textMutedHex: style.text_muted_hex,
    backdropTexture: style.backdrop_texture ?? "radial_glow",
    headingFontFamily: FONT_STACK[style.font_family_heading ?? "sans"],
    captionStyle: style.caption_style ?? "figma_box",
    captionUppercase: Boolean(style.caption_uppercase),
    cardBorderPx: style.card_border_px ?? 1,
    cardShadowStyle: style.card_shadow_style ?? "soft",
    calloutSkin: style.callout_skin ?? "notification_pill",
    transitionStyle: style.transition_style ?? "spring_cut",
    letterboxBars: Boolean(style.letterbox_bars),
    isLightSurface: polarity !== "dark",
  };
}
