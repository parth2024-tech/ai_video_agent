import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { Beat } from "../../schema/timeline";
import {
  cleanBadgeLabel,
  cleanStageEyebrow,
  DomainVectorGlyph,
  inferCurrencySymbol,
  InteractiveToggleSwitch,
  pickDomainGlyphKind,
} from "./DomainVisuals";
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
 * HeroPhoneStage: Dense, interactive 9:19.5 frameless smartphone UI (~60% vertical height).
 * Uses domain-aware currency/icons, spring toggles, cue-synced active tiles, and a populated
 * lower control deck so zero white dead-space remains at the bottom of the screen.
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
  const entranceY = isBeatOpening ? 0 : interpolate(phoneSpring, [0, 1], [16, 0]);

  const ambient = computeAmbientMotion(beatElapsedSec, beatDurationSec);
  const cues = resolveBeatCues(beat);
  const lines = beat.screen.lines.slice(0, 3);
  const { activeIndex, activeCue } = getActiveCueTargetIndex(
    cues,
    currentMs,
    Math.max(1, lines.length),
  );

  const tapCue = activeCue ?? cues[0];
  const tapPulse = tapCue ? getCuePulse(currentMs, tapCue.cue_ms, 700) : 0;
  const rippleRadius = interpolate(tapPulse, [0, 1], [10, 52]);
  const rippleOpacity = tapPulse;
  const targetRippleY = 395 + activeIndex * 144;

  const badgeInk = contrastInkOn(beat.accent_color);
  const currency = inferCurrencySymbol(beat);
  const glyphKind = pickDomainGlyphKind(
    `${beat.display_text} ${beat.screen.subtitle ?? ""} ${beat.screen.metric_label ?? ""}`,
  );
  const cleanTitle = cleanStageEyebrow(beat.eyebrow, beat.screen.window_title);
  const rawFooter = beat.screen.subtitle ?? beat.screen.window_title;
  const cleanFooter =
    rawFooter.length <= 24
      ? rawFooter
      : rawFooter.slice(0, 24).replace(/\s+\S*$/, "").trim() || rawFooter.slice(0, 24);

  const phoneShellBg = theme.isLightSurface ? "#FFFFFF" : "#0F172A";
  const phoneInnerBg = theme.isLightSurface ? "#F8FAFC" : "#111B2E";
  const phoneTileBg = theme.isLightSurface ? "#FFFFFF" : "#1B2942";
  const phoneBorder = theme.isLightSurface ? "#CBD5E1" : `${beat.accent_color}55`;
  const toggleCueMs = beat.start_ms + Math.round((beat.end_ms - beat.start_ms) * 0.42);
  const glareX = interpolate(ambient.progress, [0, 1], [-120, 620]);
  const gentleDriftX = ambient.driftX * 0.25;
  const gentleDriftY = ambient.driftY * 0.25;
  const gentleScale = 1 + (ambient.pushScale - 1) * 0.35;

  return (
    <div
      data-stage-roi="true"
      className="flex h-full w-full items-center justify-center"
    >
      <div
        className="relative flex h-[1120px] w-[560px] flex-col overflow-hidden rounded-[54px] p-5"
        style={{
          transform: `translate(${gentleDriftX}px, ${entranceY + gentleDriftY}px) scale(${gentleScale})`,
          backgroundColor: phoneShellBg,
          border: `4px solid ${phoneBorder}`,
          boxShadow: theme.isLightSurface
            ? "0 36px 90px -24px rgba(15, 23, 42, 0.22), 0 8px 24px -10px rgba(15, 23, 42, 0.12)"
            : `0 36px 90px -20px rgba(0, 0, 0, 0.72), 0 0 48px -12px ${beat.accent_color}30`,
        }}
      >
        {/* Specular glass sheen */}
        <div
          className="pointer-events-none absolute inset-y-0 z-20 w-24 -skew-x-12 opacity-[0.06]"
          style={{
            transform: `translateX(${glareX}px)`,
            background:
              "linear-gradient(90deg, transparent, rgba(255,255,255,0.65), transparent)",
          }}
        />

        {/* Status Bar */}
        <div
          className="mb-3 flex items-center justify-between px-4 pt-1 font-mono text-[15px] font-bold"
          style={{ color: theme.textMutedHex }}
        >
          <span>9:41</span>
          <span
            className="h-6 w-28 rounded-full"
            style={{ backgroundColor: theme.isLightSurface ? "#0F172A" : "#020617" }}
          />
          <span style={{ color: beat.accent_color }}>LIVE</span>
        </div>

        {/* App Viewport */}
        <div
          className="relative flex flex-1 flex-col justify-between overflow-hidden rounded-[38px] p-5"
          style={{
            backgroundColor: phoneInnerBg,
            border: `1px solid ${theme.surfaceBorderHex}`,
          }}
        >
          {/* App Top Bar */}
          <div className="flex items-center justify-between gap-3">
            <div className="min-w-0 flex-1">
              <div
                className="truncate font-mono text-[13px] font-extrabold tracking-wider uppercase"
                style={{ color: beat.accent_color }}
              >
                {cleanTitle}
              </div>
              <div
                data-overflow-check="true"
                className="py-0.5 text-[24px] leading-tight font-black tracking-tight"
                style={{
                  fontFamily: theme.headingFontFamily,
                  color: theme.textPrimaryHex,
                }}
              >
                {beat.screen.window_title}
              </div>
            </div>
            <div
              className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl text-[24px] font-black"
              style={{
                backgroundColor: `${beat.accent_color}1F`,
                color: beat.accent_color,
              }}
            >
              {currency}
            </div>
          </div>

          {/* Primary In-Phone Focal Banner with Vector Anchor */}
          <div
            className="relative flex items-center justify-between overflow-hidden rounded-3xl p-5"
            style={{
              backgroundColor: beat.accent_color,
              color: badgeInk,
              boxShadow: `0 18px 40px -16px ${beat.accent_color}88`,
            }}
          >
            <div className="min-w-0 flex-1 pr-3">
              <div className="font-mono text-[13px] font-extrabold tracking-wider uppercase opacity-85">
                {cleanBadgeLabel(beat.screen.metric_label ?? "", "Live Insight")}
              </div>
              <div
                data-overflow-check="true"
                className="mt-1 py-1 text-[34px] leading-[1.15] font-black tracking-tight"
              >
                {beat.screen.metric_value ?? beat.screen.subtitle ?? "Verified Ready"}
              </div>
            </div>
            <div className="flex h-16 w-16 shrink-0 items-center justify-center rounded-2xl bg-white/18">
              <DomainVectorGlyph kind={glyphKind} size={38} color={badgeInk} strokeWidth={2.4} />
            </div>
          </div>

          {/* Interactive Cue-Driven Rows */}
          <div className="flex flex-col gap-3">
            {lines.map((line, idx) => {
              const itemSpring = getCueItemSpring(frame, fps, beat.start_ms, cues, idx, 0.24);
              const isFocused = idx === activeIndex;
              const toneColor = toneColorForSurface(line.tone, theme.isLightSurface);
              const rowGlyph = pickDomainGlyphKind(`${line.label} ${line.detail}`);
              const tagText = cleanBadgeLabel(line.label, ["Alert", "Shield", "Summary"][idx % 3]);

              return (
                <div
                  key={`${line.label}-${idx}`}
                  className="flex items-center justify-between gap-3 rounded-2xl p-4"
                  style={{
                    opacity: idx === 0 ? 1 : interpolate(itemSpring, [0, 1], [0.25, 1]),
                    transform: `translateY(${idx === 0 ? 0 : interpolate(itemSpring, [0, 1], [16, 0])}px)`,
                    backgroundColor: isFocused
                      ? theme.isLightSurface
                        ? `${toneColor}16`
                        : `${toneColor}29`
                      : phoneTileBg,
                    border: `${isFocused ? 2.5 : 1}px solid ${isFocused ? toneColor : theme.surfaceBorderHex}`,
                    boxShadow: isFocused
                      ? `0 12px 28px -12px ${toneColor}55`
                      : "0 4px 12px -6px rgba(15, 23, 42, 0.08)",
                  }}
                >
                  <div className="flex min-w-0 flex-1 items-center gap-3.5">
                    <span
                      className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl"
                      style={{
                        backgroundColor: isFocused ? toneColor : `${toneColor}1E`,
                      }}
                    >
                      <DomainVectorGlyph
                        kind={rowGlyph}
                        size={24}
                        color={isFocused ? "#FFFFFF" : toneColor}
                      />
                    </span>
                    <div className="min-w-0 flex-1">
                      <div
                        className="truncate font-mono text-[13px] font-extrabold tracking-wider uppercase"
                        style={{ color: toneColor }}
                      >
                        {tagText}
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

          {/* Lower Third Interactive Control Card (eliminates dead bottom phone space) */}
          <div
            className="flex flex-col gap-3 rounded-2xl p-4"
            style={{
              backgroundColor: phoneTileBg,
              border: `1px solid ${theme.surfaceBorderHex}`,
            }}
          >
            <div className="flex items-center justify-between gap-2">
              <span
                className="font-mono text-[13px] font-extrabold tracking-wider uppercase"
                style={{ color: theme.textMutedHex }}
              >
                Live Protection
              </span>
              <InteractiveToggleSwitch
                cueMs={toggleCueMs}
                accentColor="#059669"
                mutedBg={theme.surfaceBorderHex}
                label={currentMs >= toggleCueMs ? "Active" : "Standby"}
                textColor={currentMs >= toggleCueMs ? "#059669" : theme.textMutedHex}
              />
            </div>

            <div className="flex items-center justify-between gap-3 border-t pt-3" style={{ borderColor: theme.surfaceBorderHex }}>
              <div
                data-overflow-check="true"
                className="font-mono text-[15px] leading-snug font-bold"
                style={{ color: theme.textPrimaryHex }}
              >
                {cleanFooter}
              </div>
              <span
                className="shrink-0 rounded-lg px-4 py-2 text-[15px] font-extrabold"
                style={{ backgroundColor: beat.accent_color, color: badgeInk }}
              >
                Start Free
              </span>
            </div>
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
