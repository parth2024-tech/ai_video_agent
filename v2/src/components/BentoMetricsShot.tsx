import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { Beat } from "../../schema/timeline";
import {
  resolveCardChrome,
  resolveStyleTheme,
  toneColorForSurface,
  type ResolvedStyleTheme,
} from "./styleTheme";

type BentoMetricsShotProps = {
  beat: Beat;
  beatElapsedSec: number;
  theme?: ResolvedStyleTheme;
};

/**
 * Clean modular Bento showcase primitive with animated bar telemetry & SVG sparkline.
 */
export const BentoMetricsShot: React.FC<BentoMetricsShotProps> = ({
  beat,
  beatElapsedSec,
  theme: propTheme,
}) => {
  const theme = propTheme ?? resolveStyleTheme(null);
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const beatStartFrame = Math.round((beat.start_ms / 1000) * fps);
  const localFrame = Math.max(0, frame - beatStartFrame);

  const heroSpring = spring({
    frame: localFrame,
    fps,
    config: { damping: 22, stiffness: 155 },
  });
  const scale = interpolate(heroSpring, [0, 1], [0.96, 1]);
  const opacity = interpolate(heroSpring, [0, 1], [0, 1]);

  const cardChrome = resolveCardChrome(theme, beat.accent_color);
  const chartProgress = Math.min(1, Math.max(0.15, beatElapsedSec / 1.2));
  const sparkPoints = "6,46 42,38 78,41 114,22 150,26 186,8";
  const barHeights = [36, 54, 48, 74, 92];

  return (
    <div
      data-stage-roi="true"
      className="flex w-full flex-col gap-4"
      style={{ opacity, transform: `scale(${scale})` }}
    >
      {/* Hero Top Bento Tile + Live Sparkline / Bar Chart */}
      <div
        className="flex items-center justify-between gap-5 rounded-xl p-6"
        style={cardChrome}
      >
        <div className="min-w-0 flex-1">
          <div
            className="font-mono text-[15px] font-bold tracking-wider uppercase"
            style={{ color: beat.accent_color }}
          >
            {beat.screen.metric_label ?? "CORE SIGNAL"}
          </div>
          <div
            className="mt-1 truncate text-[34px] font-extrabold tracking-tight"
            style={{
              fontFamily: theme.headingFontFamily,
              color: theme.textPrimaryHex,
            }}
          >
            {beat.screen.metric_value ?? beat.screen.window_title}
          </div>
          {beat.screen.subtitle && (
            <div
              className="mt-1 line-clamp-2 text-[19px] font-medium"
              style={{ color: theme.textMutedHex }}
            >
              {beat.screen.subtitle}
            </div>
          )}
        </div>

        {/* Animated Mini Bar + Sparkline Data Tile */}
        <div
          className="flex w-[200px] shrink-0 flex-col gap-2 rounded-lg p-3"
          style={{
            border: `1px solid ${theme.surfaceBorderHex}`,
            backgroundColor: theme.isLightSurface
              ? "rgba(15, 23, 42, 0.03)"
              : "rgba(255, 255, 255, 0.04)",
          }}
        >
          <svg width="100%" height="52" viewBox="0 0 192 52">
            {barHeights.map((pct, i) => {
              const h = (pct / 100) * 44 * chartProgress;
              return (
                <rect
                  key={i}
                  x={10 + i * 36}
                  y={48 - h}
                  width="22"
                  height={h}
                  rx="4"
                  fill={beat.accent_color}
                  opacity={0.22 + i * 0.14}
                />
              );
            })}
            <polyline
              fill="none"
              stroke={beat.accent_color}
              strokeWidth="3"
              strokeLinecap="round"
              strokeLinejoin="round"
              points={sparkPoints}
              strokeDasharray="240"
              strokeDashoffset={Math.round(240 * (1 - chartProgress))}
            />
          </svg>
        </div>
      </div>

      {/* Modular Bento Row */}
      <div className="grid grid-cols-3 gap-3.5">
        {beat.screen.lines.slice(0, 3).map((line, idx) => {
          const reveal = Math.min(1, Math.max(0, (beatElapsedSec - idx * 0.18) / 0.25));
          const toneHex = toneColorForSurface(line.tone, theme.isLightSurface);
          return (
            <div
              key={`${line.label}-${idx}`}
              className="flex flex-col justify-between rounded-xl p-4"
              style={{
                ...cardChrome,
                opacity: 0.15 + 0.85 * reveal,
                transform: `translateY(${(1 - reveal) * 12}px)`,
              }}
            >
              <div className="flex items-center justify-between gap-2">
                <span
                  className="truncate font-mono text-[14px] font-extrabold tracking-wider uppercase"
                  style={{ color: toneHex }}
                >
                  {line.label}
                </span>
                <span
                  className="h-2.5 w-2.5 shrink-0 rounded-sm"
                  style={{ backgroundColor: toneHex }}
                />
              </div>
              <div
                className="mt-3 line-clamp-3 text-[18px] leading-snug font-semibold"
                style={{ color: theme.textPrimaryHex }}
              >
                {line.detail}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
