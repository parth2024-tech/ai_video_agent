import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { Beat } from "../../schema/timeline";
import { computeAmbientMotion } from "./microCuePhysics";
import {
  contrastInkOn,
  resolveCardChrome,
  resolveStyleTheme,
  toneColorForSurface,
  type ResolvedStyleTheme,
} from "./styleTheme";

type EditorialCardShotProps = {
  beat: Beat;
  beatElapsedSec: number;
  beatDurationSec?: number;
  theme?: ResolvedStyleTheme;
};

/**
 * Tall 9:16 Editorial / Documentary explainer card primitive (Vox / Johnny Harris paper aesthetic).
 */
export const EditorialCardShot: React.FC<EditorialCardShotProps> = ({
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

  const cardSpring = spring({
    frame: localFrame,
    fps,
    config: { damping: 20, stiffness: 165 },
  });
  const opacity = isBeatOpening ? 1 : interpolate(cardSpring, [0, 1], [0.75, 1]);
  const translateY = isBeatOpening ? 0 : interpolate(cardSpring, [0, 1], [14, 0]);
  const markerPct = interpolate(
    spring({
      frame: isBeatOpening ? 999 : Math.max(0, localFrame - Math.round(fps * 0.2)),
      fps,
      config: { damping: 22, stiffness: 140 },
    }),
    [0, 1],
    [32, 100],
  );

  const headline = beat.screen.subtitle || beat.screen.command;
  const badgeColor = beat.accent_color;
  const badgeText = contrastInkOn(badgeColor);
  const cardChrome = resolveCardChrome(theme, badgeColor);

  return (
    <div
      data-stage-roi="true"
      className="relative flex h-[1080px] w-full flex-col justify-between overflow-hidden rounded-3xl p-8"
      style={{
        ...cardChrome,
        opacity,
        transform: `translateY(${translateY}px)`,
      }}
    >
      <div
        className="flex h-full w-full flex-col justify-between gap-6"
        style={{
          transform: `translate(${ambient.driftX}px, ${ambient.driftY}px) scale(${ambient.pushScale})`,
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
      <div className="relative py-2">
        <div
          data-overflow-check="true"
          className="text-[42px] leading-[1.16] font-extrabold tracking-tight"
          style={{
            fontFamily: theme.headingFontFamily,
            color: theme.textPrimaryHex,
          }}
        >
          {headline}
        </div>
        <div
          className="mt-4 h-[6px] rounded-sm"
          style={{
            width: `${markerPct}%`,
            backgroundColor: badgeColor,
          }}
        />
      </div>

      {/* Staggered evidence rows */}
      <div className="flex flex-1 flex-col justify-between gap-4">
        {beat.screen.lines.slice(0, 3).map((line, idx) => {
          const delay = 0.2 + idx * 0.22;
          const reveal = Math.min(1, Math.max(0, (beatElapsedSec - delay) / 0.28));
          const railColor = toneColorForSurface(line.tone, theme.isLightSurface);
          return (
            <div
              key={`${line.label}-${idx}`}
              className="flex flex-1 items-center justify-between gap-4 rounded-2xl border px-6 py-5"
              style={{
                opacity: idx === 0 ? 1 : 0.3 + 0.7 * reveal,
                transform: `translateY(${(1 - reveal) * 10}px)`,
                borderColor: theme.surfaceBorderHex,
                borderLeftWidth: "6px",
                borderLeftColor: railColor,
                backgroundColor: theme.isLightSurface
                  ? "rgba(15, 23, 42, 0.03)"
                  : "rgba(255, 255, 255, 0.03)",
              }}
            >
              <div className="min-w-0 flex-1">
                <div
                  className="font-mono text-[16px] font-extrabold tracking-wider uppercase"
                  style={{ color: railColor }}
                >
                  {line.label}
                </div>
                <div
                  data-overflow-check="true"
                  className="mt-1 text-[28px] leading-snug font-bold"
                  style={{ color: theme.textPrimaryHex }}
                >
                  {line.detail}
                </div>
              </div>
              <span
                className="shrink-0 font-mono text-[18px] font-bold"
                style={{ color: theme.textMutedHex }}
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
