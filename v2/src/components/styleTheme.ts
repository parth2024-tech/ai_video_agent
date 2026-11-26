import type { Timeline } from "../../schema/timeline";

export type ResolvedStyleTheme = {
  styleId: string;
  surfacePolarity: "dark" | "light" | "warm_paper";
  backgroundHex: string;
  surfaceCardHex: string;
  surfaceBorderHex: string;
  textPrimaryHex: string;
  textMutedHex: string;
  backdropTexture: "none" | "subtle_grid" | "paper_grain" | "blueprint_grid" | "radial_glow";
  headingFontFamily: string;
  captionStyle: "figma_box" | "marker_highlight" | "word_pop_block" | "minimal_underline";
  captionUppercase: boolean;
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
      styleId: "dark_macbook_studio_v1",
      surfacePolarity: "dark",
      backgroundHex: "#090B10",
      surfaceCardHex: "#0B101A",
      surfaceBorderHex: "#1E293B",
      textPrimaryHex: "#F8FAFC",
      textMutedHex: "#94A3B8",
      backdropTexture: "radial_glow",
      headingFontFamily: FONT_STACK.sans,
      captionStyle: "figma_box",
      captionUppercase: false,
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
    letterboxBars: Boolean(style.letterbox_bars),
    isLightSurface: polarity !== "dark",
  };
}
