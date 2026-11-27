import React from "react";
import { interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import type { Beat } from "../../schema/timeline";
import {
  cleanBadgeLabel,
  cleanStageEyebrow,
  DomainVectorGlyph,
  pickDomainGlyphKind,
} from "./DomainVisuals";
import {
  computeAmbientMotion,
  getActiveCueTargetIndex,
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

type KineticStatementStageProps = {
  beat: Beat;
  beatElapsedSec: number;
  beatDurationSec?: number;
  theme?: ResolvedStyleTheme;
};

/**
 * KineticStatementStage: Full-bleed bold pattern-interrupt hook stage (~64% frame height).
 * Pairs oversized display type with an 88px background vector emblem, contrasting accent wash,
 * animated marker sweep, and sequential vector-badged proof pills (zero TRACK/BENEFIT/PROOF labels).
 */
export const KineticStatementStage: React.FC<KineticStatementStageProps> = ({
  beat,
  beatElapsedSec,
  beatDurationSec = 4.0,
  theme: propTheme,
}) => {
  const theme = propTheme ?? resolveStyleTheme(null);
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const currentMs = (frame / fps) * 1000;

  const ambient = computeAmbientMotion(beatElapsedSec, beatDurationSec);
  const cues = resolveBeatCues(beat);
  const pills = beat.screen.lines.slice(0, 3);
  const { activeIndex } = getActiveCueTargetIndex(
    cues,
    currentMs,
    Math.max(1, pills.length),
  );

  const statement = beat.screen.subtitle || beat.screen.metric_value || beat.screen.window_title;
  const markerSweepPct = interpolate(ambient.progress, [0, 0.45, 1], [38, 100, 100]);
  const badgeInk = contrastInkOn(beat.accent_color);
  const heroTag = cleanStageEyebrow(
    beat.screen.metric_label ?? beat.eyebrow,
    "Reality Check",
  );
  const mainGlyph = pickDomainGlyphKind(
    `${beat.display_text} ${statement} ${beat.eyebrow}`,
  );

  return (
    <div
      data-stage-roi="true"
      className="relative flex h-[1120px] w-full flex-col justify-between overflow-hidden rounded-3xl px-5 py-6"
      style={{
        background: theme.isLightSurface
          ? `linear-gradient(155deg, ${beat.accent_color}14 0%, ${theme.surfaceCardHex}EE 58%, ${beat.accent_color}0E 100%)`
          : `linear-gradient(155deg, ${beat.accent_color}22 0%, rgba(15, 23, 42, 0.92) 60%)`,
        border: `1px solid ${beat.accent_color}33`,
      }}
    >
      {/* Large 110px decorative vector backdrop anchor */}
      <div className="pointer-events-none absolute top-10 right-6 opacity-14">
        <DomainVectorGlyph
          kind={mainGlyph}
          size={120}
          color={beat.accent_color}
          strokeWidth={1.6}
        />
      </div>

      <div
        className="relative z-10 flex h-full w-full flex-col justify-between"
        style={{
          transform: `translate(${ambient.driftX}px, ${ambient.driftY}px) scale(${ambient.pushScale})`,
        }}
      >
        {/* Top Oversized Typographic Hook Assertion */}
        <div className="flex flex-col gap-5">
          <div className="flex items-center gap-3">
            <span
              className="flex items-center gap-2 rounded-lg px-4 py-2 font-mono text-[16px] font-black tracking-wider uppercase"
              style={{ backgroundColor: beat.accent_color, color: badgeInk }}
            >
              <DomainVectorGlyph kind={mainGlyph} size={18} color={badgeInk} strokeWidth={2.5} />
              <span>{heroTag}</span>
            </span>
            {beat.screen.metric_value && (
              <span
                className="font-mono text-[20px] font-bold"
                style={{ color: theme.textMutedHex }}
              >
                {beat.screen.metric_value}
              </span>
            )}
          </div>

          <div className="relative">
            <div
              data-overflow-check="true"
              className="py-1.5 text-[66px] leading-[1.12] font-black tracking-tight"
              style={{
                fontFamily: theme.headingFontFamily,
                color: theme.textPrimaryHex,
              }}
            >
              {statement}
            </div>
            <div className="mt-5 h-3 w-full overflow-hidden rounded-full bg-black/10">
              <div
                className="h-full rounded-full"
                style={{
                  width: `${markerSweepPct}%`,
                  backgroundColor: beat.accent_color,
                }}
              />
            </div>
          </div>
        </div>

        {/* Sequential Vector-Anchored Proof Pills */}
        <div className="flex flex-col gap-4">
          {pills.map((line, idx) => {
            const itemSpring = getCueItemSpring(frame, fps, beat.start_ms, cues, idx, 0.3);
            const toneColor = toneColorForSurface(line.tone, theme.isLightSurface);
            const isActive = idx === activeIndex;
            const xOffset = idx === 1 ? 8 : idx === 2 ? -6 : 0;
            const pillGlyph = pickDomainGlyphKind(`${line.label} ${line.detail}`);
            const pillTag = cleanBadgeLabel(line.label, ["Alert", "Pattern", "Payoff"][idx % 3]);

            return (
              <div
                key={`${line.label}-${idx}`}
                className="flex items-center justify-between gap-4 rounded-2xl px-6 py-5"
                style={{
                  ...resolveCardChrome(theme, toneColor),
                  borderColor: isActive ? toneColor : theme.surfaceBorderHex,
                  borderWidth: `${isActive ? Math.max(2, theme.cardBorderPx + 1) : theme.cardBorderPx}px`,
                  transform: `translateX(${xOffset}px) scale(${isActive ? 1.015 : 0.99})`,
                  opacity: idx === 0 ? 1 : interpolate(itemSpring, [0, 1], [0.3, isActive ? 1 : 0.88]),
                }}
              >
                <div className="flex min-w-0 flex-1 flex-col gap-1">
                  <span
                    className="font-mono text-[14px] font-black tracking-wider uppercase"
                    style={{ color: toneColor }}
                  >
                    {pillTag}
                  </span>
                  <div
                    data-overflow-check="true"
                    className="py-1 text-[26px] leading-snug font-extrabold"
                    style={{
                      fontFamily: theme.headingFontFamily,
                      color: theme.textPrimaryHex,
                    }}
                  >
                    {line.detail}
                  </div>
                </div>
                <span
                  className="flex h-14 w-14 shrink-0 items-center justify-center rounded-xl"
                  style={{
                    backgroundColor: isActive ? toneColor : `${toneColor}22`,
                  }}
                >
                  <DomainVectorGlyph
                    kind={pillGlyph}
                    size={28}
                    color={isActive ? contrastInkOn(toneColor) : toneColor}
                  />
                </span>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
};
