import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { Beat } from "../../schema/timeline";
import {
  cleanBadgeLabel,
  cleanStageEyebrow,
  DomainVectorGlyph,
  InteractiveToggleSwitch,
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

type BentoMetricsShotProps = {
  beat: Beat;
  beatElapsedSec: number;
  beatDurationSec?: number;
  theme?: ResolvedStyleTheme;
};

/**
 * VerticalBentoStage: High-density 1+2+1 vertical modular grid (~62% frame height).
 * Replaces template TRACK/BENEFIT/PROOF tags and plain crawling bars with vector anchors,
 * animated sparklines, inverted active spotlight card contrast, and a spring toggle switch.
 */
export const BentoMetricsShot: React.FC<BentoMetricsShotProps> = ({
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

  const enterSpring = spring({
    frame: localFrame,
    fps,
    config: { damping: 20, stiffness: 185 },
  });
  const containerOpacity = isBeatOpening ? 1 : interpolate(enterSpring, [0, 1], [0.75, 1]);

  const ambient = computeAmbientMotion(beatElapsedSec, beatDurationSec);
  const cues = resolveBeatCues(beat);
  const lines = beat.screen.lines.slice(0, 3);
  const { activeIndex } = getActiveCueTargetIndex(
    cues,
    currentMs,
    Math.max(1, lines.length),
  );

  const badgeInk = contrastInkOn(beat.accent_color);
  const cardChrome = resolveCardChrome(theme, beat.accent_color);
  const targetPct = Math.round(
    interpolate(
      ambient.progress,
      [0, 1],
      [Math.max(28, (beat.screen.progress_pct ?? 80) - 24), beat.screen.progress_pct ?? 88],
    ),
  );

  const sparkLength = 420;
  const sparkOffset = interpolate(ambient.progress, [0, 1], [160, 0]);
  const topLabel = cleanBadgeLabel(
    beat.screen.metric_label ?? "",
    cleanStageEyebrow(beat.eyebrow, "Overview"),
  );
  const heroGlyph = pickDomainGlyphKind(
    `${beat.display_text} ${beat.screen.metric_value ?? ""} ${topLabel}`,
  );
  const toggleCueMs =
    cues[2]?.cue_ms ?? beat.start_ms + Math.round((beat.end_ms - beat.start_ms) * 0.7);

  return (
    <div
      data-stage-roi="true"
      className="flex h-[1120px] w-full flex-col justify-between overflow-hidden rounded-3xl px-2 py-1"
      style={{ opacity: containerOpacity }}
    >
      <div
        className="flex h-full w-full flex-col justify-between gap-5"
        style={{
          transform: `translate(${ambient.driftX}px, ${ambient.driftY}px) scale(${ambient.pushScale})`,
        }}
      >
        {/* Top Tall Hero Telemetry Tile */}
        <div
          className="flex flex-[1.15] flex-col justify-between rounded-3xl p-7"
          style={cardChrome}
        >
          <div className="flex items-start justify-between gap-4">
            <div className="flex min-w-0 flex-1 items-center gap-4">
              <div
                className="flex h-16 w-16 shrink-0 items-center justify-center rounded-2xl"
                style={{ backgroundColor: `${beat.accent_color}1F` }}
              >
                <DomainVectorGlyph kind={heroGlyph} size={36} color={beat.accent_color} />
              </div>
              <div className="min-w-0 flex-1">
                <div
                  className="font-mono text-[15px] font-bold tracking-widest uppercase"
                  style={{ color: beat.accent_color }}
                >
                  {topLabel}
                </div>
                <div
                  data-overflow-check="true"
                  className="mt-1 py-1.5 text-[48px] leading-[1.2] font-black tracking-tight"
                  style={{
                    fontFamily: theme.headingFontFamily,
                    color: theme.textPrimaryHex,
                  }}
                >
                  {beat.screen.metric_value ?? "Verified"}
                </div>
              </div>
            </div>
            <span
              className="shrink-0 rounded-lg px-4 py-2 font-mono text-[18px] font-black"
              style={{ backgroundColor: beat.accent_color, color: badgeInk }}
            >
              {targetPct}%
            </span>
          </div>

          <div className="my-2 w-full">
            <svg viewBox="0 0 420 84" className="h-[92px] w-full overflow-visible">
              <defs>
                <linearGradient id={`bentoGrad-${beat.id}`} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={beat.accent_color} stopOpacity="0.28" />
                  <stop offset="100%" stopColor={beat.accent_color} stopOpacity="0.0" />
                </linearGradient>
              </defs>
              <path
                d="M0 72 C55 64, 95 40, 145 48 C195 56, 235 20, 290 26 C340 32, 375 10, 420 6 L420 84 L0 84 Z"
                fill={`url(#bentoGrad-${beat.id})`}
              />
              <path
                d="M0 72 C55 64, 95 40, 145 48 C195 56, 235 20, 290 26 C340 32, 375 10, 420 6"
                fill="none"
                stroke={beat.accent_color}
                strokeWidth="5"
                strokeLinecap="round"
                strokeDasharray={sparkLength}
                strokeDashoffset={sparkOffset}
              />
            </svg>
          </div>
        </div>

        {/* Middle 2-Column Tall Bento Grid (with crisp 52px vector icons & contrast spotlight flip) */}
        <div className="grid flex-[1.2] grid-cols-2 gap-5">
          {lines.slice(0, 2).map((line, idx) => {
            const itemSpring = getCueItemSpring(frame, fps, beat.start_ms, cues, idx, 0.26);
            const toneColor = toneColorForSurface(line.tone, theme.isLightSurface);
            const isSpotlight = activeIndex === idx;
            const tileGlyph = pickDomainGlyphKind(`${line.label} ${line.detail}`);
            const tileTag = cleanBadgeLabel(line.label, ["Core Check", "Shield"][idx % 2]);
            const invertedTileBg = isSpotlight && theme.isLightSurface ? "#0F172A" : undefined;
            const tileTextColor = invertedTileBg ? "#F8FAFC" : theme.textPrimaryHex;

            return (
              <div
                key={`${line.label}-${idx}`}
                className="flex flex-col justify-between rounded-3xl p-6"
                style={{
                  ...resolveCardChrome(theme, toneColor),
                  backgroundColor: invertedTileBg ?? resolveCardChrome(theme, toneColor).backgroundColor,
                  borderColor: isSpotlight ? toneColor : theme.surfaceBorderHex,
                  borderWidth: `${isSpotlight ? Math.max(2, theme.cardBorderPx + 1) : theme.cardBorderPx}px`,
                  opacity: idx === 0 ? 1 : interpolate(itemSpring, [0, 1], [0.45, 1]),
                  transform: `scale(${isSpotlight ? 1.02 : 0.99}) translateY(${idx === 0 ? 0 : interpolate(itemSpring, [0, 1], [14, 0])}px)`,
                }}
              >
                <div className="flex items-center justify-between gap-2">
                  <span
                    className="rounded-md px-3 py-1 font-mono text-[14px] font-black uppercase"
                    style={{
                      backgroundColor: `${toneColor}24`,
                      color: toneColor,
                    }}
                  >
                    {tileTag}
                  </span>
                  <div
                    className="flex h-12 w-12 items-center justify-center rounded-xl"
                    style={{ backgroundColor: `${toneColor}20` }}
                  >
                    <DomainVectorGlyph kind={tileGlyph} size={28} color={toneColor} />
                  </div>
                </div>

                <div
                  data-overflow-check="true"
                  className="py-1 text-[26px] leading-[1.26] font-extrabold tracking-tight"
                  style={{
                    fontFamily: theme.headingFontFamily,
                    color: tileTextColor,
                  }}
                >
                  {line.detail}
                </div>

                {/* Animated 3-column mini signal equalizer (replaces static loading bar) */}
                <div className="flex h-8 items-end gap-2 pt-1">
                  {[0.55, 0.95, 0.72].map((frac, bIdx) => {
                    const barH = Math.round(
                      (isSpotlight ? 100 : 65) * frac * (0.85 + 0.15 * Math.sin((ambient.progress * Math.PI * 2) + bIdx)),
                    );
                    return (
                      <div
                        key={bIdx}
                        className="w-3.5 rounded-t-sm"
                        style={{ height: `${barH}%`, backgroundColor: toneColor }}
                      />
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>

        {/* Bottom Spotlight Row with Spring Toggle */}
        {lines[2] && (() => {
          const line = lines[2];
          const toneColor = toneColorForSurface(line.tone, theme.isLightSurface);
          const isSpotlight = activeIndex === 2;
          const itemSpring = getCueItemSpring(frame, fps, beat.start_ms, cues, 2, 0.5);
          const bottomTag = cleanBadgeLabel(line.label, "Verified Rule");

          return (
            <div
              className="flex flex-[0.82] items-center justify-between gap-5 rounded-3xl p-6"
              style={{
                ...resolveCardChrome(theme, toneColor),
                borderColor: isSpotlight ? toneColor : theme.surfaceBorderHex,
                borderWidth: `${isSpotlight ? Math.max(2, theme.cardBorderPx + 1) : theme.cardBorderPx}px`,
                opacity: interpolate(itemSpring, [0, 1], [0.42, 1]),
              }}
            >
              <div className="min-w-0 flex-1">
                <div
                  className="font-mono text-[15px] font-black tracking-wider uppercase"
                  style={{ color: toneColor }}
                >
                  {bottomTag}
                </div>
                <div
                  data-overflow-check="true"
                  className="mt-1 py-0.5 text-[27px] leading-snug font-extrabold tracking-tight"
                  style={{
                    fontFamily: theme.headingFontFamily,
                    color: theme.textPrimaryHex,
                  }}
                >
                  {line.detail}
                </div>
              </div>
              <InteractiveToggleSwitch
                cueMs={toggleCueMs}
                accentColor={toneColor}
                mutedBg={theme.surfaceBorderHex}
                label={currentMs >= toggleCueMs ? "Enabled" : "Ready"}
                textColor={isSpotlight ? toneColor : theme.textMutedHex}
              />
            </div>
          );
        })()}
      </div>
    </div>
  );
};
