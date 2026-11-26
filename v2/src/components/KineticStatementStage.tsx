import React from "react";
import { interpolate, useCurrentFrame, useVideoConfig } from "remotion";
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

type KineticStatementStageProps = {
  beat: Beat;
  beatElapsedSec: number;
  beatDurationSec?: number;
  theme?: ResolvedStyleTheme;
};

/**
 * KineticStatementStage: Frameless oversized kinetic typography (~64% frame height)
 * with animated SVG marker underline sweep + staggered floating key-point pills. Zero card walls.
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

  return (
    <div
      data-stage-roi="true"
      className="flex h-[1120px] w-full flex-col justify-between overflow-hidden px-4 py-6"
    >
      <div
        className="flex h-full w-full flex-col justify-between"
        style={{
          transform: `translate(${ambient.driftX}px, ${ambient.driftY}px) scale(${ambient.pushScale})`,
        }}
      >
      {/* Top Oversized Typographic Assertion */}
      <div className="flex flex-col gap-5">
        <div className="flex items-center gap-3">
          <span
            className="rounded-md px-3.5 py-1.5 font-mono text-[16px] font-black tracking-wider uppercase"
            style={{ backgroundColor: beat.accent_color, color: badgeInk }}
          >
            {beat.screen.metric_label ?? beat.eyebrow}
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
          {/* Sweeping Marker Underline Bar */}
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

      {/* Staggered Floating Proof Pills (No monolithic card wrapper) */}
      <div className="flex flex-col gap-5">
        {pills.map((line, idx) => {
          const itemSpring = getCueItemSpring(frame, fps, beat.start_ms, cues, idx, 0.3);
          const toneColor = toneColorForSurface(line.tone, theme.isLightSurface);
          const isActive = idx === activeIndex;
          const xOffset = idx === 1 ? 8 : idx === 2 ? -6 : 0;

          return (
            <div
              key={`${line.label}-${idx}`}
              className="flex items-center justify-between gap-4 rounded-2xl px-6 py-5"
              style={{
                ...resolveCardChrome(theme, toneColor),
                borderColor: isActive ? toneColor : theme.surfaceBorderHex,
                borderWidth: `${isActive ? Math.max(2, theme.cardBorderPx + 1) : theme.cardBorderPx}px`,
                transform: `translateX(${xOffset}px) scale(${isActive ? 1.025 : 0.99})`,
                opacity: idx === 0 ? 1 : interpolate(itemSpring, [0, 1], [0.28, isActive ? 1 : 0.85]),
              }}
            >
              <div className="flex min-w-0 flex-1 flex-col gap-1">
                <span
                  className="font-mono text-[15px] font-black tracking-wider uppercase"
                  style={{ color: toneColor }}
                >
                  {line.label}
                </span>
                <span
                  data-overflow-check="true"
                  className="truncate text-[28px] font-extrabold"
                  style={{
                    fontFamily: theme.headingFontFamily,
                    color: theme.textPrimaryHex,
                  }}
                >
                  {line.detail}
                </span>
              </div>
              <span
                className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl font-mono text-[18px] font-black"
                style={{
                  backgroundColor: isActive ? toneColor : `${toneColor}22`,
                  color: isActive ? contrastInkOn(toneColor) : toneColor,
                }}
              >
                0{idx + 1}
              </span>
            </div>
          );
        })}
      </div>
      </div>
    </div>
  );
};
