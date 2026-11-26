import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { Beat } from "../../schema/timeline";
import {
  contrastInkOn,
  resolveCardChrome,
  resolveStyleTheme,
  type ResolvedStyleTheme,
} from "./styleTheme";

type NotificationCardProps = {
  beat: Beat;
  theme?: ResolvedStyleTheme;
};

/**
 * Multi-skin Callout / Notification Banner inside the lower Instagram safe zone.
 * Renders distinct visual treatments across themes:
 * notification_pill | editorial_footnote | brutalist_sticker | glass_chip | stat_badge
 */
export const NotificationCard: React.FC<NotificationCardProps> = ({
  beat,
  theme: propTheme,
}) => {
  const theme = propTheme ?? resolveStyleTheme(null);
  if (theme.calloutSkin === "none" || beat.show_callout === false) {
    return null;
  }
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
  const badgeText = contrastInkOn(beat.accent_color);

  if (theme.calloutSkin === "editorial_footnote") {
    return (
      <div
        data-safe-zone-check="true"
        data-notification-card="true"
        data-sibling-group="notification-card"
        className="flex w-full items-center justify-between gap-4 border-t-2 pt-3 pb-1"
        style={{
          opacity,
          transform: `translateY(${translateY}px)`,
          borderColor: theme.surfaceBorderHex,
        }}
      >
        <div data-sibling-item="true" className="min-w-0 flex-1">
          <div
            data-overflow-check="true"
            className="truncate font-mono text-[15px] font-extrabold tracking-wider uppercase"
            style={{ color: beat.accent_color }}
          >
            NOTE // {title}
          </div>
          <div
            data-overflow-check="true"
            className="mt-0.5 truncate text-[19px] font-medium"
            style={{ fontFamily: theme.headingFontFamily, color: theme.textPrimaryHex }}
          >
            {body}
          </div>
        </div>
        {beat.screen.metric_value && (
          <div
            data-sibling-item="true"
            className="shrink-0 rounded-sm px-3.5 py-1.5 font-mono text-[17px] font-bold"
            style={{
              backgroundColor: beat.accent_color,
              color: badgeText,
            }}
          >
            {beat.screen.metric_value}
          </div>
        )}
      </div>
    );
  }

  if (theme.calloutSkin === "stat_badge") {
    return (
      <div
        data-safe-zone-check="true"
        data-notification-card="true"
        data-sibling-group="notification-card"
        className="flex w-full items-center justify-between gap-4 rounded-xl px-5 py-3.5"
        style={{
          ...resolveCardChrome(theme, beat.accent_color),
          opacity,
          transform: `translateY(${translateY}px)`,
        }}
      >
        <div data-sibling-item="true" className="min-w-0 flex-1">
          <div
            data-overflow-check="true"
            className="truncate font-mono text-[14px] font-bold tracking-wider uppercase"
            style={{ color: beat.accent_color }}
          >
            {title}
          </div>
          <div
            data-overflow-check="true"
            className="truncate text-[18px] font-semibold"
            style={{ color: theme.textPrimaryHex }}
          >
            {body}
          </div>
        </div>
        {beat.screen.metric_value && (
          <div
            data-sibling-item="true"
            className="shrink-0 rounded-lg px-4 py-1.5 text-[22px] font-black tracking-tight"
            style={{
              backgroundColor: `${beat.accent_color}1A`,
              color: theme.isLightSurface ? theme.textPrimaryHex : beat.accent_color,
              border: `1px solid ${beat.accent_color}55`,
            }}
          >
            {beat.screen.metric_value}
          </div>
        )}
      </div>
    );
  }

  const cardChrome = resolveCardChrome(theme, beat.accent_color);
  const isBrutalist = theme.calloutSkin === "brutalist_sticker";
  const radiusClass = isBrutalist ? "rounded-none" : theme.calloutSkin === "glass_chip" ? "rounded-2xl" : "rounded-lg";

  return (
    <div
      data-safe-zone-check="true"
      data-notification-card="true"
      data-sibling-group="notification-card"
      className={`flex w-full items-center justify-between gap-4 px-5 py-4 ${radiusClass}`}
      style={{
        ...cardChrome,
        opacity,
        transform: `translateY(${translateY}px)`,
      }}
    >
      <div
        data-sibling-item="true"
        className={`flex h-11 w-11 shrink-0 items-center justify-center ${isBrutalist ? "rounded-none" : "rounded-md"}`}
        style={{
          backgroundColor: isBrutalist ? beat.accent_color : `${beat.accent_color}22`,
          border: `${theme.cardBorderPx}px solid ${isBrutalist ? theme.surfaceBorderHex : `${beat.accent_color}66`}`,
        }}
      >
        <svg
          width="22"
          height="22"
          viewBox="0 0 24 24"
          fill="none"
          stroke={isBrutalist ? badgeText : theme.isLightSurface ? theme.textPrimaryHex : beat.accent_color}
          strokeWidth="2.3"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <polyline points="4 17 10 11 4 5" />
          <line x1="12" y1="19" x2="20" y2="19" />
        </svg>
      </div>

      <div data-sibling-item="true" className="min-w-0 flex-1">
        <div
          data-overflow-check="true"
          className="truncate text-[20px] font-bold"
          style={{ color: theme.textPrimaryHex }}
        >
          {title}
        </div>
        <div
          data-overflow-check="true"
          className="truncate font-mono text-[16px]"
          style={{ color: theme.textMutedHex }}
        >
          {body}
        </div>
      </div>

      {beat.screen.metric_value && (
        <div
          data-sibling-item="true"
          className={`shrink-0 px-3.5 py-1.5 font-mono text-[19px] font-bold ${isBrutalist ? "rounded-none" : "rounded-md"}`}
          style={{
            color: theme.isLightSurface || isBrutalist ? badgeText : beat.accent_color,
            backgroundColor: theme.isLightSurface || isBrutalist ? beat.accent_color : `${beat.accent_color}1A`,
            border: `${theme.cardBorderPx}px solid ${isBrutalist ? theme.surfaceBorderHex : `${beat.accent_color}55`}`,
          }}
        >
          {beat.screen.metric_value}
        </div>
      )}
    </div>
  );
};
