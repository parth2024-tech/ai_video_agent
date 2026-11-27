import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { Beat } from "../../schema/timeline";
import {
  cleanBadgeLabel,
  cleanStageEyebrow,
  DomainVectorGlyph,
  pickDomainGlyphKind,
} from "./DomainVisuals";
import {
  computeAmbientMotion,
  getCueItemSpring,
  resolveBeatCues,
} from "./microCuePhysics";
import {
  contrastInkOn,
  resolveCardChrome,
  resolveStyleTheme,
  toneColorForSurface,
  type ResolvedStyleTheme,
} from "./styleTheme";

type HeroMetricStageProps = {
  beat: Beat;
  beatElapsedSec: number;
  beatDurationSec?: number;
  theme?: ResolvedStyleTheme;
};

/**
 * HeroMetricStage: Focal radial arc gauge + real comparison/counter + rising 3-column bar chart.
 * Supports inverted polarity (deep navy contrast beat) cleanly without generic bare nouns or crawlers.
 */
export const HeroMetricStage: React.FC<HeroMetricStageProps> = ({
  beat,
  beatElapsedSec,
  beatDurationSec = 4.0,
  theme: propTheme,
}) => {
  const theme = propTheme ?? resolveStyleTheme(null);
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const currentMs = (frame / fps) * 1000;
  const beatStartFrame = Math.round((beat.start_ms / 1000) * fps);
  const localFrame = Math.max(0, frame - beatStartFrame);
  const isBeatOpening = currentMs <= beat.start_ms + 80;

  const ambient = computeAmbientMotion(beatElapsedSec, beatDurationSec);
  const cues = resolveBeatCues(beat);
  const sweepSpring = spring({
    frame: localFrame,
    fps,
    config: { damping: 20, stiffness: 130 },
  });
  const sweepFrac = isBeatOpening
    ? 0.45
    : interpolate(sweepSpring, [0, 1], [0.25, 1]) * interpolate(ambient.progress, [0, 1], [0.8, 1.0]);

  const rawMetric = beat.screen.metric_value ?? "Old vs New";
  const numMatch = rawMetric.match(/^([^\d]*)(\d+(?:\.\d+)?)(.*)$/);
  const animatedMetricDisplay = numMatch
    ? `${numMatch[1]}${
        numMatch[2].includes(".")
          ? (parseFloat(numMatch[2]) * Math.min(1, sweepFrac)).toFixed(1)
          : Math.round(parseFloat(numMatch[2]) * Math.min(1, sweepFrac))
      }${numMatch[3]}`
    : rawMetric;

  const badgeInk = contrastInkOn(beat.accent_color);
  const cardChrome = resolveCardChrome(theme, beat.accent_color);
  const pct = (beat.screen.progress_pct ?? 84) / 100;
  const radius = 175;
  const semiCircumference = Math.PI * radius;
  const arcOffset = semiCircumference * (1 - pct * Math.min(1, sweepFrac));
  const lines = beat.screen.lines.slice(0, 3);

  const badgeCue = cues.find((c) => c.action === "badge_pop") ?? cues[cues.length - 1];
  const badgeFrame = badgeCue
    ? Math.max(0, frame - Math.round((badgeCue.cue_ms / 1000) * fps))
    : Math.max(0, localFrame - Math.round(fps * 0.7));
  const badgePop = spring({
    frame: isBeatOpening ? 999 : badgeFrame,
    fps,
    config: { damping: 13, stiffness: 220 },
  });

  const glyphKind = pickDomainGlyphKind(
    `${beat.display_text} ${beat.screen.metric_label ?? ""} ${rawMetric}`,
  );
  const sectionLabel = cleanBadgeLabel(beat.screen.metric_label ?? "", "Benchmark");
  const pillLabel = cleanStageEyebrow(beat.eyebrow, "Verified");
  const subLabel =
    theme.styleId === "dev_macbook_3d"
      ? beat.screen.command
      : cleanStageEyebrow(beat.screen.subtitle ?? "", "Regime Breakdown");

  return (
    <div
      data-stage-roi="true"
      className="flex h-[1120px] w-full flex-col justify-between overflow-hidden rounded-3xl px-2 py-1"
    >
      <div
        className="flex h-full w-full flex-col justify-between gap-5"
        style={{
          transform: `translate(${ambient.driftX}px, ${ambient.driftY}px) scale(${ambient.pushScale})`,
        }}
      >
        {/* Upper Focal Arc Gauge + Giant Counter / Comparison + 56px Glyph */}
        <div
          className="relative flex flex-[1.25] flex-col items-center justify-between overflow-hidden rounded-3xl p-7"
          style={cardChrome}
        >
          <div className="flex w-full items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <span
                className="flex h-12 w-12 items-center justify-center rounded-xl"
                style={{ backgroundColor: `${beat.accent_color}22` }}
              >
                <DomainVectorGlyph kind={glyphKind} size={28} color={beat.accent_color} />
              </span>
              <span
                className="font-mono text-[17px] font-extrabold tracking-widest uppercase"
                style={{ color: beat.accent_color }}
              >
                {sectionLabel}
              </span>
            </div>
            <span
              className="rounded-lg px-3.5 py-1.5 font-mono text-[15px] font-black uppercase"
              style={{
                backgroundColor: beat.accent_color,
                color: badgeInk,
                transform: `scale(${interpolate(badgePop, [0, 1], [0.85, 1])})`,
              }}
            >
              {pillLabel}
            </span>
          </div>

          <div className="relative my-auto flex w-full flex-col items-center justify-center py-4">
            <svg viewBox="0 0 420 225" className="h-[265px] w-[500px] overflow-visible">
              <path
                d="M 35 200 A 175 175 0 0 1 385 200"
                fill="none"
                stroke={theme.surfaceBorderHex}
                strokeWidth="26"
                strokeLinecap="round"
              />
              <path
                d="M 35 200 A 175 175 0 0 1 385 200"
                fill="none"
                stroke={beat.accent_color}
                strokeWidth="26"
                strokeLinecap="round"
                strokeDasharray={semiCircumference}
                strokeDashoffset={arcOffset}
              />
            </svg>
            <div className="-mt-32 text-center">
              <div
                data-overflow-check="true"
                className="py-2 text-[68px] leading-[1.16] font-black tracking-tight"
                style={{
                  fontFamily: theme.headingFontFamily,
                  color: theme.textPrimaryHex,
                }}
              >
                {animatedMetricDisplay}
              </div>
              {beat.screen.subtitle && (
                <div
                  className="mt-1 font-mono text-[19px] font-semibold"
                  style={{ color: theme.textMutedHex }}
                >
                  {beat.screen.subtitle}
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Lower Rising 3-Column Visual Comparison Chart + Pop Cards */}
        <div
          className="flex flex-[1.05] flex-col justify-between rounded-3xl p-6"
          style={cardChrome}
        >
          <div
            className="mb-3 flex items-center justify-between font-mono text-[15px] font-extrabold tracking-widest uppercase"
            style={{ color: theme.textMutedHex }}
          >
            <span>{cleanBadgeLabel(lines[0]?.label ?? "", subLabel)}</span>
            <span style={{ color: beat.accent_color }}>Comparison</span>
          </div>

          <div className="grid flex-1 grid-cols-3 items-end gap-4">
            {lines.map((line, idx) => {
              const itemSpring = getCueItemSpring(frame, fps, beat.start_ms, cues, idx, 0.28);
              const toneColor = toneColorForSurface(line.tone, theme.isLightSurface);
              const targetH = [88, 66, 94][idx % 3];
              const barHeightPct = interpolate(
                itemSpring,
                [0, 1],
                [24, targetH],
              );
              const colLabel = cleanBadgeLabel(line.label, ["Tier A", "Tier B", "Net"][idx % 3]);
              const colGlyph = pickDomainGlyphKind(`${line.label} ${line.detail}`);

              return (
                <div
                  key={`${line.label}-${idx}`}
                  className="flex h-full flex-col justify-end gap-2.5 rounded-2xl border p-3.5"
                  style={{
                    borderColor: theme.surfaceBorderHex,
                    backgroundColor: theme.isLightSurface
                      ? "rgba(15, 23, 42, 0.03)"
                      : "rgba(255, 255, 255, 0.04)",
                  }}
                >
                  <div className="flex flex-1 items-end justify-center pt-2">
                    <div
                      className="flex w-full items-start justify-center rounded-t-xl pt-3"
                      style={{
                        height: `${barHeightPct}%`,
                        backgroundColor: toneColor,
                      }}
                    >
                      <DomainVectorGlyph
                        kind={colGlyph}
                        size={28}
                        color={contrastInkOn(toneColor)}
                      />
                    </div>
                  </div>
                  <div className="pt-1">
                    <div
                      className="truncate font-mono text-[13px] font-black uppercase"
                      style={{ color: toneColor }}
                    >
                      {colLabel}
                    </div>
                    <div
                      data-overflow-check="true"
                      className="mt-0.5 py-0.5 text-[18px] leading-snug font-bold"
                      style={{ color: theme.textPrimaryHex }}
                    >
                      {line.detail}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
};
