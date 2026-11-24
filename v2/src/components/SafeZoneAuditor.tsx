import React, { useEffect } from "react";
import { useCurrentFrame, useCurrentScale } from "remotion";
import type { SafeZone } from "../../schema/timeline";

type SafeZoneAuditorProps = {
  enabled: boolean;
  safeZone: SafeZone;
  beatId: number;
};

export type AuditViolation = {
  kind: "overflow" | "safe_zone";
  beatId: number;
  frame: number;
  text: string;
  detail: string;
};

export type RectBox = {
  left: number;
  top: number;
  right: number;
  bottom: number;
};

export type CaptionBoxTelemetry = RectBox & {
  text: string;
  opacity: number;
  activeColors: string[];
  inactiveColors: string[];
};

export type AuditReport = {
  beatId: number;
  frame: number;
  checkedOverflowNodes: number;
  checkedSafeZoneNodes: number;
  captionBoxes: CaptionBoxTelemetry[];
  notificationRect: RectBox | null;
  violations: AuditViolation[];
};

/**
 * Closed-loop DOM overflow and Instagram Reels safe-zone critic.
 * Active only during pre-render validation passes.
 */
export const SafeZoneAuditor: React.FC<SafeZoneAuditorProps> = ({
  enabled,
  safeZone,
  beatId,
}) => {
  const frame = useCurrentFrame();
  const scale = useCurrentScale();

  useEffect(() => {
    if (!enabled) return;

    const violations: AuditViolation[] = [];
    const overflowNodes = Array.from(
      document.querySelectorAll<HTMLElement>('[data-overflow-check="true"]'),
    );
    const safeZoneNodes = Array.from(
      document.querySelectorAll<HTMLElement>('[data-safe-zone-check="true"]'),
    );

    for (const el of overflowNodes) {
      const sw = el.scrollWidth;
      const cw = el.clientWidth;
      const sh = el.scrollHeight;
      const ch = el.clientHeight;
      if (sw > cw + 1 || sh > ch + 1) {
        violations.push({
          kind: "overflow",
          beatId,
          frame,
          text: (el.innerText || "").slice(0, 60),
          detail: `scroll(${sw}x${sh}) > client(${cw}x${ch})`,
        });
      }
    }

    const rootEl = document.querySelector<HTMLElement>('[data-composition-root="true"]');
    const rootRect = rootEl ? rootEl.getBoundingClientRect() : { left: 0, top: 0 };

    for (const el of safeZoneNodes) {
      const rect = el.getBoundingClientRect();
      const left = (rect.left - rootRect.left) / scale;
      const right = (rect.right - rootRect.left) / scale;
      const top = (rect.top - rootRect.top) / scale;
      const bottom = (rect.bottom - rootRect.top) / scale;

      if (
        left < safeZone.left - 1 ||
        right > safeZone.right + 1 ||
        top < safeZone.top - 1 ||
        bottom > safeZone.bottom + 1
      ) {
        violations.push({
          kind: "safe_zone",
          beatId,
          frame,
          text: (el.innerText || "").slice(0, 60),
          detail: `rect=[${Math.round(left)},${Math.round(top)},${Math.round(right)},${Math.round(bottom)}] outside safe_zone=[${safeZone.left},${safeZone.top},${safeZone.right},${safeZone.bottom}]`,
        });
      }
    }

    const captionBoxes: CaptionBoxTelemetry[] = Array.from(
      document.querySelectorAll<HTMLElement>('[data-caption-box="true"]'),
    ).map((el) => {
      const rect = el.getBoundingClientRect();
      const style = window.getComputedStyle(el);
      const opacity = parseFloat(style.opacity || "1");
      const activeColorSet = new Set<string>();
      const inactiveColorSet = new Set<string>();
      for (const span of Array.from(el.querySelectorAll<HTMLElement>("h1 span"))) {
        if ((span.textContent || "").trim().length === 0) continue;
        const color = window.getComputedStyle(span).color;
        if (span.getAttribute("data-word-state") === "inactive") {
          inactiveColorSet.add(color);
        } else if (span.getAttribute("data-word-state") === "active") {
          activeColorSet.add(color);
        }
      }
      return {
        left: (rect.left - rootRect.left) / scale,
        top: (rect.top - rootRect.top) / scale,
        right: (rect.right - rootRect.left) / scale,
        bottom: (rect.bottom - rootRect.top) / scale,
        text: (el.innerText || "").trim(),
        opacity: Number.isFinite(opacity) ? opacity : 1,
        activeColors: Array.from(activeColorSet),
        inactiveColors: Array.from(inactiveColorSet),
      };
    });

    const cardEl = document.querySelector<HTMLElement>('[data-notification-card="true"]');
    const notificationRect: RectBox | null = cardEl
      ? (() => {
          const rect = cardEl.getBoundingClientRect();
          const opacity = parseFloat(window.getComputedStyle(cardEl).opacity || "1");
          if (opacity <= 0.05) return null;
          return {
            left: (rect.left - rootRect.left) / scale,
            top: (rect.top - rootRect.top) / scale,
            right: (rect.right - rootRect.left) / scale,
            bottom: (rect.bottom - rootRect.top) / scale,
          };
        })()
      : null;

    const report: AuditReport = {
      beatId,
      frame,
      checkedOverflowNodes: overflowNodes.length,
      checkedSafeZoneNodes: safeZoneNodes.length,
      captionBoxes,
      notificationRect,
      violations,
    };

    console.log(`__SAFEZONE_AUDIT__:${JSON.stringify(report)}`);
  }, [enabled, safeZone, beatId, frame, scale]);

  return null;
};
