import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import type { Timeline } from "../../schema/timeline";
import { EditorialHookShot } from "../components/EditorialHookShot";
import { FlowDiagramShot } from "../components/FlowDiagramShot";
import { KineticCaptions } from "../components/KineticCaptions";
import { MacBookStage3D } from "../components/MacBookStage3D";
import { NotificationCard } from "../components/NotificationCard";
import { SafeZoneAuditor } from "../components/SafeZoneAuditor";

export type TechReelV2Props = {
  timeline: Timeline;
  showSafeZoneDebug?: boolean;
  auditSafeZone?: boolean;
};

/**
 * Main v2 composition driven strictly by timeline.json.
 * Alternates across kinetic_hook, flow_diagram, and laptop_3d shot primitives.
 */
export const TechReelV2: React.FC<TechReelV2Props> = ({
  timeline,
  showSafeZoneDebug = false,
  auditSafeZone = false,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const currentMs = (frame / fps) * 1000;

  const activeBeat =
    timeline.beats.find(
      (b) => currentMs >= b.start_ms && currentMs < b.end_ms,
    ) ?? timeline.beats[timeline.beats.length - 1];

  const beatDurationMs = Math.max(1, activeBeat.end_ms - activeBeat.start_ms);
  const beatElapsedSec = Math.max(0, (currentMs - activeBeat.start_ms) / 1000);
  const beatProgress = Math.min(
    1,
    Math.max(0, (currentMs - activeBeat.start_ms) / beatDurationMs),
  );

  const { safe_zone } = timeline;
  const safeWidth = safe_zone.right - safe_zone.left;
  const safeHeight = safe_zone.bottom - safe_zone.top;

  return (
    <AbsoluteFill
      data-composition-root="true"
      className="bg-[#090B10] text-slate-50"
    >
      {/* Ambient studio radial backdrop */}
      <div
        className="pointer-events-none absolute inset-0"
        style={{
          background: `radial-gradient(circle at 50% 48%, ${activeBeat.accent_color}1A 0%, rgba(9, 11, 16, 0) 64%)`,
        }}
      />

      {/* Full-canvas GPU 3D PBR Laptop Stage when shot_type === "laptop_3d" */}
      {activeBeat.shot_type === "laptop_3d" && (
        <AbsoluteFill>
          <MacBookStage3D
            beat={activeBeat}
            beatProgress={beatProgress}
            words={timeline.words}
            auditGeometry={auditSafeZone}
          />
        </AbsoluteFill>
      )}

      {/* Instagram Reels Safe-Zone Container (all critical DOM UI lives strictly inside) */}
      <div
        data-safe-zone-container="true"
        data-sibling-group="safe-zone-vertical"
        className="absolute flex flex-col justify-between gap-4"
        style={{
          left: safe_zone.left,
          top: safe_zone.top,
          width: safeWidth,
          height: safeHeight,
          outline: showSafeZoneDebug ? "2px dashed #22C55E" : "none",
        }}
      >
        {/* Top Kinetic Captions + Figma Vector Box */}
        <div data-sibling-item="true" className="pt-2">
          <KineticCaptions
            beat={activeBeat}
            words={timeline.words}
            showDebugCamera={showSafeZoneDebug}
          />
        </div>

        {/* Middle Non-Laptop Shot Primitives (never collide with captions or notification card) */}
        {activeBeat.shot_type === "kinetic_hook" && (
          <div data-sibling-item="true" className="my-auto w-full">
            <EditorialHookShot beat={activeBeat} beatElapsedSec={beatElapsedSec} />
          </div>
        )}
        {activeBeat.shot_type === "flow_diagram" && (
          <div data-sibling-item="true" className="my-auto w-full">
            <FlowDiagramShot beat={activeBeat} beatElapsedSec={beatElapsedSec} />
          </div>
        )}

        {/* Bottom Telemetry / Notification Pill (kept strictly above y=1480 even at spring overshoot) */}
        <div data-sibling-item="true" className="pb-5">
          <NotificationCard beat={activeBeat} />
        </div>
      </div>

      <SafeZoneAuditor
        enabled={auditSafeZone}
        safeZone={safe_zone}
        beatId={activeBeat.id}
      />
    </AbsoluteFill>
  );
};
