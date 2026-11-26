import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { Beat } from "../../schema/timeline";
import {
  computeAmbientMotion,
  getActiveCueTargetIndex,
  getCueItemSpring,
  getCuePulse,
  resolveBeatCues,
} from "./microCuePhysics";
import {
  contrastInkOn,
  resolveStyleTheme,
  toneColorForSurface,
  type ResolvedStyleTheme,
} from "./styleTheme";

type MobileDeviceStageProps = {
  beat: Beat;
  beatElapsedSec: number;
  beatDurationSec?: number;
  theme?: ResolvedStyleTheme;
};

/**
 * HeroPhoneStage: Tall 9:19.5 centered frameless mobile canvas (~60% frame height).
 * Eliminates flanking duplicate cards so all proof lives interactively inside crisp mobile UI
 * with word-synced touch ripples, scroll choreography, and subtle continuous ambient motion.
 */
export const MobileDeviceStage: React.FC<MobileDeviceStageProps> = ({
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

  const phoneSpring = spring({
    frame: localFrame,
    fps,
    config: { damping: 19, stiffness: 170 },
  });
  const entranceY = isBeatOpening ? 0 : interpolate(phoneSpring, [0, 1], [18, 0]);

  const ambient = computeAmbientMotion(beatElapsedSec, beatDurationSec);
  const cues = resolveBeatCues(beat);
  const lines = beat.screen.lines.slice(0, 4);
  const { activeIndex, activeCue } = getActiveCueTargetIndex(
    cues,
    currentMs,
    Math.max(1, lines.length),
  );

  // Discrete touch ripple triggered when each micro-cue hits
  const tapCue = activeCue ?? cues[0];
  const tapPulse = tapCue ? getCuePulse(currentMs, tapCue.cue_ms, 700) : 0;
  const rippleRadius = interpolate(tapPulse, [0, 1], [10, 56]);
  const rippleOpacity = tapPulse;
  const targetRippleY = 390 + activeIndex * 144;

  // Continuous smooth vertical scroll shift inside phone feed
  const feedScrollY = interpolate(
    ambient.progress,
    [0, 1],
    [0, lines.length > 3 ? -42 : -14],
  );

  const badgeInk = contrastInkOn(beat.accent_color);
  const baseProgress = beat.screen.progress_pct ?? 72;
  const animatedPct = Math.round(
    interpolate(ambient.progress, [0, 1], [Math.max(22, baseProgress - 24), baseProgress]),
  );

  const phoneShellBg = theme.isLightSurface ? "#FFFFFF" : "#0B1120";
  const phoneInnerBg = theme.isLightSurface ? "#F8FAFC" : "#0F172A";
  const phoneTileBg = theme.isLightSurface ? "#FFFFFF" : "#162238";
  const phoneBorder = theme.isLightSurface ? "#CBD5E1" : `${beat.accent_color}45`;
  const glareX = interpolate(ambient.progress, [0, 1], [-120, 620]);

  return (
    <div
      data-stage-roi="true"
      className="flex h-full w-full items-center justify-center"
    >
      <div
        className="relative flex h-[1120px] w-[560px] flex-col overflow-hidden rounded-[54px] p-5"
        style={{
          transform: `translate(${ambient.driftX}px, ${entranceY + ambient.driftY}px) scale(${ambient.pushScale})`,
          backgroundColor: phoneShellBg,
          border: `4px solid ${phoneBorder}`,
          boxShadow: theme.isLightSurface
            ? "0 36px 90px -24px rgba(15, 23, 42, 0.22), 0 8px 24px -10px rgba(15, 23, 42, 0.12)"
            : `0 36px 90px -20px rgba(0, 0, 0, 0.72), 0 0 48px -12px ${beat.accent_color}30`,
        }}
      >
        {/* Subtle glass specular sheen moving gently during the beat */}
        <div
          className="pointer-events-none absolute inset-y-0 z-20 w-28 -skew-x-12 opacity-20"
          style={{
            transform: `translateX(${glareX}px)`,
            background:
              "linear-gradient(90deg, transparent, rgba(255,255,255,0.65), transparent)",
          }}
        />

        {/* Status Bar + Dynamic Island */}
        <div
          className="mb-4 flex items-center justify-between px-4 pt-1 font-mono text-[15px] font-bold"
          style={{ color: theme.textMutedHex }}
        >
          <span>9:41</span>
          <span
            className="h-6 w-28 rounded-full"
            style={{ backgroundColor: theme.isLightSurface ? "#0F172A" : "#020617" }}
          />
          <span style={{ color: beat.accent_color }}>LIVE</span>
        </div>

        {/* App Viewport Container */}
        <div
          className="relative flex flex-1 flex-col overflow-hidden rounded-[38px] p-5"
          style={{
            backgroundColor: phoneInnerBg,
            border: `1px solid ${theme.surfaceBorderHex}`,
          }}
        >
          {/* App Top Bar */}
          <div className="mb-4 flex items-center justify-between">
            <div className="min-w-0 flex-1">
              <div
                className="font-mono text-[14px] font-bold tracking-wider uppercase"
                style={{ color: theme.textMutedHex }}
              >
                {beat.eyebrow}
              </div>
              <div
                data-overflow-check="true"
                className="truncate text-[26px] font-black tracking-tight"
                style={{
                  fontFamily: theme.headingFontFamily,
                  color: theme.textPrimaryHex,
                }}
              >
                {beat.screen.window_title}
              </div>
            </div>
            <div
              className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl"
              style={{
                backgroundColor: `${beat.accent_color}1F`,
                color: beat.accent_color,
              }}
            >
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
                <path d="M12 2v20M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6" />
              </svg>
            </div>
          </div>

          {/* Primary In-Phone Hero Card */}
          <div
            className="mb-5 rounded-3xl p-5"
            style={{
              backgroundColor: beat.accent_color,
              color: badgeInk,
              boxShadow: `0 18px 40px -16px ${beat.accent_color}88`,
            }}
          >
            <div className="font-mono text-[14px] font-extrabold tracking-wider uppercase opacity-85">
              {beat.screen.metric_label ?? "ACTIVE INSIGHT"}
            </div>
            <div
              data-overflow-check="true"
              className="mt-1 py-1 text-[34px] leading-[1.15] font-black tracking-tight"
            >
              {beat.screen.metric_value ?? beat.screen.subtitle ?? "Verified Ready"}
            </div>
            <div className="mt-3.5 h-3 w-full overflow-hidden rounded-full bg-black/20">
              <div
                className="h-full rounded-full"
                style={{
                  width: `${animatedPct}%`,
                  backgroundColor: badgeInk,
                }}
              />
            </div>
          </div>

          {/* Interactive Feed Items triggered sequentially by micro_cues */}
          <div
            className="relative flex flex-1 flex-col gap-3.5"
            style={{ transform: `translateY(${feedScrollY}px)` }}
          >
            {lines.map((line, idx) => {
              const itemSpring = getCueItemSpring(frame, fps, beat.start_ms, cues, idx, 0.25);
              const isFocused = idx === activeIndex;
              const toneColor = toneColorForSurface(line.tone, theme.isLightSurface);
              const rowScale = isFocused ? 1.02 : 0.99;

              return (
                <div
                  key={`${line.label}-${idx}`}
                  className="flex items-center justify-between gap-3.5 rounded-2xl p-4"
                  style={{
                    opacity: interpolate(itemSpring, [0, 1], [0.25, 1]),
                    transform: `translateY(${interpolate(itemSpring, [0, 1], [16, 0])}px) scale(${rowScale})`,
                    backgroundColor: phoneTileBg,
                    border: `${isFocused ? 2.5 : 1}px solid ${isFocused ? toneColor : theme.surfaceBorderHex}`,
                    boxShadow: isFocused
                      ? `0 12px 28px -12px ${toneColor}55`
                      : "0 4px 12px -6px rgba(15, 23, 42, 0.08)",
                  }}
                >
                  <div className="flex min-w-0 flex-1 items-center gap-3.5">
                    <span
                      className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl font-mono text-[16px] font-black"
                      style={{
                        backgroundColor: `${toneColor}20`,
                        color: toneColor,
                      }}
                    >
                      0{idx + 1}
                    </span>
                    <div className="min-w-0 flex-1">
                      <div
                        className="truncate font-mono text-[14px] font-extrabold tracking-wider uppercase"
                        style={{ color: toneColor }}
                      >
                        {line.label}
                      </div>
                      <div
                        data-overflow-check="true"
                        className="py-0.5 text-[19px] leading-snug font-bold"
                        style={{ color: theme.textPrimaryHex }}
                      >
                        {line.detail}
                      </div>
                    </div>
                  </div>
                  <svg
                    width="20"
                    height="20"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke={isFocused ? toneColor : theme.textMutedHex}
                    strokeWidth="2.5"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    className="shrink-0"
                  >
                    <path d="M9 18l6-6-6-6" />
                  </svg>
                </div>
              );
            })}
          </div>

          {/* Bottom Phone Interactive Action Bar */}
          <div
            className="mt-4 flex items-center justify-between rounded-2xl px-4 py-3"
            style={{
              backgroundColor: phoneTileBg,
              border: `1px solid ${theme.surfaceBorderHex}`,
            }}
          >
            <span
              className="truncate font-mono text-[15px] font-semibold"
              style={{ color: theme.textMutedHex }}
            >
              {beat.screen.subtitle ?? beat.screen.command}
            </span>
            <span
              className="shrink-0 rounded-lg px-3.5 py-1.5 text-[15px] font-extrabold"
              style={{ backgroundColor: beat.accent_color, color: badgeInk }}
            >
              Explore
            </span>
          </div>
        </div>

        {/* Synchronized Touch Tap Ripple */}
        {rippleOpacity > 0.02 && (
          <div
            className="pointer-events-none absolute right-14 z-30 rounded-full"
            style={{
              top: targetRippleY,
              width: rippleRadius * 2,
              height: rippleRadius * 2,
              marginLeft: -rippleRadius,
              marginTop: -rippleRadius,
              border: `3px solid ${beat.accent_color}`,
              backgroundColor: `${beat.accent_color}33`,
              opacity: rippleOpacity,
            }}
          />
        )}
      </div>
    </div>
  );
};
