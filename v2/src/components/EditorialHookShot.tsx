import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { Beat } from "../../schema/timeline";

type EditorialHookShotProps = {
  beat: Beat;
  beatElapsedSec: number;
};

const TONE_HEX: Record<string, string> = {
  cyan: "#38BDF8",
  emerald: "#34D399",
  amber: "#FBBF24",
  rose: "#FB7185",
  slate: "#94A3B8",
};

/**
 * Non-laptop Shot Primitive 1: Full-screen kinetic editorial CLI hook.
 * Breaks "6 laptop slides" monotony by opening Beat 1 with bold Swiss-grid terminal telemetry.
 */
export const EditorialHookShot: React.FC<EditorialHookShotProps> = ({
  beat,
  beatElapsedSec,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const beatStartFrame = Math.round((beat.start_ms / 1000) * fps);
  const localFrame = Math.max(0, frame - beatStartFrame);

  const cardSpring = spring({
    frame: localFrame,
    fps,
    config: { damping: 18, stiffness: 170 },
  });
  const scale = interpolate(cardSpring, [0, 1], [0.95, 1]);
  const opacity = interpolate(cardSpring, [0, 1], [0, 1]);

  const cmd = beat.screen.command;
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
      className="relative flex w-full flex-col justify-center overflow-hidden rounded-2xl border p-7"
      style={{
        opacity,
        transform: `scale(${scale})`,
        borderColor: `${beat.accent_color}44`,
        backgroundColor: "rgba(11, 16, 26, 0.94)",
        boxShadow: `0 24px 80px -20px ${beat.accent_color}30`,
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
      <div className="relative z-10 mb-5 flex items-center justify-between gap-4 border-b border-slate-800 pb-4">
        <div className="flex items-center gap-2.5">
          <span className="h-3 w-3 rounded-full bg-[#FF5F56]" />
          <span className="h-3 w-3 rounded-full bg-[#FFBD2E]" />
          <span className="h-3 w-3 rounded-full bg-[#27C93F]" />
          <span className="ml-2 font-mono text-[18px] font-semibold text-slate-300">
            {beat.screen.window_title}
          </span>
        </div>
        {beat.screen.metric_value && (
          <div
            className="rounded-md px-3 py-1 font-mono text-[18px] font-bold"
            style={{
              color: beat.accent_color,
              backgroundColor: `${beat.accent_color}1A`,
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
          borderColor: enterFlash ? beat.accent_color : "rgba(56,189,248,0.28)",
          backgroundColor: enterFlash ? `${beat.accent_color}1F` : "#070B12",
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
          const color = TONE_HEX[line.tone] ?? "#94A3B8";
          return (
            <div
              key={line.label}
              className="rounded-xl border px-4 py-3.5"
              style={{
                opacity: localAlpha,
                transform: `translateY(${(1 - localAlpha) * 10}px)`,
                borderColor: executed ? `${color}44` : "rgba(51,65,85,0.4)",
                backgroundColor: "rgba(15, 23, 42, 0.88)",
              }}
            >
              <div className="font-mono text-[19px] font-extrabold" style={{ color }}>
                {line.label}
              </div>
              <div className="mt-1 truncate text-[17px] font-medium text-slate-300">
                {line.detail}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
