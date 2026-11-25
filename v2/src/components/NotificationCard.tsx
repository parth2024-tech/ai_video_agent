import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { Beat } from "../../schema/timeline";

type NotificationCardProps = {
  beat: Beat;
};

/**
 * Clean vector-icon macOS notification / telemetry card inside the lower Instagram safe zone.
 * Uses min-w-0 flex-1 + shrink-0 + explicit gap-4 so right-hand metric badges never collide with subtitle text.
 */
export const NotificationCard: React.FC<NotificationCardProps> = ({ beat }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const beatStartFrame = Math.round((beat.start_ms / 1000) * fps);
  const localFrame = Math.max(0, frame - beatStartFrame);

  const slideSpring = spring({
    frame: Math.max(0, localFrame - Math.round(fps * 0.85)),
    fps,
    config: { damping: 18, stiffness: 190 },
  });

  const translateY = interpolate(slideSpring, [0, 1], [10, 0]);
  const opacity = interpolate(slideSpring, [0, 1], [0, 1]);

  const title = beat.notification?.title ?? beat.screen.metric_label ?? "System Ready";
  const body =
    beat.notification?.body ??
    beat.screen.subtitle ??
    `${beat.screen.metric_value ?? "Active"} · Verified`;

  return (
    <div
      data-safe-zone-check="true"
      data-notification-card="true"
      data-sibling-group="notification-card"
      className="flex w-full items-center justify-between gap-4 rounded-lg border px-5 py-4 backdrop-blur-md"
      style={{
        opacity,
        transform: `translateY(${translateY}px)`,
        borderColor: `${beat.accent_color}55`,
        backgroundColor: "rgba(15, 23, 42, 0.90)",
      }}
    >
      {/* Crisp vector check/terminal SVG icon (never emoji) */}
      <div
        data-sibling-item="true"
        className="flex h-11 w-11 shrink-0 items-center justify-center rounded-md"
        style={{
          backgroundColor: `${beat.accent_color}20`,
          border: `1px solid ${beat.accent_color}66`,
        }}
      >
        <svg
          width="22"
          height="22"
          viewBox="0 0 24 24"
          fill="none"
          stroke={beat.accent_color}
          strokeWidth="2.2"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <polyline points="4 17 10 11 4 5" />
          <line x1="12" y1="19" x2="20" y2="19" />
        </svg>
      </div>

      {/* Text column with min-w-0 flex-1 so truncation kicks in cleanly before the badge */}
      <div data-sibling-item="true" className="min-w-0 flex-1">
        <div
          data-overflow-check="true"
          className="truncate text-[20px] font-bold text-slate-100"
        >
          {title}
        </div>
        <div
          data-overflow-check="true"
          className="truncate font-mono text-[16px] text-slate-300"
        >
          {body}
        </div>
      </div>

      {beat.screen.metric_value && (
        <div
          data-sibling-item="true"
          className="shrink-0 rounded-md px-3.5 py-1.5 font-mono text-[19px] font-bold"
          style={{
            color: beat.accent_color,
            backgroundColor: `${beat.accent_color}1A`,
            border: `1px solid ${beat.accent_color}44`,
          }}
        >
          {beat.screen.metric_value}
        </div>
      )}
    </div>
  );
};
