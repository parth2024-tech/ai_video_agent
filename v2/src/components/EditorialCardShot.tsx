import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { Beat } from "../../schema/timeline";
import {
  contrastInkOn,
  resolveStyleTheme,
  toneColorForSurface,
  type ResolvedStyleTheme,
} from "./styleTheme";

type EditorialCardShotProps = {
  beat: Beat;
  beatElapsedSec: number;
  theme?: ResolvedStyleTheme;
};

/**
 * Editorial / Documentary explainer card primitive (Vox / Johnny Harris paper aesthetic).
 * Displays a crisp narrative headline card with animated marker swipe and staggered evidence rails.
 */
export const EditorialCardShot: React.FC<EditorialCardShotProps> = ({
  beat,
  beatElapsedSec,
  theme: propTheme,
}) => {
  const theme = propTheme ?? resolveStyleTheme(null);
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const beatStartFrame = Math.round((beat.start_ms / 1000) * fps);
  const localFrame = Math.max(0, frame - beatStartFrame);

  const cardSpring = spring({
    frame: localFrame,
    fps,
    config: { damping: 20, stiffness: 165 },
  });
  const opacity = interpolate(cardSpring, [0, 1], [0, 1]);
  const translateY = interpolate(cardSpring, [0, 1], [18, 0]);
  const markerPct = interpolate(
    spring({
      frame: Math.max(0, localFrame - Math.round(fps * 0.25)),
      fps,
      config: { damping: 22, stiffness: 140 },
    }),
    [0, 1],
    [0, 100],
  );

  const headline = beat.screen.subtitle || beat.screen.command;
  const badgeColor = beat.accent_color;
  const badgeText = contrastInkOn(badgeColor);

  return (
    <div
      data-stage-roi="true"
      className="relative flex w-full flex-col gap-5 overflow-hidden rounded-xl border p-7"
      style={{
        opacity,
        transform: `translateY(${translateY}px)`,
        backgroundColor: theme.surfaceCardHex,
        borderColor: theme.surfaceBorderHex,
        boxShadow: theme.isLightSurface
          ? "0 18px 48px -18px rgba(15, 23, 42, 0.16)"
          : `0 24px 64px -20px ${badgeColor}28`,
      }}
    >
      {/* Issue / chapter bar */}
      <div
        className="flex items-center justify-between gap-4 border-b pb-4"
        style={{ borderColor: theme.surfaceBorderHex }}
      >
        <div className="flex min-w-0 items-center gap-3">
          <svg
            width="20"
            height="20"
            viewBox="0 0 24 24"
            fill="none"
            stroke={badgeColor}
            strokeWidth="2.4"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" />
            <path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" />
          </svg>
          <span
            className="truncate text-[18px] font-bold tracking-wide uppercase"
            style={{
              fontFamily: theme.headingFontFamily,
              color: theme.textMutedHex,
            }}
          >
            {beat.screen.window_title}
          </span>
        </div>

        {beat.screen.metric_value && (
          <div
            className="shrink-0 rounded-md px-3.5 py-1 text-[17px] font-extrabold tracking-tight"
            style={{
              backgroundColor: badgeColor,
              color: badgeText,
            }}
          >
            {beat.screen.metric_value}
          </div>
        )}
      </div>

      {/* Main editorial thesis callout with animated highlighter swipe */}
      <div className="relative py-1">
        <div
          className="text-[28px] leading-[1.22] font-bold tracking-tight"
          style={{
            fontFamily: theme.headingFontFamily,
            color: theme.textPrimaryHex,
          }}
        >
          {headline}
        </div>
        <div
          className="mt-3 h-[5px] rounded-sm"
          style={{
            width: `${markerPct}%`,
            backgroundColor: badgeColor,
          }}
        />
      </div>

      {/* Staggered evidence rows */}
      <div className="flex flex-col gap-3">
        {beat.screen.lines.slice(0, 3).map((line, idx) => {
          const delay = 0.25 + idx * 0.22;
          const reveal = Math.min(1, Math.max(0, (beatElapsedSec - delay) / 0.28));
          const railColor = toneColorForSurface(line.tone, theme.isLightSurface);
          return (
            <div
              key={`${line.label}-${idx}`}
              className="flex items-start justify-between gap-4 rounded-lg border px-4 py-3.5"
              style={{
                opacity: 0.2 + 0.8 * reveal,
                transform: `translateX(${(1 - reveal) * 14}px)`,
                borderColor: theme.surfaceBorderHex,
                borderLeftWidth: "5px",
                borderLeftColor: railColor,
                backgroundColor: theme.isLightSurface
                  ? "rgba(15, 23, 42, 0.03)"
                  : "rgba(255, 255, 255, 0.03)",
              }}
            >
              <div className="min-w-0 flex-1">
                <div
                  className="font-mono text-[15px] font-extrabold tracking-wider uppercase"
                  style={{ color: railColor }}
                >
                  {line.label}
                </div>
                <div
                  className="mt-0.5 text-[20px] leading-snug font-semibold"
                  style={{ color: theme.textPrimaryHex }}
                >
                  {line.detail}
                </div>
              </div>
              <span
                className="mt-1 shrink-0 font-mono text-[14px] font-bold"
                style={{ color: theme.textMutedHex }}
              >
                0{idx + 1}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
};
