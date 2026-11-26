import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { Beat } from "../../schema/timeline";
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
 * HeroMetricStage: Giant focal counter + sweeping SVG radial arc gauge + tall comparative bars (~62% frame height).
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
    config: { damping: 24, stiffness: 120 },
  });
  const sweepFrac = isBeatOpening
    ? 0.45
    : interpolate(sweepSpring, [0, 1], [0.25, 1]) * interpolate(ambient.progress, [0, 1], [0.78, 1.0]);

  const rawMetric = beat.screen.metric_value ?? beat.screen.subtitle ?? "Verified";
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
  const pct = (beat.screen.progress_pct ?? 86) / 100;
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
    config: { damping: 14, stiffness: 210 },
  });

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
      {/* Upper Focal Arc Gauge + Giant Metric */}
      <div
        className="relative flex flex-[1.35] flex-col items-center justify-between rounded-3xl p-8"
        style={cardChrome}
      >
        <div className="flex w-full items-center justify-between">
          <span
            className="font-mono text-[17px] font-extrabold tracking-widest uppercase"
            style={{ color: beat.accent_color }}
          >
            {beat.screen.metric_label ?? beat.screen.window_title}
          </span>
          <span
            className="rounded-lg px-3.5 py-1.5 font-mono text-[15px] font-black uppercase"
            style={{
              backgroundColor: beat.accent_color,
              color: badgeInk,
              transform: `scale(${interpolate(badgePop, [0, 1], [0.85, 1])})`,
            }}
          >
            {beat.eyebrow}
          </span>
        </div>

        {/* Semicircular Arc Gauge */}
        <div className="relative flex w-full flex-col items-center justify-center py-2">
          <svg viewBox="0 0 420 230" className="h-[260px] w-[480px] overflow-visible">
            <path
              d="M 35 205 A 175 175 0 0 1 385 205"
              fill="none"
              stroke={theme.surfaceBorderHex}
              strokeWidth="26"
              strokeLinecap="round"
            />
            <path
              d="M 35 205 A 175 175 0 0 1 385 205"
              fill="none"
              stroke={beat.accent_color}
              strokeWidth="26"
              strokeLinecap="round"
              strokeDasharray={semiCircumference}
              strokeDashoffset={arcOffset}
            />
          </svg>
          <div className="-mt-28 text-center">
            <div
              data-overflow-check="true"
              className="py-2 text-[74px] leading-[1.18] font-black tracking-tight"
              style={{
                fontFamily: theme.headingFontFamily,
                color: theme.textPrimaryHex,
              }}
            >
              {animatedMetricDisplay}
            </div>
            {beat.screen.subtitle && (
              <div
                className="mt-2 font-mono text-[20px] font-semibold"
                style={{ color: theme.textMutedHex }}
              >
                {beat.screen.subtitle}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Lower Comparative Vertical Bars */}
      <div
        className="flex flex-[1] flex-col justify-between rounded-3xl p-7"
        style={cardChrome}
      >
        <div
          className="mb-3 font-mono text-[15px] font-bold tracking-widest uppercase"
          style={{ color: theme.textMutedHex }}
        >
          {theme.styleId === "dev_macbook_3d"
            ? beat.screen.command
            : (beat.screen.subtitle ?? beat.eyebrow)}
        </div>
        <div className="flex flex-1 flex-col justify-between gap-4">
          {lines.map((line, idx) => {
            const itemSpring = getCueItemSpring(frame, fps, beat.start_ms, cues, idx, 0.25);
            const toneColor = toneColorForSurface(line.tone, theme.isLightSurface);
            const barWidth = interpolate(
              itemSpring,
              [0, 1],
              [28, Math.max(48, 95 - idx * 14)],
            );
            return (
              <div key={`${line.label}-${idx}`} className="flex flex-col gap-1.5">
                <div className="flex items-center justify-between gap-4">
                  <span
                    className="font-mono text-[16px] font-black uppercase"
                    style={{ color: toneColor }}
                  >
                    {line.label}
                  </span>
                  <div
                    data-overflow-check="true"
                    className="py-1 text-[21px] leading-[1.32] font-bold"
                    style={{ color: theme.textPrimaryHex }}
                  >
                    {line.detail}
                  </div>
                </div>
                <div className="h-5 w-full overflow-hidden rounded-full bg-black/10">
                  <div
                    className="h-full rounded-full"
                    style={{ width: `${barWidth}%`, backgroundColor: toneColor }}
                  />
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
