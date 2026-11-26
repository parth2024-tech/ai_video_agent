import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { Beat } from "../../schema/timeline";
import {
  contrastInkOn,
  resolveCardChrome,
  resolveStyleTheme,
  toneColorForSurface,
  type ResolvedStyleTheme,
} from "./styleTheme";

type MobileDeviceStageProps = {
  beat: Beat;
  beatElapsedSec: number;
  theme?: ResolvedStyleTheme;
};

/**
 * Floating 9:19.5 Smartphone Bezel + Glass Feature Callouts + Animated Touch Ripple.
 * Keeps consumer web apps, fintech PWAs, and mobile guides native to mobile geometry.
 */
export const MobileDeviceStage: React.FC<MobileDeviceStageProps> = ({
  beat,
  beatElapsedSec,
  theme: propTheme,
}) => {
  const theme = propTheme ?? resolveStyleTheme(null);
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const beatStartFrame = Math.round((beat.start_ms / 1000) * fps);
  const localFrame = Math.max(0, frame - beatStartFrame);

  const phoneSpring = spring({
    frame: localFrame,
    fps,
    config: { damping: 18, stiffness: 155 },
  });
  const phoneY = interpolate(phoneSpring, [0, 1], [24, 0]);
  const phoneScale = interpolate(phoneSpring, [0, 1], [0.95, 1]);

  // Animated touch ripple occurring ~0.75s into beat
  const tapProgress = Math.min(1, Math.max(0, (beatElapsedSec - 0.55) / 0.9));
  const rippleRadius = interpolate(tapProgress, [0, 1], [8, 44]);
  const rippleOpacity = interpolate(tapProgress, [0, 0.25, 1], [0, 0.85, 0]);

  const cardChrome = resolveCardChrome(theme, beat.accent_color);
  const badgeInk = contrastInkOn(beat.accent_color);
  const lines = beat.screen.lines.slice(0, 3);
  const progressPct = Math.round(
    beat.screen.progress_pct ?? Math.min(100, 35 + beatElapsedSec * 24),
  );

  return (
    <div
      data-stage-roi="true"
      className="flex w-full items-center justify-between gap-5"
    >
      {/* Left Floating 9:19.5 Smartphone Bezel */}
      <div
        className="relative flex h-[590px] w-[310px] shrink-0 flex-col overflow-hidden rounded-[38px] p-3.5"
        style={{
          transform: `translateY(${phoneY}px) scale(${phoneScale})`,
          backgroundColor: "#06080F",
          border: `3px solid ${beat.accent_color}55`,
          boxShadow: `0 28px 70px -18px rgba(0, 0, 0, 0.65), 0 0 40px -12px ${beat.accent_color}33`,
        }}
      >
        {/* Dynamic Island Notch + Status Bar */}
        <div className="mb-3 flex items-center justify-between px-2 pt-1 font-mono text-[12px] font-semibold text-slate-400">
          <span>9:41</span>
          <span className="h-4 w-20 rounded-full bg-slate-900 ring-1 ring-slate-800" />
          <span style={{ color: beat.accent_color }}>5G</span>
        </div>

        {/* Mobile App Header Card */}
        <div
          className="mb-3 rounded-2xl border p-3.5"
          style={{
            borderColor: `${beat.accent_color}44`,
            background: `linear-gradient(135deg, ${beat.accent_color}22 0%, rgba(15, 23, 42, 0.88) 100%)`,
          }}
        >
          <div className="font-mono text-[12px] font-bold tracking-wider text-slate-300 uppercase">
            {beat.screen.metric_label ?? "APP LIVE"}
          </div>
          <div className="mt-1 truncate text-[22px] font-extrabold text-white">
            {beat.screen.metric_value ?? beat.screen.window_title}
          </div>
          <div className="mt-2 h-2 w-full overflow-hidden rounded-md bg-slate-900/80">
            <div
              className="h-full rounded-md"
              style={{ width: `${progressPct}%`, backgroundColor: beat.accent_color }}
            />
          </div>
        </div>

        {/* Interactive Feature Cards Inside Phone */}
        <div className="flex flex-1 flex-col gap-2.5 overflow-hidden">
          {lines.map((line, idx) => {
            const delay = 0.15 + idx * 0.18;
            const reveal = Math.min(1, Math.max(0, (beatElapsedSec - delay) / 0.25));
            const color = toneColorForSurface(line.tone, false);
            return (
              <div
                key={`${line.label}-${idx}`}
                className="relative rounded-xl border px-3.5 py-3"
                style={{
                  opacity: 0.2 + 0.8 * reveal,
                  transform: `translateY(${(1 - reveal) * 10}px)`,
                  borderColor: idx === 1 ? `${beat.accent_color}88` : "rgba(148,163,184,0.18)",
                  backgroundColor: "rgba(15, 23, 42, 0.84)",
                }}
              >
                <div className="font-mono text-[12px] font-extrabold uppercase" style={{ color }}>
                  {line.label}
                </div>
                <div className="mt-0.5 line-clamp-2 text-[15px] leading-snug font-medium text-slate-100">
                  {line.detail}
                </div>
              </div>
            );
          })}
        </div>

        {/* Animated Touch Ripple Overlay on Active Middle Card */}
        {rippleOpacity > 0.02 && (
          <div
            className="pointer-events-none absolute top-[54%] left-[52%] -translate-x-1/2 -translate-y-1/2 rounded-full border-2"
            style={{
              width: `${rippleRadius * 2}px`,
              height: `${rippleRadius * 2}px`,
              opacity: rippleOpacity,
              borderColor: beat.accent_color,
              backgroundColor: `${beat.accent_color}22`,
            }}
          />
        )}

        {/* Home Gesture Indicator */}
        <div className="mt-2 flex justify-center pb-1">
          <div className="h-1.5 w-24 rounded-full bg-slate-600/70" />
        </div>
      </div>

      {/* Right Glassmorphic Feature Stack (Balances 9:16 Safe Zone Width) */}
      <div className="flex min-w-0 flex-1 flex-col gap-4">
        <div className="rounded-xl p-5" style={cardChrome}>
          <div className="flex items-center justify-between gap-3">
            <span
              className="truncate font-mono text-[14px] font-bold tracking-wider uppercase"
              style={{ color: beat.accent_color }}
            >
              {beat.screen.window_title}
            </span>
            {beat.screen.metric_value && (
              <span
                className="shrink-0 rounded-md px-3 py-1 font-mono text-[14px] font-extrabold"
                style={{ backgroundColor: beat.accent_color, color: badgeInk }}
              >
                {beat.screen.metric_value}
              </span>
            )}
          </div>
          <div
            className="mt-2 text-[22px] leading-snug font-bold"
            style={{
              fontFamily: theme.headingFontFamily,
              color: theme.textPrimaryHex,
            }}
          >
            {beat.screen.subtitle ?? beat.screen.command}
          </div>
        </div>

        {lines.map((line, idx) => {
          const delay = 0.2 + idx * 0.2;
          const reveal = Math.min(1, Math.max(0, (beatElapsedSec - delay) / 0.28));
          const tone = toneColorForSurface(line.tone, theme.isLightSurface);
          return (
            <div
              key={`glass-${line.label}-${idx}`}
              className="rounded-xl p-4"
              style={{
                ...cardChrome,
                opacity: 0.25 + 0.75 * reveal,
                transform: `translateX(${(1 - reveal) * 14}px)`,
              }}
            >
              <div className="flex items-center gap-2.5">
                <span
                  className="h-2.5 w-2.5 shrink-0 rounded-sm"
                  style={{ backgroundColor: tone }}
                />
                <span
                  className="truncate font-mono text-[14px] font-extrabold uppercase"
                  style={{ color: tone }}
                >
                  {line.label}
                </span>
              </div>
              <div
                className="mt-1.5 line-clamp-2 text-[18px] leading-snug font-semibold"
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
