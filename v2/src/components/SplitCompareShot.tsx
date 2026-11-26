import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { Beat } from "../../schema/timeline";
import {
  resolveStyleTheme,
  toneColorForSurface,
  type ResolvedStyleTheme,
} from "./styleTheme";

type SplitCompareShotProps = {
  beat: Beat;
  beatElapsedSec: number;
  theme?: ResolvedStyleTheme;
};

/**
 * Side-by-side Split Comparison primitive (Problem vs Solution / Before vs After).
 */
export const SplitCompareShot: React.FC<SplitCompareShotProps> = ({
  beat,
  beatElapsedSec,
  theme: propTheme,
}) => {
  const theme = propTheme ?? resolveStyleTheme(null);
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const beatStartFrame = Math.round((beat.start_ms / 1000) * fps);
  const localFrame = Math.max(0, frame - beatStartFrame);

  const leftSpring = spring({
    frame: localFrame,
    fps,
    config: { damping: 20, stiffness: 170 },
  });
  const rightSpring = spring({
    frame: Math.max(0, localFrame - Math.round(fps * 0.25)),
    fps,
    config: { damping: 18, stiffness: 180 },
  });

  const leftLine = beat.screen.lines[0] ?? {
    label: "BEFORE",
    detail: "Manual boilerplate steps",
    tone: "rose",
  };
  const rightLine = beat.screen.lines[1] ?? {
    label: "AFTER",
    detail: beat.screen.subtitle ?? "Automated workflow",
    tone: "emerald",
  };
  const takeLine = beat.screen.lines[2] ?? {
    label: "RESULT",
    detail: beat.screen.metric_value ?? "Verified output",
    tone: "cyan",
  };

  const leftColor = toneColorForSurface(leftLine.tone, theme.isLightSurface);
  const rightColor = toneColorForSurface(rightLine.tone, theme.isLightSurface);

  return (
    <div
      data-stage-roi="true"
      className="flex w-full flex-col gap-4 rounded-xl border p-6"
      style={{
        backgroundColor: theme.surfaceCardHex,
        borderColor: theme.surfaceBorderHex,
      }}
    >
      <div className="flex items-center justify-between gap-4 border-b pb-3" style={{ borderColor: theme.surfaceBorderHex }}>
        <span
          className="truncate font-mono text-[17px] font-bold"
          style={{ color: theme.textMutedHex }}
        >
          {beat.screen.command}
        </span>
        {beat.screen.metric_value && (
          <span
            className="shrink-0 rounded-md px-3 py-1 font-mono text-[16px] font-bold"
            style={{
              color: beat.accent_color,
              backgroundColor: `${beat.accent_color}1A`,
              border: `1px solid ${beat.accent_color}44`,
            }}
          >
            {beat.screen.metric_value}
          </span>
        )}
      </div>

      <div className="grid grid-cols-2 gap-4">
        {/* Left Axis */}
        <div
          className="flex flex-col justify-between rounded-xl border p-5"
          style={{
            opacity: interpolate(leftSpring, [0, 1], [0, 1]),
            transform: `translateX(${interpolate(leftSpring, [0, 1], [-16, 0])}px)`,
            borderColor: `${leftColor}55`,
            backgroundColor: `${leftColor}12`,
          }}
        >
          <div className="flex items-center justify-between">
            <span
              className="font-mono text-[16px] font-extrabold uppercase"
              style={{ color: leftColor }}
            >
              {leftLine.label}
            </span>
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke={leftColor} strokeWidth="2.4">
              <circle cx="12" cy="12" r="9" />
              <line x1="9" y1="9" x2="15" y2="15" />
              <line x1="15" y1="9" x2="9" y2="15" />
            </svg>
          </div>
          <div
            className="mt-4 text-[22px] leading-snug font-bold"
            style={{
              fontFamily: theme.headingFontFamily,
              color: theme.textPrimaryHex,
            }}
          >
            {leftLine.detail}
          </div>
        </div>

        {/* Right Axis */}
        <div
          className="flex flex-col justify-between rounded-xl border p-5"
          style={{
            opacity: interpolate(rightSpring, [0, 1], [0.15, 1]),
            transform: `translateX(${interpolate(rightSpring, [0, 1], [16, 0])}px)`,
            borderColor: `${rightColor}55`,
            backgroundColor: `${rightColor}12`,
          }}
        >
          <div className="flex items-center justify-between">
            <span
              className="font-mono text-[16px] font-extrabold uppercase"
              style={{ color: rightColor }}
            >
              {rightLine.label}
            </span>
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke={rightColor} strokeWidth="2.4">
              <polyline points="20 6 9 17 4 12" />
            </svg>
          </div>
          <div
            className="mt-4 text-[22px] leading-snug font-bold"
            style={{
              fontFamily: theme.headingFontFamily,
              color: theme.textPrimaryHex,
            }}
          >
            {rightLine.detail}
          </div>
        </div>
      </div>

      {/* Bottom Takeaway Strip */}
      <div
        className="flex items-center justify-between gap-3 rounded-lg border px-4 py-3"
        style={{
          opacity: Math.min(1, Math.max(0.25, beatElapsedSec / 0.9)),
          borderColor: theme.surfaceBorderHex,
          backgroundColor: theme.isLightSurface
            ? "rgba(15, 23, 42, 0.04)"
            : "rgba(255, 255, 255, 0.04)",
        }}
      >
        <span
          className="font-mono text-[15px] font-bold uppercase"
          style={{ color: beat.accent_color }}
        >
          {takeLine.label}
        </span>
        <span
          className="min-w-0 flex-1 truncate text-right text-[18px] font-semibold"
          style={{ color: theme.textPrimaryHex }}
        >
          {takeLine.detail}
        </span>
      </div>
    </div>
  );
};
