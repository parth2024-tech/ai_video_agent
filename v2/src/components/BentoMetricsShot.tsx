import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { Beat } from "../../schema/timeline";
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
 * VerticalBentoStage: Tall 2x3 / 1+2+1 vertical modular grid filling ~62% frame height.
 * Features continuous sparkline telemetry + word-synced tile spotlighting.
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
  const containerOpacity = isBeatOpening ? 1 : interpolate(enterSpring, [0, 1], [0.7, 1]);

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
      [Math.max(25, (beat.screen.progress_pct ?? 80) - 22), beat.screen.progress_pct ?? 84],
    ),
  );

  // Smooth sparkline dash reveal across beat duration
  const sparkLength = 420;
  const sparkOffset = interpolate(ambient.progress, [0, 1], [160, 0]);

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
        className="flex flex-[1.2] flex-col justify-between rounded-3xl p-7"
        style={cardChrome}
      >
        <div className="flex items-start justify-between gap-4">
          <div className="min-w-0 flex-1">
            <div
              className="font-mono text-[16px] font-bold tracking-widest uppercase"
              style={{ color: beat.accent_color }}
            >
              {beat.screen.metric_label ?? beat.eyebrow}
            </div>
            <div
              data-overflow-check="true"
              className="mt-2 py-1.5 text-[54px] leading-[1.24] font-black tracking-tight"
              style={{
                fontFamily: theme.headingFontFamily,
                color: theme.textPrimaryHex,
              }}
            >
              {beat.screen.metric_value ?? "Verified"}
            </div>
          </div>
          <span
            className="shrink-0 rounded-lg px-4 py-2 font-mono text-[18px] font-black"
            style={{ backgroundColor: beat.accent_color, color: badgeInk }}
          >
            {targetPct}%
          </span>
        </div>

        {/* Animated SVG Sparkline */}
        <div className="my-3 w-full">
          <svg viewBox="0 0 420 84" className="h-[88px] w-full overflow-visible">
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

        <div className="h-3.5 w-full overflow-hidden rounded-full bg-black/10">
          <div
            className="h-full rounded-full"
            style={{ width: `${targetPct}%`, backgroundColor: beat.accent_color }}
          />
        </div>
      </div>

      {/* Middle 2-Column Tall Bento Grid */}
      <div className="grid flex-[1.15] grid-cols-2 gap-5">
        {lines.slice(0, 2).map((line, idx) => {
          const itemSpring = getCueItemSpring(frame, fps, beat.start_ms, cues, idx, 0.25);
          const toneColor = toneColorForSurface(line.tone, theme.isLightSurface);
          const isSpotlight = activeIndex === idx;
          return (
            <div
              key={`${line.label}-${idx}`}
              className="flex flex-col justify-between rounded-3xl p-6"
              style={{
                ...resolveCardChrome(theme, toneColor),
                borderColor: isSpotlight ? toneColor : theme.surfaceBorderHex,
                borderWidth: `${isSpotlight ? Math.max(2, theme.cardBorderPx + 1) : theme.cardBorderPx}px`,
                opacity: interpolate(itemSpring, [0, 1], [0.4, isSpotlight ? 1 : 0.82]),
                transform: `scale(${isSpotlight ? 1.025 : 0.99}) translateY(${interpolate(itemSpring, [0, 1], [14, 0])}px)`,
              }}
            >
              <div className="flex items-center justify-between gap-2">
                <span
                  className="rounded-md px-3 py-1 font-mono text-[15px] font-black uppercase"
                  style={{
                    backgroundColor: `${toneColor}22`,
                    color: toneColor,
                  }}
                >
                  {line.label}
                </span>
                <svg
                  width="24"
                  height="24"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke={toneColor}
                  strokeWidth="2.4"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                >
                  {idx === 0 ? (
                    <path d="M12 20V10M18 20V4M6 20v-4" />
                  ) : (
                    <path d="M20 6L9 17l-5-5" />
                  )}
                </svg>
              </div>
              <div
                data-overflow-check="true"
                className="py-1 text-[26px] leading-[1.26] font-extrabold tracking-tight"
                style={{
                  fontFamily: theme.headingFontFamily,
                  color: theme.textPrimaryHex,
                }}
              >
                {line.detail}
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-black/10">
                <div
                  className="h-full rounded-full"
                  style={{
                    width: `${isSpotlight ? 92 : 68}%`,
                    backgroundColor: toneColor,
                  }}
                />
              </div>
            </div>
          );
        })}
      </div>

      {/* Bottom Full-Width Spotlight Bento Row */}
      {lines[2] && (() => {
        const line = lines[2];
        const toneColor = toneColorForSurface(line.tone, theme.isLightSurface);
        const isSpotlight = activeIndex === 2;
        const itemSpring = getCueItemSpring(frame, fps, beat.start_ms, cues, 2, 0.5);
        return (
          <div
            className="flex flex-[0.85] items-center justify-between gap-5 rounded-3xl p-6"
            style={{
              ...resolveCardChrome(theme, toneColor),
              borderColor: isSpotlight ? toneColor : theme.surfaceBorderHex,
              borderWidth: `${isSpotlight ? Math.max(2, theme.cardBorderPx + 1) : theme.cardBorderPx}px`,
              opacity: interpolate(itemSpring, [0, 1], [0.4, isSpotlight ? 1 : 0.86]),
              transform: `scale(${isSpotlight ? 1.02 : 1})`,
            }}
          >
            <div className="min-w-0 flex-1">
              <div
                className="font-mono text-[16px] font-black tracking-wider uppercase"
                style={{ color: toneColor }}
              >
                {line.label}
              </div>
              <div
                data-overflow-check="true"
                className="mt-1 py-0.5 text-[28px] leading-snug font-extrabold tracking-tight"
                style={{
                  fontFamily: theme.headingFontFamily,
                  color: theme.textPrimaryHex,
                }}
              >
                {line.detail}
              </div>
            </div>
            <div
              className="flex h-16 w-16 shrink-0 items-center justify-center rounded-2xl"
              style={{ backgroundColor: `${toneColor}22`, color: toneColor }}
            >
              <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
                <path d="M5 12h14M12 5l7 7-7 7" />
              </svg>
            </div>
          </div>
        );
      })()}
      </div>
    </div>
  );
};
