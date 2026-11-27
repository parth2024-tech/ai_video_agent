import React from "react";
import { interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import type { Beat } from "../../schema/timeline";
import {
  cleanBadgeLabel,
  cleanStageEyebrow,
  DomainVectorGlyph,
  InteractiveToggleSwitch,
  pickDomainGlyphKind,
} from "./DomainVisuals";
import {
  computeAmbientMotion,
  getActiveCueTargetIndex,
  getCueItemSpring,
  resolveBeatCues,
} from "./microCuePhysics";
import {
  contrastInkOn,
  resolveCardChrome,
  resolveStyleTheme,
  toneColorForSurface,
  type ResolvedStyleTheme,
} from "./styleTheme";

type CardStackStageProps = {
  beat: Beat;
  beatElapsedSec: number;
  beatDurationSec?: number;
  theme?: ResolvedStyleTheme;
};

/**
 * CardStackStage: Physical depth-layered tactile cards filling vertical frame (~62% height).
 * Dedicated top header zone (>=48px clearance + sibling guard) guarantees dealt cards never collide
 * with the top badge. Replaces progress bars with vector icons and spring OFF->ON switches.
 */
export const CardStackStage: React.FC<CardStackStageProps> = ({
  beat,
  beatElapsedSec,
  beatDurationSec = 4.0,
  theme: propTheme,
}) => {
  const theme = propTheme ?? resolveStyleTheme(null);
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const currentMs = (frame / fps) * 1000;

  const ambient = computeAmbientMotion(beatElapsedSec, beatDurationSec);
  const cues = resolveBeatCues(beat);
  const cards = beat.screen.lines.slice(0, 3);
  const { activeIndex } = getActiveCueTargetIndex(
    cues,
    currentMs,
    Math.max(1, cards.length),
  );

  const badgeInk = contrastInkOn(beat.accent_color);
  const headerTag = cleanStageEyebrow(beat.eyebrow, beat.screen.subtitle ?? "Key Steps");

  return (
    <div
      data-stage-roi="true"
      className="flex h-[1120px] w-full flex-col justify-between overflow-hidden px-4 py-2"
    >
      <div
        data-sibling-group="card-stack-root"
        className="flex h-full w-full flex-col justify-between gap-6"
        style={{
          transform: `translate(${ambient.driftX}px, ${ambient.driftY}px)`,
        }}
      >
        {/* Dedicated Non-Overlapping Header Zone (>=48px clearance above cards) */}
        <div
          data-sibling-item="true"
          className="z-30 flex min-h-[56px] shrink-0 items-center justify-between border-b pb-3"
          style={{ borderColor: theme.surfaceBorderHex }}
        >
          <div
            className="rounded-lg px-4 py-2 font-mono text-[16px] font-black tracking-wider uppercase"
            style={{
              backgroundColor: beat.accent_color,
              color: badgeInk,
            }}
          >
            {headerTag}
          </div>
          {beat.screen.metric_value && (
            <div
              className="font-mono text-[22px] font-black"
              style={{ color: theme.textPrimaryHex }}
            >
              {beat.screen.metric_value}
            </div>
          )}
        </div>

        {/* Tactile Depth-Layered Deck (strictly contained below header) */}
        <div
          data-sibling-item="true"
          className="relative flex flex-1 flex-col justify-between gap-5 overflow-hidden pt-1"
        >
          {cards.map((card, idx) => {
            const itemSpring = getCueItemSpring(frame, fps, beat.start_ms, cues, idx, 0.35);
            const toneColor = toneColorForSurface(card.tone, theme.isLightSurface);
            const isTop = idx === activeIndex;
            const tiltDeg = idx % 2 === 0 ? -0.6 : 0.6;
            const enterY =
              idx === 0 && currentMs <= beat.start_ms + 80
                ? 0
                : interpolate(itemSpring, [0, 1], [28, 0]);
            const cardScale = isTop
              ? interpolate(itemSpring, [0, 1], [0.97, 1.0])
              : 0.985;
            const glyph = pickDomainGlyphKind(`${card.label} ${card.detail}`);
            const cardTag = cleanBadgeLabel(card.label, ["Key Step", "Checklist", "Action"][idx % 3]);
            const cueTriggerMs =
              cues[idx]?.cue_ms ??
              beat.start_ms + Math.round((beat.end_ms - beat.start_ms) * (0.22 + idx * 0.25));

            return (
              <div
                key={`${card.label}-${idx}`}
                className="relative flex flex-1 flex-col justify-between overflow-hidden rounded-3xl p-6"
                style={{
                  ...resolveCardChrome(theme, toneColor),
                  borderColor: isTop ? toneColor : theme.surfaceBorderHex,
                  borderWidth: `${isTop ? Math.max(2, theme.cardBorderPx + 1) : theme.cardBorderPx}px`,
                  opacity:
                    idx === 0
                      ? 1
                      : interpolate(itemSpring, [0, 1], [0.28, isTop ? 1 : 0.88]),
                  transform: `translateY(${enterY}px) rotate(${isTop ? 0 : tiltDeg}deg) scale(${cardScale})`,
                  zIndex: isTop ? 20 : 10 + idx,
                }}
              >
                {/* Faint 64px vector watermark anchor */}
                <div className="pointer-events-none absolute right-5 bottom-4 opacity-12">
                  <DomainVectorGlyph kind={glyph} size={76} color={toneColor} strokeWidth={1.8} />
                </div>

                <div className="relative z-10 flex items-center justify-between gap-3">
                  <div className="flex items-center gap-3">
                    <span
                      className="flex h-11 w-11 items-center justify-center rounded-xl"
                      style={{ backgroundColor: `${toneColor}20` }}
                    >
                      <DomainVectorGlyph kind={glyph} size={24} color={toneColor} />
                    </span>
                    <span
                      className="font-mono text-[16px] font-black tracking-wider uppercase"
                      style={{ color: toneColor }}
                    >
                      {cardTag}
                    </span>
                  </div>
                  <InteractiveToggleSwitch
                    cueMs={cueTriggerMs}
                    accentColor={toneColor}
                    mutedBg={theme.surfaceBorderHex}
                    label={currentMs >= cueTriggerMs ? "Ready" : "Pending"}
                    textColor={isTop ? toneColor : theme.textMutedHex}
                  />
                </div>

                <div
                  data-overflow-check="true"
                  className="relative z-10 py-1.5 text-[30px] leading-[1.24] font-extrabold tracking-tight"
                  style={{
                    fontFamily: theme.headingFontFamily,
                    color: theme.textPrimaryHex,
                  }}
                >
                  {card.detail}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
};
