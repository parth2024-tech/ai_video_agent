import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { Beat } from "../../schema/timeline";

type FlowDiagramShotProps = {
  beat: Beat;
  beatElapsedSec: number;
};

/**
 * Non-laptop Shot Primitive 2: Animated 3-node cloud-to-cloud streaming architecture diagram.
 * Visualizes Beat 2's server-side Drive -> S3 direct stream with live packet pulses and 0 KB local SSD.
 */
export const FlowDiagramShot: React.FC<FlowDiagramShotProps> = ({
  beat,
  beatElapsedSec,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const beatStartFrame = Math.round((beat.start_ms / 1000) * fps);
  const localFrame = Math.max(0, frame - beatStartFrame);

  const enterSpring = spring({
    frame: localFrame,
    fps,
    config: { damping: 18, stiffness: 165 },
  });
  const opacity = interpolate(enterSpring, [0, 1], [0, 1]);
  const translateY = interpolate(enterSpring, [0, 1], [16, 0]);

  const progressPct = Math.min(
    beat.screen.progress_pct ?? 94,
    Math.round(Math.min(1, beatElapsedSec / 2.2) * (beat.screen.progress_pct ?? 94)),
  );

  return (
    <div
      data-stage-roi="true"
      className="relative flex w-full flex-col gap-5 rounded-2xl border p-6"
      style={{
        opacity,
        transform: `translateY(${translateY}px)`,
        borderColor: `${beat.accent_color}44`,
        backgroundColor: "rgba(11, 16, 26, 0.92)",
        boxShadow: `0 24px 80px -20px ${beat.accent_color}28`,
      }}
    >
      {/* Header bar */}
      <div className="flex items-center justify-between gap-4">
        <div className="font-mono text-[18px] font-semibold text-slate-300">
          {beat.screen.command}
        </div>
        <div
          className="shrink-0 rounded-md px-3 py-1 font-mono text-[18px] font-bold"
          style={{
            color: beat.accent_color,
            backgroundColor: `${beat.accent_color}1A`,
            border: `1px solid ${beat.accent_color}55`,
          }}
        >
          {beat.screen.metric_value ?? "846.5 MB/s"}
        </div>
      </div>

      {/* 3-Node Cloud-to-Cloud Pipe */}
      <div className="flex items-center justify-between gap-3">
        {/* Source Cloud Node */}
        <div className="flex w-[245px] flex-col rounded-xl border border-amber-400/40 bg-amber-400/10 p-4">
          <div className="mb-1 flex items-center gap-2 font-mono text-[18px] font-extrabold text-amber-300">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2">
              <path d="M18 10h-1.26A8 8 0 1 0 9 20h9a5 5 0 0 0 0-10z" />
            </svg>
            SOURCE: gdrive:
          </div>
          <div className="font-mono text-[16px] text-slate-200">production-assets</div>
          <div className="mt-1 font-mono text-[15px] text-amber-200/80">48.2 GB • EU-WEST</div>
        </div>

        {/* Animated Packet Stream Pipe */}
        <div className="relative flex flex-1 flex-col items-center">
          <div className="mb-2 font-mono text-[14px] font-bold tracking-wider text-emerald-300 uppercase">
            0 KB Local SSD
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
          <div className="mt-1 font-mono text-[14px] text-slate-400">--transfers 32</div>
        </div>

        {/* Target Cloud Node */}
        <div className="flex w-[245px] flex-col rounded-xl border border-sky-400/40 bg-sky-400/10 p-4">
          <div className="mb-1 flex items-center gap-2 font-mono text-[18px] font-extrabold text-sky-300">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2">
              <rect x="2" y="3" width="20" height="8" rx="2" />
              <rect x="2" y="13" width="20" height="8" rx="2" />
            </svg>
            TARGET: s3:
          </div>
          <div className="font-mono text-[16px] text-slate-200">dr-cold-mirror</div>
          <div className="mt-1 font-mono text-[15px] text-sky-200/80">us-east-1 • Direct</div>
        </div>
      </div>

      {/* Live Progress + Integrity Strip */}
      <div className="flex flex-col gap-2.5">
        <div className="flex items-center justify-between font-mono text-[17px]">
          <span className="text-slate-300">1,420 / 1,420 MD5 Hashes Matched</span>
          <span style={{ color: beat.accent_color }} className="font-bold">
            {progressPct}%
          </span>
        </div>
        <div className="h-3 w-full overflow-hidden rounded-full bg-slate-900">
          <div
            className="h-full rounded-full"
            style={{
              width: `${Math.max(4, progressPct)}%`,
              backgroundColor: beat.accent_color,
            }}
          />
        </div>
      </div>
    </div>
  );
};
