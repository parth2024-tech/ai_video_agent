import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { Beat } from "../../schema/timeline";
import type { ResolvedStyleTheme } from "./styleTheme";

const META_LABEL_BAN = new Set([
  "TRACK",
  "BENEFIT",
  "PROOF",
  "MODE",
  "CORE",
  "OUT",
  "ACTION",
  "CMD",
  "FEATURE",
  "ENGINE",
  "HOOK",
]);

/**
 * Strip numeric prefixes (`01 / `) and template meta-words (`FEATURE`, `TRACK`, etc.)
 * so rendered eyebrows never leak internal prompt scaffolding.
 */
export function cleanStageEyebrow(eyebrow: string, fallback = "Insight"): string {
  const withoutIndex = eyebrow.replace(/^\d+\s*\/\s*/, "").trim();
  const up = withoutIndex.toUpperCase();
  if (!withoutIndex || META_LABEL_BAN.has(up)) {
    return fallback;
  }
  return withoutIndex;
}

/**
 * Replace any accidental template row label (`TRACK`/`BENEFIT`/`PROOF`) with crisp domain wording.
 */
export function cleanBadgeLabel(label: string, fallback = "Check"): string {
  const trimmed = label.trim();
  if (!trimmed || META_LABEL_BAN.has(trimmed.toUpperCase())) {
    return fallback;
  }
  return trimmed;
}

export function inferCurrencySymbol(beat: Beat): string {
  const blob = [
    beat.display_text,
    beat.screen.subtitle ?? "",
    beat.screen.metric_value ?? "",
    ...beat.screen.lines.map((l) => `${l.label} ${l.detail}`),
  ]
    .join(" ")
    .toLowerCase();

  if (/\b(?:upi|cibil|paisa|form\s*16|ctc|rupee|inr|lakh|crore|sebi|rbi|sip|ppf|nps)\b/.test(blob)) {
    return "₹";
  }
  if (/\b(?:euro|eur|iban)\b/.test(blob)) {
    return "€";
  }
  if (/\b(?:gbp|pound|sterling)\b/.test(blob)) {
    return "£";
  }
  return "$";
}

export type GlyphKind =
  | "shield"
  | "gauge"
  | "calculator"
  | "wallet"
  | "chart"
  | "bolt"
  | "check";

export function pickDomainGlyphKind(text: string): GlyphKind {
  const low = text.toLowerCase();
  if (/\b(?:scam|fraud|safe|protect|shield|alert|otp|security|encrypt|vault|block)\b/.test(low)) {
    return "shield";
  }
  if (/\b(?:cibil|score|credit|rating|health|limit|750)\b/.test(low)) {
    return "gauge";
  }
  if (/\b(?:tax|form\s*16|ctc|salary|deduct|regime|slab|exempt)\b/.test(low)) {
    return "calculator";
  }
  if (/\b(?:upi|bank|savings|account|budget|spend|pay|money|rupee|wallet)\b/.test(low)) {
    return "wallet";
  }
  if (/\b(?:compare|chart|metric|stat|vs|trend|benchmark)\b/.test(low)) {
    return "chart";
  }
  if (/\b(?:fast|instant|real-time|live|speed|auto|simd)\b/.test(low)) {
    return "bolt";
  }
  return "check";
}

/**
 * High-contrast polarity flip theme for accent/dark contrast beats inside bright videos.
 */
export function resolvePolarityTheme(
  theme: ResolvedStyleTheme,
  beat: Beat,
): ResolvedStyleTheme {
  if (beat.surface_mode !== "inverted" || !theme.isLightSurface) {
    return theme;
  }
  return {
    ...theme,
    surfacePolarity: "dark",
    backgroundHex: "#0B1220",
    surfaceCardHex: "#141E33",
    surfaceBorderHex: "#28395C",
    textPrimaryHex: "#F8FAFC",
    textMutedHex: "#CBD5E1",
    isLightSurface: false,
  };
}

export const DomainVectorGlyph: React.FC<{
  kind: GlyphKind;
  size?: number;
  color: string;
  strokeWidth?: number;
}> = ({ kind, size = 48, color, strokeWidth = 2.2 }) => {
  const common = {
    width: size,
    height: size,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: color,
    strokeWidth,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
  };
  switch (kind) {
    case "shield":
      return (
        <svg {...common}>
          <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
          <path d="m9 12 2 2 4-4" />
        </svg>
      );
    case "gauge":
      return (
        <svg {...common}>
          <path d="m12 14 4-4" />
          <path d="M3.34 19a10 10 0 1 1 17.32 0" />
        </svg>
      );
    case "calculator":
      return (
        <svg {...common}>
          <rect width="16" height="20" x="4" y="2" rx="2" />
          <line x1="8" x2="16" y1="6" y2="6" />
          <path d="M8 11h.01M12 11h.01M16 11h.01M8 15h.01M12 15h.01M16 15h.01M8 18h.01M12 18h.01" />
        </svg>
      );
    case "wallet":
      return (
        <svg {...common}>
          <path d="M19 7V4a1 1 0 0 0-1-1H5a2 2 0 0 0 0 4h15a1 1 0 0 1 1 1v4h-3a2 2 0 0 0 0 4h3a1 1 0 0 0 1-1v-2a1 1 0 0 0-1-1" />
          <path d="M3 5v14a2 2 0 0 0 2 2h15a1 1 0 0 0 1-1v-4" />
        </svg>
      );
    case "chart":
      return (
        <svg {...common}>
          <path d="M3 3v18h18" />
          <path d="M18 17V9M13 17V5M8 17v-3" />
        </svg>
      );
    case "bolt":
      return (
        <svg {...common}>
          <polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2" />
        </svg>
      );
    default:
      return (
        <svg {...common}>
          <circle cx="12" cy="12" r="9" />
          <path d="m9 12 2 2 4-4" />
        </svg>
      );
  }
};

/**
 * Tactile spring-driven toggle switch flipping OFF -> ON synced to cueMs (Part 3 real UI choreography).
 */
export const InteractiveToggleSwitch: React.FC<{
  cueMs: number;
  accentColor: string;
  mutedBg: string;
  label: string;
  textColor: string;
}> = ({ cueMs, accentColor, mutedBg, label, textColor }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const currentMs = (frame / fps) * 1000;
  const triggerFrame = Math.round((cueMs / 1000) * fps);
  const flipSpring = spring({
    frame: Math.max(0, frame - triggerFrame),
    fps,
    config: { damping: 14, stiffness: 220 },
  });
  const isOn = currentMs >= cueMs;
  const knobX = isOn ? interpolate(flipSpring, [0, 1], [2, 26]) : 2;

  return (
    <div className="flex items-center gap-3">
      <span className="font-mono text-[14px] font-bold tracking-wide" style={{ color: textColor }}>
        {label}
      </span>
      <div
        className="relative h-7 w-13 rounded-full"
        style={{
          backgroundColor: isOn ? accentColor : mutedBg,
          boxShadow: isOn ? `0 0 12px ${accentColor}66` : undefined,
        }}
      >
        <span
          className="absolute top-1 h-5 w-5 rounded-full bg-white shadow-sm"
          style={{ left: `${knobX}px` }}
        />
      </div>
    </div>
  );
};
