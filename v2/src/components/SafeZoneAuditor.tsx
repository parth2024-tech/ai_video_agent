import React, { useEffect } from "react";
import { useCurrentFrame, useCurrentScale } from "remotion";
import type { SafeZone } from "../../schema/timeline";

type SafeZoneAuditorProps = {
  enabled: boolean;
  safeZone: SafeZone;
  beatId: number;
};

export type AuditViolation = {
  kind: "overflow" | "safe_zone" | "sibling_overlap";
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
  checkedSiblingPairs: number;
  captionBoxes: CaptionBoxTelemetry[];
  notificationRect: RectBox | null;
  stageRoiRect: RectBox | null;
  violations: AuditViolation[];
};

function boxesOverlap(a: RectBox, b: RectBox, tolerancePx = 0.5): boolean {
  return !(
    a.right <= b.left + tolerancePx ||
    a.left >= b.right - tolerancePx ||
    a.bottom <= b.top + tolerancePx ||
    a.top >= b.bottom - tolerancePx
  );
}

/**
 * Closed-loop DOM overflow, safe-zone, and sibling bounding-box intersection critic.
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
    const toBox = (el: HTMLElement): RectBox => {
      const rect = el.getBoundingClientRect();
      return {
        left: (rect.left - rootRect.left) / scale,
        top: (rect.top - rootRect.top) / scale,
        right: (rect.right - rootRect.left) / scale,
        bottom: (rect.bottom - rootRect.top) / scale,
      };
    };

    for (const el of safeZoneNodes) {
      const box = toBox(el);
      if (
        box.left < safeZone.left - 1 ||
        box.right > safeZone.right + 1 ||
        box.top < safeZone.top - 1 ||
        box.bottom > safeZone.bottom + 1
      ) {
        violations.push({
          kind: "safe_zone",
          beatId,
          frame,
          text: (el.innerText || "").slice(0, 60),
          detail: `rect=[${Math.round(box.left)},${Math.round(box.top)},${Math.round(box.right)},${Math.round(box.bottom)}] outside safe_zone=[${safeZone.left},${safeZone.top},${safeZone.right},${safeZone.bottom}]`,
        });
      }
    }

    // Sibling bounding-box intersection check (prevents badge vs subtitle collisions)
    let checkedSiblingPairs = 0;
    const siblingGroups = Array.from(
      document.querySelectorAll<HTMLElement>("[data-sibling-group]"),
    );
    for (const group of siblingGroups) {
      const groupName = group.getAttribute("data-sibling-group") || "group";
      const items = Array.from(group.children).filter(
        (child): child is HTMLElement =>
          child instanceof HTMLElement && child.getAttribute("data-sibling-item") === "true",
      );
      for (let i = 0; i < items.length; i++) {
        for (let j = i + 1; j < items.length; j++) {
          checkedSiblingPairs++;
          const a = toBox(items[i]);
          const b = toBox(items[j]);
          if (boxesOverlap(a, b)) {
            violations.push({
              kind: "sibling_overlap",
              beatId,
              frame,
              text: `${groupName}[${i},${j}]`,
              detail: `Sibling intersection: [${Math.round(a.left)},${Math.round(a.top)},${Math.round(a.right)},${Math.round(a.bottom)}] vs [${Math.round(b.left)},${Math.round(b.top)},${Math.round(b.right)},${Math.round(b.bottom)}]`,
            });
          }
        }
      }
    }

    const captionBoxes: CaptionBoxTelemetry[] = Array.from(
      document.querySelectorAll<HTMLElement>('[data-caption-box="true"]'),
    ).map((el) => {
      const box = toBox(el);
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
        ...box,
        text: (el.innerText || "").trim(),
        opacity: Number.isFinite(opacity) ? opacity : 1,
        activeColors: Array.from(activeColorSet),
        inactiveColors: Array.from(inactiveColorSet),
      };
    });

    const cardEl = document.querySelector<HTMLElement>('[data-notification-card="true"]');
    const notificationRect: RectBox | null = cardEl
      ? (() => {
          const opacity = parseFloat(window.getComputedStyle(cardEl).opacity || "1");
          if (opacity <= 0.05) return null;
          return toBox(cardEl);
        })()
      : null;

    const stageEl = document.querySelector<HTMLElement>('[data-stage-roi="true"]');
    const stageRoiRect: RectBox | null = stageEl ? toBox(stageEl) : null;

    const report: AuditReport = {
      beatId,
      frame,
      checkedOverflowNodes: overflowNodes.length,
      checkedSafeZoneNodes: safeZoneNodes.length,
      checkedSiblingPairs,
      captionBoxes,
      notificationRect,
      stageRoiRect,
      violations,
    };

    console.log(`__SAFEZONE_AUDIT__:${JSON.stringify(report)}`);
  }, [enabled, safeZone, beatId, frame, scale]);

  return null;
};
