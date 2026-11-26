import React from "react";
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import type { Timeline } from "../../schema/timeline";
import { BentoMetricsShot } from "../components/BentoMetricsShot";
import { EditorialCardShot } from "../components/EditorialCardShot";
import { EditorialHookShot } from "../components/EditorialHookShot";
import { FlowDiagramShot } from "../components/FlowDiagramShot";
import { KineticCaptions } from "../components/KineticCaptions";
import { MacBookStage3D } from "../components/MacBookStage3D";
import { MobileDeviceStage } from "../components/MobileDeviceStage";
import { NotificationCard } from "../components/NotificationCard";
import { SafeZoneAuditor } from "../components/SafeZoneAuditor";
import { SplitCompareShot } from "../components/SplitCompareShot";
import { resolveStyleTheme } from "../components/styleTheme";
import { SkillMotion } from "../skills/SkillMotion";
import { parseEditingSkill, type EditingSkill } from "../skills/skillSchema";

const MaybeSkillMotion: React.FC<{
  skill: EditingSkill | null;
  triggerFrame: number;
  children: React.ReactNode;
}> = ({ skill, triggerFrame, children }) =>
  skill ? (
    <div className="flex h-full w-full items-center justify-center overflow-hidden">
      <SkillMotion skill={skill} triggerFrame={triggerFrame} stageMode>
        {children}
      </SkillMotion>
    </div>
  ) : (
    <>{children}</>
  );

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

  const beatStartFrame = Math.round((activeBeat.start_ms / 1000) * fps);
  const beatLocalFrame = Math.max(0, frame - beatStartFrame);
  const isFirstBeat = activeBeat.id === timeline.beats[0].id;

  const theme = React.useMemo(
    () => resolveStyleTheme(timeline.style),
    [timeline.style],
  );

  // Dynamic Transition Library matched cleanly to theme.transitionStyle
  const transitionSpring = isFirstBeat
    ? 1
    : spring({
        frame: beatLocalFrame,
        fps,
        durationInFrames: Math.max(5, Math.round(fps * 0.2)),
        config: { damping: 18, stiffness: 220 },
      });

  const stageOpacity = isFirstBeat ? 1 : interpolate(transitionSpring, [0, 1], [0.22, 1]);
  let stageTransform = `scale(${isFirstBeat ? 1 : interpolate(transitionSpring, [0, 1], [0.965, 1])})`;
  let stageClipPath: string | undefined;
  let stageFilter: string | undefined;

  if (!isFirstBeat) {
    if (theme.transitionStyle === "slide_wipe") {
      const dx = interpolate(transitionSpring, [0, 1], [54, 0]);
      stageTransform = `translateX(${dx.toFixed(2)}px)`;
    } else if (theme.transitionStyle === "radial_mask") {
      const pct = interpolate(transitionSpring, [0, 1], [28, 120]);
      stageClipPath = `circle(${pct.toFixed(1)}% at 50% 50%)`;
      stageTransform = "scale(1)";
    } else if (theme.transitionStyle === "cross_zoom_blur") {
      const sc = interpolate(transitionSpring, [0, 1], [1.055, 1]);
      const blur = interpolate(transitionSpring, [0, 1], [3.0, 0]);
      stageTransform = `scale(${sc.toFixed(4)})`;
      stageFilter = blur > 0.05 ? `blur(${blur.toFixed(2)}px)` : undefined;
    } else if (theme.transitionStyle === "card_shuffle") {
      const dy = interpolate(transitionSpring, [0, 1], [26, 0]);
      const deg = interpolate(transitionSpring, [0, 1], [-1.8, 0]);
      stageTransform = `translateY(${dy.toFixed(2)}px) rotate(${deg.toFixed(2)}deg)`;
    }
  }

  const { safe_zone } = timeline;
  const safeWidth = safe_zone.right - safe_zone.left;
  const safeHeight = safe_zone.bottom - safe_zone.top;

  const activeRawSkill =
    activeBeat.skill_id && timeline.skills ? timeline.skills[activeBeat.skill_id] : undefined;
  const activeSkill = React.useMemo<EditingSkill | null>(() => {
    if (!activeRawSkill) {
      return null;
    }
    try {
      return parseEditingSkill(activeRawSkill);
    } catch {
      return null;
    }
  }, [activeRawSkill]);

  const backdropGridCss =
    theme.backdropTexture === "subtle_grid" || theme.backdropTexture === "blueprint_grid"
      ? {
          backgroundImage: theme.isLightSurface
            ? "linear-gradient(to right, rgba(15,23,42,0.06) 1px, transparent 1px), linear-gradient(to bottom, rgba(15,23,42,0.06) 1px, transparent 1px)"
            : theme.backdropTexture === "blueprint_grid"
              ? "linear-gradient(to right, rgba(56,189,248,0.12) 1px, transparent 1px), linear-gradient(to bottom, rgba(56,189,248,0.12) 1px, transparent 1px)"
              : "linear-gradient(to right, rgba(148,163,184,0.08) 1px, transparent 1px), linear-gradient(to bottom, rgba(148,163,184,0.08) 1px, transparent 1px)",
          backgroundSize: "40px 40px",
        }
      : theme.backdropTexture === "dot_grid"
        ? {
            backgroundImage: theme.isLightSurface
              ? "radial-gradient(rgba(9, 11, 16, 0.16) 1.5px, transparent 1.5px)"
              : "radial-gradient(rgba(148, 163, 184, 0.22) 1.5px, transparent 1.5px)",
            backgroundSize: "26px 26px",
          }
        : theme.backdropTexture === "paper_grain"
          ? {
              backgroundImage:
                "radial-gradient(rgba(15,23,42,0.07) 1px, transparent 1px), radial-gradient(rgba(15,23,42,0.04) 1px, transparent 1px)",
              backgroundSize: "24px 24px",
              backgroundPosition: "0 0, 12px 12px",
            }
          : undefined;

  return (
    <AbsoluteFill
      data-composition-root="true"
      data-style-id={theme.styleId}
      style={{
        backgroundColor: theme.backgroundHex,
        color: theme.textPrimaryHex,
      }}
    >
      {/* Style-adaptive backdrop glow / mesh / editorial grid / dot matrix / paper grain */}
      {(theme.backdropTexture === "radial_glow" || theme.backdropTexture === "soft_mesh") && (
        <div
          className="pointer-events-none absolute inset-0"
          style={{
            background:
              theme.backdropTexture === "soft_mesh"
                ? `radial-gradient(circle at 22% 32%, ${activeBeat.accent_color}26 0%, transparent 55%), radial-gradient(circle at 82% 72%, rgba(16, 185, 129, 0.18) 0%, transparent 55%)`
                : `radial-gradient(circle at 50% 48%, ${activeBeat.accent_color}1A 0%, rgba(9, 11, 16, 0) 64%)`,
          }}
        />
      )}
      {backdropGridCss && (
        <div className="pointer-events-none absolute inset-0" style={backdropGridCss} />
      )}

      {/* Optional cinematic 21:9 letterbox framing for filmic styles */}
      {theme.letterboxBars && (
        <>
          <div className="pointer-events-none absolute inset-x-0 top-0 z-20 h-[72px] bg-black/95" />
          <div className="pointer-events-none absolute inset-x-0 bottom-0 z-20 h-[72px] bg-black/95" />
        </>
      )}

      {/* Full-canvas GPU 3D PBR Laptop Stage when shot_type === "laptop_3d" */}
      {activeBeat.shot_type === "laptop_3d" && (
        <AbsoluteFill
          style={{
            opacity: stageOpacity,
            transform: stageTransform,
            clipPath: stageClipPath,
            filter: stageFilter,
          }}
        >
          <MaybeSkillMotion skill={activeSkill} triggerFrame={beatStartFrame}>
            <MacBookStage3D
              beat={activeBeat}
              beatProgress={beatProgress}
              words={timeline.words}
              auditGeometry={auditSafeZone}
            />
          </MaybeSkillMotion>
        </AbsoluteFill>
      )}

      {/* Instagram Reels Safe-Zone Container (all critical DOM UI lives strictly inside) */}
      <div
        data-safe-zone-container="true"
        data-sibling-group="safe-zone-vertical"
        className="absolute flex flex-col justify-between gap-3"
        style={{
          left: safe_zone.left,
          top: safe_zone.top,
          width: safeWidth,
          height: safeHeight,
          outline: showSafeZoneDebug ? "2px dashed #22C55E" : "none",
        }}
      >
        {/* Top Kinetic Captions + Style-Adaptive Highlight */}
        <div data-sibling-item="true" className="pt-2">
          <KineticCaptions
            beat={activeBeat}
            words={timeline.words}
            showDebugCamera={showSafeZoneDebug}
            theme={theme}
          />
        </div>

        {/* Middle Stage Primitives */}
        {activeBeat.shot_type === "kinetic_hook" && (
          <div
            data-sibling-item="true"
            className="flex flex-1 items-center py-2"
            style={{ opacity: stageOpacity, transform: stageTransform, clipPath: stageClipPath, filter: stageFilter }}
          >
            <MaybeSkillMotion skill={activeSkill} triggerFrame={beatStartFrame}>
              <EditorialHookShot
                beat={activeBeat}
                beatElapsedSec={beatElapsedSec}
                theme={theme}
              />
            </MaybeSkillMotion>
          </div>
        )}
        {activeBeat.shot_type === "flow_diagram" && (
          <div
            data-sibling-item="true"
            className="flex flex-1 items-center py-2"
            style={{ opacity: stageOpacity, transform: stageTransform, clipPath: stageClipPath, filter: stageFilter }}
          >
            <MaybeSkillMotion skill={activeSkill} triggerFrame={beatStartFrame}>
              <FlowDiagramShot
                beat={activeBeat}
                beatElapsedSec={beatElapsedSec}
                theme={theme}
              />
            </MaybeSkillMotion>
          </div>
        )}
        {activeBeat.shot_type === "mobile_device" && (
          <div
            data-sibling-item="true"
            className="flex flex-1 items-center py-2"
            style={{ opacity: stageOpacity, transform: stageTransform, clipPath: stageClipPath, filter: stageFilter }}
          >
            <MaybeSkillMotion skill={activeSkill} triggerFrame={beatStartFrame}>
              <MobileDeviceStage
                beat={activeBeat}
                beatElapsedSec={beatElapsedSec}
                theme={theme}
              />
            </MaybeSkillMotion>
          </div>
        )}
        {activeBeat.shot_type === "editorial_card" && (
          <div
            data-sibling-item="true"
            className="flex flex-1 items-center py-2"
            style={{ opacity: stageOpacity, transform: stageTransform, clipPath: stageClipPath, filter: stageFilter }}
          >
            <MaybeSkillMotion skill={activeSkill} triggerFrame={beatStartFrame}>
              <EditorialCardShot
                beat={activeBeat}
                beatElapsedSec={beatElapsedSec}
                theme={theme}
              />
            </MaybeSkillMotion>
          </div>
        )}
        {activeBeat.shot_type === "bento_metrics" && (
          <div
            data-sibling-item="true"
            className="flex flex-1 items-center py-2"
            style={{ opacity: stageOpacity, transform: stageTransform, clipPath: stageClipPath, filter: stageFilter }}
          >
            <MaybeSkillMotion skill={activeSkill} triggerFrame={beatStartFrame}>
              <BentoMetricsShot
                beat={activeBeat}
                beatElapsedSec={beatElapsedSec}
                theme={theme}
              />
            </MaybeSkillMotion>
          </div>
        )}
        {activeBeat.shot_type === "split_compare" && (
          <div
            data-sibling-item="true"
            className="flex flex-1 items-center py-2"
            style={{ opacity: stageOpacity, transform: stageTransform, clipPath: stageClipPath, filter: stageFilter }}
          >
            <MaybeSkillMotion skill={activeSkill} triggerFrame={beatStartFrame}>
              <SplitCompareShot
                beat={activeBeat}
                beatElapsedSec={beatElapsedSec}
                theme={theme}
              />
            </MaybeSkillMotion>
          </div>
        )}

        {/* Bottom Telemetry / Notification Pill (kept strictly above y=1480 even at spring overshoot) */}
        <div data-sibling-item="true" className="pb-5">
          <NotificationCard beat={activeBeat} theme={theme} />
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
