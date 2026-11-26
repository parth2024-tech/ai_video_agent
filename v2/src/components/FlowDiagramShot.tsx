import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { Beat } from "../../schema/timeline";
import { computeAmbientMotion } from "./microCuePhysics";
import { contrastInkOn, resolveStyleTheme, type ResolvedStyleTheme } from "./styleTheme";

type FlowDiagramShotProps = {
  beat: Beat;
  beatElapsedSec: number;
  beatDurationSec?: number;
  theme?: ResolvedStyleTheme;
};

/**
 * Non-laptop Tall 9:16 Architecture / Pipeline Diagram filling ~60% height.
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
  const progressRatio = Math.min(1, beatElapsedSec / (beatDurationSec * 0.88));
  const progressPct = Math.min(100, Math.round(progressRatio * 100));

  const leftLine = beat.screen.lines[0] ?? {
    label: "INPUT",
    detail: beat.screen.subtitle ?? "Source stream",
    tone: "amber",
  };
  const pipeLine = beat.screen.lines[1] ?? {
    label: "PIPE",
    detail: "Direct streaming worker",
    tone: "emerald",
  };
  const rightLine = beat.screen.lines[2] ?? {
    label: "OUTPUT",
    detail: beat.screen.metric_value ?? "Target ready",
    tone: "cyan",
  };
  const statusLine = beat.screen.lines[3] ?? {
    label: beat.screen.metric_label ?? "THROUGHPUT",
    detail: beat.screen.subtitle ?? "Pipeline active",
    tone: "slate",
  };

  // Sync any volume/count telemetry in lines[0] with live progress bar (no premature "100% done" mismatch)
  const volumeMatch = leftLine.detail.match(/(\d+(?:\.\d+)?)\s*(GB|MB|TB|files|lines)/i);
  const syncedTelemetry = volumeMatch
    ? `${((parseFloat(volumeMatch[1]) * progressPct) / 100).toFixed(1)} / ${volumeMatch[1]} ${volumeMatch[2]} • ${statusLine.detail}`
    : `${statusLine.label}: ${statusLine.detail}`;

  return (
    <div
      data-stage-roi="true"
      className="relative flex h-[1080px] w-full flex-col justify-between overflow-hidden rounded-3xl border p-8"
      style={{
        opacity,
        transform: `translateY(${translateY}px)`,
        borderColor: theme.isLightSurface ? theme.surfaceBorderHex : `${beat.accent_color}44`,
        backgroundColor: theme.isLightSurface ? theme.surfaceCardHex : "rgba(11, 16, 26, 0.94)",
        boxShadow: theme.isLightSurface
          ? "0 18px 48px -18px rgba(15, 23, 42, 0.16)"
          : `0 24px 80px -20px ${beat.accent_color}28`,
      }}
    >
      <div
        className="flex h-full w-full flex-col justify-between gap-6"
        style={{
          transform: `translate(${ambient.driftX}px, ${ambient.driftY}px) scale(${ambient.pushScale})`,
        }}
      >
      {/* Header bar */}
      <div
        className="flex items-center justify-between gap-4 border-b pb-4"
        style={{ borderColor: theme.surfaceBorderHex }}
      >
        <div
          className="min-w-0 flex-1 truncate font-mono text-[18px] font-semibold"
          style={{ color: theme.textPrimaryHex }}
        >
          <span className="mr-2 text-emerald-500">{beat.screen.prompt ?? "~ ❯"}</span>
          {beat.screen.command}
        </div>
        <div
          className="shrink-0 rounded-md px-3 py-1 font-mono text-[18px] font-bold"
          style={{
            color: theme.isLightSurface ? contrastInkOn(beat.accent_color) : beat.accent_color,
            backgroundColor: theme.isLightSurface ? beat.accent_color : `${beat.accent_color}1A`,
            border: `1px solid ${beat.accent_color}55`,
          }}
        >
          {beat.screen.metric_value ?? `${progressPct}%`}
        </div>
      </div>

      {/* 3-Node Architecture Pipe (100% data-driven from beat.screen.lines) */}
      <div className="flex items-center justify-between gap-3">
        {/* Source Node */}
        <div
          className="flex w-[255px] flex-col rounded-xl border p-4"
          style={{
            borderColor: theme.isLightSurface ? "#D9770666" : "rgba(251, 191, 36, 0.4)",
            backgroundColor: theme.isLightSurface ? "rgba(217, 119, 6, 0.08)" : "rgba(251, 191, 36, 0.1)",
          }}
        >
          <div
            className="mb-1 flex items-center gap-2 font-mono text-[18px] font-extrabold"
            style={{ color: theme.isLightSurface ? "#B45309" : "#FCD34D" }}
          >
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2">
              <path d="M18 10h-1.26A8 8 0 1 0 9 20h9a5 5 0 0 0 0-10z" />
            </svg>
            <span className="truncate">{leftLine.label}</span>
          </div>
          <div
            className="line-clamp-2 font-mono text-[15px] leading-snug"
            style={{ color: theme.textPrimaryHex }}
          >
            {leftLine.detail}
          </div>
        </div>

        {/* Animated Packet Stream Pipe */}
        <div className="relative flex min-w-0 flex-1 flex-col items-center">
          <div
            className="mb-2 truncate font-mono text-[14px] font-bold tracking-wider uppercase"
            style={{ color: theme.isLightSurface ? "#047857" : "#6EE7B7" }}
          >
            {pipeLine.label}
          </div>
          <svg width="100%" height="26" viewBox="0 0 200 26" preserveAspectRatio="none">
            <line
              x1="4"
              y1="13"
              x2="196"
              y2="13"
              stroke="rgba(148,163,184,0.3)"
              strokeWidth="4"
              strokeLinecap="round"
            />
            {[0, 1, 2, 3, 4].map((idx) => {
              const p = (beatElapsedSec * 1.35 + idx / 5) % 1;
              const cx = 10 + p * 180;
              return (
                <circle key={idx} cx={cx} cy="13" r="5.5" fill={beat.accent_color} />
              );
            })}
          </svg>
          <div
            className="mt-1 max-w-full truncate font-mono text-[13px]"
            style={{ color: theme.textMutedHex }}
          >
            {pipeLine.detail}
          </div>
        </div>

        {/* Target Node */}
        <div
          className="flex w-[255px] flex-col rounded-xl border p-4"
          style={{
            borderColor: theme.isLightSurface ? "#0284C766" : "rgba(56, 189, 248, 0.4)",
            backgroundColor: theme.isLightSurface ? "rgba(2, 132, 199, 0.08)" : "rgba(56, 189, 248, 0.1)",
          }}
        >
          <div
            className="mb-1 flex items-center gap-2 font-mono text-[18px] font-extrabold"
            style={{ color: theme.isLightSurface ? "#0369A1" : "#7DD3FC" }}
          >
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2">
              <rect x="2" y="3" width="20" height="8" rx="2" />
              <rect x="2" y="13" width="20" height="8" rx="2" />
            </svg>
            <span className="truncate">{rightLine.label}</span>
          </div>
          <div
            className="line-clamp-2 font-mono text-[15px] leading-snug"
            style={{ color: theme.textPrimaryHex }}
          >
            {rightLine.detail}
          </div>
        </div>
      </div>

      {/* Synced Live Progress + Pipeline Telemetry */}
      <div className="flex flex-col gap-2.5 pt-1">
        <div className="flex items-center justify-between gap-4 font-mono text-[17px]">
          <span
            className="min-w-0 flex-1 truncate"
            style={{ color: theme.textMutedHex }}
          >
            {syncedTelemetry}
          </span>
          <span
            style={{ color: theme.isLightSurface ? theme.textPrimaryHex : beat.accent_color }}
            className="shrink-0 font-bold"
          >
            {progressPct}%
          </span>
        </div>
        <div
          className="h-3.5 w-full overflow-hidden rounded-full"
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
