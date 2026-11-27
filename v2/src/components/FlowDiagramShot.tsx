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
  contrastInkOn,
  resolveCardChrome,
  resolveStyleTheme,
  toneColorForSurface,
  type ResolvedStyleTheme,
} from "./styleTheme";

type FlowDiagramShotProps = {
  beat: Beat;
  beatElapsedSec: number;
  beatDurationSec?: number;
  theme?: ResolvedStyleTheme;
};

/**
 * Vertical 3-Tier Execution Pipeline filling the 9:16 card interior cleanly.
 * Stacks Source -> Transform -> Output nodes vertically with animated vertical pulse
 * connectors, cue-synced node reveals, vector icons, and an interactive status switch.
 */
export const FlowDiagramShot: React.FC<FlowDiagramShotProps> = ({
  beat,
  beatElapsedSec,
  beatDurationSec: propDurSec,
  theme: propTheme,
}) => {
  const theme = propTheme ?? resolveStyleTheme(null);
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const currentMs = (frame / fps) * 1000;
  const beatStartFrame = Math.round((beat.start_ms / 1000) * fps);
  const localFrame = Math.max(0, frame - beatStartFrame);
  const isBeatOpening = currentMs <= beat.start_ms + 80;

  const enterSpring = spring({
    frame: localFrame,
    fps,
    config: { damping: 18, stiffness: 165 },
  });
  const opacity = isBeatOpening ? 1 : interpolate(enterSpring, [0, 1], [0.75, 1]);
  const translateY = isBeatOpening ? 0 : interpolate(enterSpring, [0, 1], [12, 0]);

  const beatDurationSec = propDurSec ?? Math.max(1.2, (beat.end_ms - beat.start_ms) / 1000);
  const ambient = computeAmbientMotion(beatElapsedSec, beatDurationSec);
  const cues = resolveBeatCues(beat);
  const progressRatio = Math.min(1, beatElapsedSec / (beatDurationSec * 0.88));
  const progressPct = Math.min(100, Math.round(progressRatio * 100));

  const stages = [
    beat.screen.lines[0] ?? {
      label: "Source",
      detail: beat.screen.subtitle ?? "Input stream",
      tone: "amber" as const,
    },
    beat.screen.lines[1] ?? {
      label: "Process",
      detail: "Direct transformation step",
      tone: "emerald" as const,
    },
    beat.screen.lines[2] ?? {
      label: "Outcome",
      detail: beat.screen.metric_value ?? "Verified target",
      tone: "cyan" as const,
    },
  ];
  const statusLine = beat.screen.lines[3] ?? {
    label: beat.screen.metric_label ?? "STATUS",
    detail: beat.screen.subtitle ?? "Pipeline trace active",
    tone: "slate" as const,
  };

  const volumeMatch = stages[0].detail.match(/(\d+(?:\.\d+)?)\s*(GB|MB|TB|files|lines)/i);
  const syncedTelemetry = volumeMatch
    ? `${((parseFloat(volumeMatch[1]) * progressPct) / 100).toFixed(1)} / ${volumeMatch[1]} ${volumeMatch[2]} • ${statusLine.detail}`
    : `${cleanBadgeLabel(statusLine.label, "Trace")}: ${statusLine.detail}`;

  const cardChrome = resolveCardChrome(theme, beat.accent_color);
  const toggleCueMs = beat.start_ms + Math.round((beat.end_ms - beat.start_ms) * 0.55);

  return (
    <div
      data-stage-roi="true"
      className="relative flex h-[1080px] w-full flex-col justify-between overflow-hidden rounded-3xl p-6"
      style={{
        ...cardChrome,
        opacity,
        transform: `translateY(${translateY}px)`,
      }}
    >
      <div
        className="flex h-full w-full flex-col justify-between gap-4"
        style={{
          transform: `translate(${ambient.driftX * 0.4}px, ${ambient.driftY * 0.4}px) scale(${1 + (ambient.pushScale - 1) * 0.5})`,
        }}
      >
        {/* Header Command / Topic Strip */}
        <div
          className="flex items-center justify-between gap-4 border-b pb-4"
          style={{ borderColor: theme.surfaceBorderHex }}
        >
          <div
            data-overflow-check="true"
            className="min-w-0 flex-1 py-0.5 font-mono text-[19px] leading-snug font-bold"
            style={{ color: theme.textPrimaryHex }}
          >
            <span className="mr-2" style={{ color: beat.accent_color }}>
              {beat.screen.prompt ?? "~ ❯"}
            </span>
            {beat.screen.command}
          </div>
          <div
            className="shrink-0 rounded-lg px-3.5 py-1.5 font-mono text-[16px] font-black"
            style={{
              color: contrastInkOn(beat.accent_color),
              backgroundColor: beat.accent_color,
            }}
          >
            {beat.screen.metric_value ?? `${progressPct}%`}
          </div>
        </div>

        {/* Vertical 3-Tier Pipeline Nodes + Animated Connectors */}
        <div className="flex flex-1 flex-col justify-between gap-2 py-1">
          {stages.map((node, idx) => {
            const nodeSpring = getCueItemSpring(frame, fps, beat.start_ms, cues, idx, 0.22);
            const toneColor = toneColorForSurface(node.tone, theme.isLightSurface);
            const glyph = pickDomainGlyphKind(`${node.label} ${node.detail}`);
            const nodeTitle = cleanBadgeLabel(node.label, ["Input", "Transform", "Output"][idx]);

            return (
              <React.Fragment key={`${nodeTitle}-${idx}`}>
                <div
                  className="flex flex-1 items-center justify-between gap-4 rounded-2xl border p-5"
                  style={{
                    opacity: idx === 0 ? 1 : interpolate(nodeSpring, [0, 1], [0.28, 1]),
                    transform: `translateY(${idx === 0 ? 0 : interpolate(nodeSpring, [0, 1], [16, 0])}px)`,
                    borderColor: `${toneColor}55`,
                    backgroundColor: theme.isLightSurface ? `${toneColor}10` : `${toneColor}1E`,
                    boxShadow: `0 10px 26px -14px ${toneColor}44`,
                  }}
                >
                  <div className="flex min-w-0 flex-1 items-center gap-4">
                    <div
                      className="flex h-16 w-16 shrink-0 items-center justify-center rounded-2xl"
                      style={{ backgroundColor: toneColor }}
                    >
                      <DomainVectorGlyph kind={glyph} size={34} color="#FFFFFF" strokeWidth={2.3} />
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2.5">
                        <span
                          className="rounded px-2 py-0.5 font-mono text-[12px] font-black tracking-wider uppercase"
                          style={{ backgroundColor: `${toneColor}22`, color: toneColor }}
                        >
                          0{idx + 1} // {nodeTitle}
                        </span>
                      </div>
                      <div
                        data-overflow-check="true"
                        className="mt-1.5 py-0.5 text-[24px] leading-snug font-extrabold"
                        style={{
                          fontFamily: theme.headingFontFamily,
                          color: theme.textPrimaryHex,
                        }}
                      >
                        {node.detail}
                      </div>
                    </div>
                  </div>
                  {idx === 2 && (
                    <div className="shrink-0">
                      <InteractiveToggleSwitch
                        cueMs={toggleCueMs}
                        accentColor={toneColor}
                        mutedBg={theme.surfaceBorderHex}
                        label={currentMs >= toggleCueMs ? "Verified" : "Tracing"}
                        textColor={currentMs >= toggleCueMs ? toneColor : theme.textMutedHex}
                      />
                    </div>
                  )}
                </div>

                {idx < stages.length - 1 && (
                  <div className="flex items-center justify-center py-0.5">
                    <svg width="28" height="36" viewBox="0 0 28 36">
                      <line
                        x1="14"
                        y1="2"
                        x2="14"
                        y2="34"
                        stroke={theme.surfaceBorderHex}
                        strokeWidth="4"
                        strokeLinecap="round"
                      />
                      {[0, 1].map((dot) => {
                        const p = (beatElapsedSec * 1.6 + dot * 0.5 + idx * 0.25) % 1;
                        return (
                          <circle
                            key={dot}
                            cx="14"
                            cy={4 + p * 28}
                            r="4.5"
                            fill={beat.accent_color}
                          />
                        );
                      })}
                    </svg>
                  </div>
                )}
              </React.Fragment>
            );
          })}
        </div>

        {/* Footer Synced Telemetry */}
        <div
          className="flex flex-col gap-2 border-t pt-3.5"
          style={{ borderColor: theme.surfaceBorderHex }}
        >
          <div className="flex items-center justify-between gap-4 font-mono text-[16px]">
            <span className="min-w-0 flex-1 truncate" style={{ color: theme.textMutedHex }}>
              {syncedTelemetry}
            </span>
            <span
              className="shrink-0 font-black"
              style={{ color: theme.isLightSurface ? theme.textPrimaryHex : beat.accent_color }}
            >
              {progressPct}%
            </span>
          </div>
          <div
            className="h-3 w-full overflow-hidden rounded-full"
            style={{
              backgroundColor: theme.isLightSurface ? "rgba(15, 23, 42, 0.10)" : "#0F172A",
            }}
          >
            <div
              className="h-full rounded-full"
              style={{
                width: `${progressPct}%`,
                backgroundColor: beat.accent_color,
              }}
            />
          </div>
        </div>
      </div>
    </div>
  );
};
