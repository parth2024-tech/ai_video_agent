import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { Beat } from "../../schema/timeline";
import { computeAmbientMotion } from "./microCuePhysics";
import {
  contrastInkOn,
  resolveStyleTheme,
  toneColorForSurface,
  type ResolvedStyleTheme,
} from "./styleTheme";

type EditorialHookShotProps = {
  beat: Beat;
  beatElapsedSec: number;
  beatDurationSec?: number;
  theme?: ResolvedStyleTheme;
};

/**
 * Non-laptop Shot Primitive 1: Full-screen vertical kinetic editorial hook (~60% frame height).
 */
export const EditorialHookShot: React.FC<EditorialHookShotProps> = ({
  beat,
  beatElapsedSec,
  beatDurationSec,
  theme: propTheme,
}) => {
  const theme = propTheme ?? resolveStyleTheme(null);
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const currentMs = (frame / fps) * 1000;
  const beatStartFrame = Math.round((beat.start_ms / 1000) * fps);
  const localFrame = Math.max(0, frame - beatStartFrame);
  const isBeatOpening = currentMs <= beat.start_ms + 80;

  const cardSpring = spring({
    frame: localFrame,
    fps,
    config: { damping: 18, stiffness: 170 },
  });
  const scale = isBeatOpening ? 1 : interpolate(cardSpring, [0, 1], [0.96, 1]);
  const opacity = isBeatOpening ? 1 : interpolate(cardSpring, [0, 1], [0.75, 1]);
  const beatSpanSec = beatDurationSec ?? Math.max(1.2, (beat.end_ms - beat.start_ms) / 1000);
  const ambient = computeAmbientMotion(beatElapsedSec, beatSpanSec);

  const cmd = beat.screen.command;
  const beatSpanSec2 = beatSpanSec;
  const continuousProgressPct = Math.min(100, Math.max(8, Math.round((beatElapsedSec / beatSpanSec2) * 100)));
  const activeTileIdx = Math.floor((beatElapsedSec / beatSpanSec2) * Math.max(1, Math.min(4, beat.screen.lines.length)));
  const typeDuration = 0.7;
  const typedCount = Math.min(
    cmd.length,
    Math.floor((beatElapsedSec / typeDuration) * cmd.length) + 1,
  );
  const enterFlash = beatElapsedSec >= 0.7 && beatElapsedSec < 0.88;
  const executed = beatElapsedSec >= 0.88;
  const execElapsed = Math.max(0, beatElapsedSec - 0.88);
  const cursorOn = Math.floor(beatElapsedSec * 3.5) % 2 === 0;
  return (
    <div
      data-stage-roi="true"
      className="relative flex h-[1080px] w-full flex-col justify-between overflow-hidden rounded-3xl border p-8"
      style={{
        opacity,
        transform: `scale(${scale})`,
        borderColor: theme.isLightSurface ? theme.surfaceBorderHex : `${beat.accent_color}44`,
        backgroundColor: theme.isLightSurface ? theme.surfaceCardHex : "rgba(11, 16, 26, 0.94)",
        boxShadow: theme.isLightSurface
          ? "0 18px 48px -18px rgba(15, 23, 42, 0.16)"
          : `0 24px 80px -20px ${beat.accent_color}30`,
      }}
    >
      <div
        className="flex h-full w-full flex-col justify-between"
        style={{
          transform: `translate(${ambient.driftX}px, ${ambient.driftY}px) scale(${ambient.pushScale})`,
        }}
      >
      {/* Subtle geometric studio grid */}
      <div
        className="pointer-events-none absolute inset-0 opacity-20"
        style={{
          backgroundImage:
            "linear-gradient(to right, rgba(148,163,184,0.18) 1px, transparent 1px), linear-gradient(to bottom, rgba(148,163,184,0.18) 1px, transparent 1px)",
          backgroundSize: "36px 36px",
        }}
      />

      {/* Top Terminal Chrome + Big Metric */}
      <div
        className="relative z-10 mb-5 flex items-center justify-between gap-4 border-b pb-4"
        style={{ borderColor: theme.surfaceBorderHex }}
      >
        <div className="flex items-center gap-2.5">
          <span className="h-3 w-3 rounded-full bg-[#FF5F56]" />
          <span className="h-3 w-3 rounded-full bg-[#FFBD2E]" />
          <span className="h-3 w-3 rounded-full bg-[#27C93F]" />
          <span
            className="ml-2 font-mono text-[18px] font-semibold"
            style={{ color: theme.textMutedHex }}
          >
            {beat.screen.window_title}
          </span>
        </div>
        {beat.screen.metric_value && (
          <div
            className="rounded-md px-3 py-1 font-mono text-[18px] font-bold"
            style={{
              color: theme.isLightSurface ? contrastInkOn(beat.accent_color) : beat.accent_color,
              backgroundColor: theme.isLightSurface ? beat.accent_color : `${beat.accent_color}1A`,
              border: `1px solid ${beat.accent_color}55`,
            }}
          >
            {beat.screen.metric_value}
          </div>
        )}
      </div>

      {/* Causal CLI Command Prompt */}
      <div
        className="relative z-10 mb-5 flex items-center justify-between rounded-xl border px-5 py-4 font-mono text-[24px] font-bold"
        style={{
          borderColor: enterFlash
            ? beat.accent_color
            : theme.isLightSurface
              ? theme.surfaceBorderHex
              : "rgba(56,189,248,0.28)",
          backgroundColor: enterFlash
            ? `${beat.accent_color}1F`
            : theme.isLightSurface
              ? "#0F172A"
              : "#070B12",
        }}
      >
        <div className="min-w-0 flex-1 truncate">
          <span className="mr-3 text-emerald-400">{beat.screen.prompt ?? "~ ❯"}</span>
          <span className="text-slate-50">
            {cmd.slice(0, typedCount)}
            {!executed && cursorOn ? "▋" : ""}
          </span>
        </div>
        {enterFlash && (
          <span
            className="ml-3 shrink-0 rounded px-2.5 py-0.5 text-[16px] font-extrabold text-slate-950"
            style={{ backgroundColor: beat.accent_color }}
          >
            ↵ ENTER
          </span>
        )}
      </div>

      {/* Stagger-revealed provider capability grid */}
      <div className="relative z-10 grid grid-cols-2 gap-3.5">
        {beat.screen.lines.slice(0, 4).map((line, idx) => {
          const rowStart = idx * 0.14;
          const localAlpha = executed
            ? Math.min(1, Math.max(0, (execElapsed - rowStart) / 0.16))
            : 0.08;
          const color = toneColorForSurface(line.tone, theme.isLightSurface);
          return (
            <div
              key={line.label}
              className="rounded-xl border px-4 py-3.5"
              style={{
                opacity: localAlpha,
                transform: `translateY(${(1 - localAlpha) * 10}px)`,
                borderColor:
                  executed && idx === activeTileIdx
                    ? beat.accent_color
                    : executed
                      ? `${color}44`
                      : theme.surfaceBorderHex,
                backgroundColor: theme.isLightSurface
                  ? "rgba(15, 23, 42, 0.04)"
                  : "rgba(15, 23, 42, 0.88)",
              }}
            >
              <div className="font-mono text-[20px] font-extrabold" style={{ color }}>
                {line.label}
              </div>
              <div
                className="mt-1 truncate text-[19px] font-medium"
                style={{ color: theme.isLightSurface ? theme.textPrimaryHex : "#CBD5E1" }}
              >
                {line.detail}
              </div>
            </div>
          );
        })}
      </div>

      {/* Continuous bottom scanline bar prevents Beat 1 mid-beat freeze */}
      <div
        className="relative z-10 mt-5 h-2 w-full overflow-hidden rounded-full"
        style={{
          backgroundColor: theme.isLightSurface ? "rgba(15, 23, 42, 0.08)" : "rgba(255, 255, 255, 0.08)",
        }}
      >
        <div
          className="h-full rounded-full"
          style={{
            width: `${continuousProgressPct}%`,
            backgroundColor: beat.accent_color,
          }}
        />
      </div>
      </div>
    </div>
  );
};
