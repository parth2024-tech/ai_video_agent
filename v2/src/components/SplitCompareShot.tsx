import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { Beat } from "../../schema/timeline";
import {
  cleanBadgeLabel,
  DomainVectorGlyph,
  InteractiveToggleSwitch,
  pickDomainGlyphKind,
} from "./DomainVisuals";
import {
  computeAmbientMotion,
  getCueItemSpring,
  resolveBeatCues,
} from "./microCuePhysics";
import {
  resolveCardChrome,
  resolveStyleTheme,
  toneColorForSurface,
  type ResolvedStyleTheme,
} from "./styleTheme";

type SplitCompareShotProps = {
  beat: Beat;
  beatElapsedSec: number;
  beatDurationSec?: number;
  theme?: ResolvedStyleTheme;
};

/**
 * High-Density Vertical VS Comparison primitive (Before/Risk vs After/Protected).
 * Fills interior space with contrasting banner bars, large 64px vector anchors,
 * sequential evidence bullets, and spring UI toggles. Zero empty card air.
 */
export const SplitCompareShot: React.FC<SplitCompareShotProps> = ({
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
  const isBeatOpening = currentMs <= beat.start_ms + 80;
  const ambient = computeAmbientMotion(beatElapsedSec, beatDurationSec);
  const cues = resolveBeatCues(beat);

  const leftLine = beat.screen.lines[0] ?? {
    label: "Risk",
    detail: "Unverified manual steps",
    tone: "rose",
  };
  const rightLine = beat.screen.lines[1] ?? {
    label: "Protected",
    detail: beat.screen.subtitle ?? "Automated safety check",
    tone: "emerald",
  };
  const takeLine = beat.screen.lines[2] ?? {
    label: "Outcome",
    detail: beat.screen.metric_value ?? "Verified safe",
    tone: "cyan",
  };

  const leftSpring = getCueItemSpring(frame, fps, beat.start_ms, cues, 0, 0.2);
  const bridgeCueMs = beat.start_ms + Math.round((beat.end_ms - beat.start_ms) * 0.38);
  const bridgeSpring = spring({
    frame: isBeatOpening ? 999 : Math.max(0, frame - Math.round((bridgeCueMs / 1000) * fps)),
    fps,
    config: { damping: 14, stiffness: 210 },
  });
  const rightSpring = getCueItemSpring(frame, fps, beat.start_ms, cues, 1, 0.4);
  const takeSpring = getCueItemSpring(frame, fps, beat.start_ms, cues, 2, 0.65);

  const riskColor = theme.isLightSurface ? "#DC2626" : "#FB7185";
  const safeColor = theme.isLightSurface ? "#059669" : "#34D399";
  const takeColor = toneColorForSurface(takeLine.tone, theme.isLightSurface);
  const cardChrome = resolveCardChrome(theme, beat.accent_color);

  const riskGlyph = pickDomainGlyphKind(`${leftLine.label} ${leftLine.detail} scam alert`);
  const safeGlyph = pickDomainGlyphKind(`${rightLine.label} ${rightLine.detail} shield safe`);
  const beforeTag = cleanBadgeLabel(leftLine.label, "Without Guard");
  const afterTag = cleanBadgeLabel(rightLine.label, "Protected Mode");
  const outcomeTag = cleanBadgeLabel(takeLine.label, "Result");

  const barPulseWidth = interpolate(rightSpring, [0, 1], [18, 94]);

  return (
    <div
      data-stage-roi="true"
      className="flex h-[1080px] w-full flex-col justify-between overflow-hidden rounded-3xl p-6"
      style={cardChrome}
    >
      <div
        className="flex h-full w-full flex-col justify-between gap-4"
        style={{
          transform: `translate(${ambient.driftX}px, ${ambient.driftY}px) scale(${ambient.pushScale})`,
        }}
      >
        {/* BEFORE / RISK PANEL */}
        <div
          className="flex flex-1 flex-col justify-between overflow-hidden rounded-2xl border"
          style={{
            opacity: isBeatOpening ? 1 : interpolate(leftSpring, [0, 1], [0.5, 1]),
            transform: `translateY(${isBeatOpening ? 0 : interpolate(leftSpring, [0, 1], [12, 0])}px)`,
            borderColor: `${riskColor}66`,
            backgroundColor: theme.isLightSurface ? "rgba(220, 38, 38, 0.06)" : "rgba(251, 113, 133, 0.10)",
          }}
        >
          {/* High-contrast Red Warning Header Strip */}
          <div
            className="flex items-center justify-between px-6 py-3.5"
            style={{ backgroundColor: riskColor, color: "#FFFFFF" }}
          >
            <div className="flex items-center gap-2.5">
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" strokeWidth="2.8" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="12" cy="12" r="9" />
                <line x1="15" y1="9" x2="9" y2="15" />
                <line x1="9" y1="9" x2="15" y2="15" />
              </svg>
              <span className="font-mono text-[17px] font-black tracking-wider uppercase">
                RISK // {beforeTag}
              </span>
            </div>
            <span className="rounded-md bg-black/20 px-3 py-1 font-mono text-[14px] font-bold uppercase">
              Unverified
            </span>
          </div>

          {/* Populated Interior Row + Large 64px Vector Anchor */}
          <div className="flex flex-1 items-center justify-between gap-5 px-6 py-5">
            <div className="flex min-w-0 flex-1 flex-col gap-3">
              <div
                data-overflow-check="true"
                className="py-1 text-[34px] leading-[1.2] font-black tracking-tight"
                style={{
                  fontFamily: theme.headingFontFamily,
                  color: theme.textPrimaryHex,
                }}
              >
                {leftLine.detail}
              </div>
              <div className="flex items-center gap-2.5">
                <span
                  className="rounded-md px-3 py-1 font-mono text-[14px] font-extrabold uppercase"
                  style={{ backgroundColor: `${riskColor}22`, color: riskColor }}
                >
                  Manual Guesswork
                </span>
                <span
                  className="font-mono text-[15px] font-semibold"
                  style={{ color: theme.textMutedHex }}
                >
                  High error exposure
                </span>
              </div>
            </div>
            <div
              className="flex h-24 w-24 shrink-0 items-center justify-center rounded-2xl"
              style={{ backgroundColor: `${riskColor}1E` }}
            >
              <DomainVectorGlyph kind={riskGlyph} size={56} color={riskColor} strokeWidth={2.2} />
            </div>
          </div>
        </div>

        {/* CENTER ANIMATED VS BRIDGE */}
        <div className="flex items-center justify-between gap-4 px-2 py-1">
          <div className="h-[2px] flex-1" style={{ backgroundColor: theme.surfaceBorderHex }} />
          <div
            className="flex items-center gap-2 rounded-xl px-5 py-2 font-mono text-[18px] font-black tracking-wider uppercase"
            style={{
              backgroundColor: beat.accent_color,
              color: "#FFFFFF",
              transform: `scale(${interpolate(bridgeSpring, [0, 1], [0.85, 1])})`,
              boxShadow: `0 8px 20px -8px ${beat.accent_color}88`,
            }}
          >
            <span>VS</span>
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.8" strokeLinecap="round" strokeLinejoin="round">
              <path d="M12 5v14M19 12l-7 7-7-7" />
            </svg>
          </div>
          <div className="h-[2px] flex-1" style={{ backgroundColor: theme.surfaceBorderHex }} />
        </div>

        {/* AFTER / PROTECTED PANEL */}
        <div
          className="flex flex-[1.15] flex-col justify-between overflow-hidden rounded-2xl border"
          style={{
            opacity: interpolate(rightSpring, [0, 1], [0.35, 1]),
            transform: `translateY(${interpolate(rightSpring, [0, 1], [16, 0])}px)`,
            borderColor: `${safeColor}77`,
            backgroundColor: theme.isLightSurface ? "rgba(5, 150, 105, 0.08)" : "rgba(52, 211, 153, 0.12)",
          }}
        >
          {/* High-contrast Emerald Header Strip */}
          <div
            className="flex items-center justify-between px-6 py-3.5"
            style={{ backgroundColor: safeColor, color: "#FFFFFF" }}
          >
            <div className="flex items-center gap-2.5">
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" strokeWidth="2.8" strokeLinecap="round" strokeLinejoin="round">
                <polyline points="20 6 9 17 4 12" />
              </svg>
              <span className="font-mono text-[17px] font-black tracking-wider uppercase">
                SAFE // {afterTag}
              </span>
            </div>
            <InteractiveToggleSwitch
              cueMs={bridgeCueMs}
              accentColor="#0F172A"
              mutedBg="rgba(255,255,255,0.35)"
              label={currentMs >= bridgeCueMs ? "ON" : "OFF"}
              textColor="#FFFFFF"
            />
          </div>

          <div className="flex flex-1 items-center justify-between gap-5 px-6 py-5">
            <div className="flex min-w-0 flex-1 flex-col gap-3">
              <div
                data-overflow-check="true"
                className="py-1 text-[34px] leading-[1.2] font-black tracking-tight"
                style={{
                  fontFamily: theme.headingFontFamily,
                  color: theme.textPrimaryHex,
                }}
              >
                {rightLine.detail}
              </div>
              <div className="h-3 w-full overflow-hidden rounded-full bg-black/10">
                <div
                  className="h-full rounded-full"
                  style={{ width: `${barPulseWidth}%`, backgroundColor: safeColor }}
                />
              </div>
            </div>
            <div
              className="flex h-24 w-24 shrink-0 items-center justify-center rounded-2xl"
              style={{ backgroundColor: `${safeColor}22` }}
            >
              <DomainVectorGlyph kind={safeGlyph} size={56} color={safeColor} strokeWidth={2.2} />
            </div>
          </div>

          {/* Bottom Verified Outcome Takeaway Strip */}
          <div
            className="flex items-center justify-between gap-4 border-t px-6 py-4"
            style={{
              opacity: interpolate(takeSpring, [0, 1], [0.35, 1]),
              borderColor: `${safeColor}44`,
              backgroundColor: theme.isLightSurface ? "rgba(255,255,255,0.75)" : "rgba(15, 23, 42, 0.55)",
            }}
          >
            <span
              className="shrink-0 rounded-md px-3 py-1 font-mono text-[14px] font-black uppercase"
              style={{ backgroundColor: `${takeColor}22`, color: takeColor }}
            >
              {outcomeTag}
            </span>
            <div
              data-overflow-check="true"
              className="min-w-0 flex-1 py-0.5 text-right text-[20px] leading-snug font-extrabold"
              style={{ color: theme.textPrimaryHex }}
            >
              {takeLine.detail}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
