import React from "react";
import { interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import type { Beat } from "../../schema/timeline";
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
 * Deals cards one-by-one onto canvas synced to WhisperX word micro-cues (`card_deal`).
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

  return (
    <div
      data-stage-roi="true"
      className="flex h-[1120px] w-full flex-col justify-between gap-4 overflow-hidden px-4 py-2"
    >
      <div
        className="flex h-full w-full flex-col justify-between gap-4"
        style={{
          transform: `translate(${ambient.driftX}px, ${ambient.driftY}px) scale(${ambient.pushScale})`,
        }}
      >
      {/* Stack Header Context Pill */}
      <div className="flex items-center justify-between px-2">
        <div
          className="rounded-lg px-3.5 py-1.5 font-mono text-[16px] font-black tracking-wider uppercase"
          style={{
            backgroundColor: beat.accent_color,
            color: badgeInk,
          }}
        >
          {beat.screen.metric_label ?? beat.screen.window_title}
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

      {/* Tactile Depth-Layered Deck */}
      <div className="relative flex flex-1 flex-col justify-between gap-5">
        {cards.map((card, idx) => {
          const itemSpring = getCueItemSpring(frame, fps, beat.start_ms, cues, idx, 0.35);
          const toneColor = toneColorForSurface(card.tone, theme.isLightSurface);
          const isTop = idx === activeIndex;
          const tiltDeg = idx % 2 === 0 ? -0.9 : 0.9;
          const enterY = idx === 0 && currentMs <= beat.start_ms + 80
            ? 0
            : interpolate(itemSpring, [0, 1], [68, 0]);
          const cardScale = isTop
            ? interpolate(itemSpring, [0, 1], [0.96, 1.008])
            : 0.985;

          return (
            <div
              key={`${card.label}-${idx}`}
              className="relative flex flex-1 flex-col justify-between rounded-3xl p-7"
              style={{
                ...resolveCardChrome(theme, toneColor),
                borderColor: isTop ? toneColor : theme.surfaceBorderHex,
                borderWidth: `${isTop ? Math.max(2, theme.cardBorderPx + 1) : theme.cardBorderPx}px`,
                opacity: idx === 0 ? 1 : interpolate(itemSpring, [0, 1], [0.22, isTop ? 1 : 0.88]),
                transform: `translateY(${enterY}px) rotate(${isTop ? 0 : tiltDeg}deg) scale(${cardScale})`,
                zIndex: isTop ? 20 : 10 + idx,
              }}
            >
              <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-3">
                  <span
                    className="flex h-11 w-11 items-center justify-center rounded-xl font-mono text-[18px] font-black"
                    style={{
                      backgroundColor: `${toneColor}22`,
                      color: toneColor,
                    }}
                  >
                    0{idx + 1}
                  </span>
                  <span
                    className="font-mono text-[17px] font-black tracking-wider uppercase"
                    style={{ color: toneColor }}
                  >
                    {card.label}
                  </span>
                </div>
                <span
                  className="h-3.5 w-3.5 rounded-full"
                  style={{
                    backgroundColor: isTop ? toneColor : theme.surfaceBorderHex,
                    boxShadow: isTop ? `0 0 12px ${toneColor}` : undefined,
                  }}
                />
              </div>

              <div
                data-overflow-check="true"
                className="py-1.5 text-[32px] leading-[1.28] font-extrabold tracking-tight"
                style={{
                  fontFamily: theme.headingFontFamily,
                  color: theme.textPrimaryHex,
                }}
              >
                {card.detail}
              </div>

              <div className="flex items-center gap-3">
                <div className="h-2.5 flex-1 overflow-hidden rounded-full bg-black/10">
                  <div
                    className="h-full rounded-full"
                    style={{
                      width: `${isTop ? Math.round(60 + ambient.progress * 38) : 100}%`,
                      backgroundColor: toneColor,
                    }}
                  />
                </div>
              </div>
            </div>
          );
        })}
      </div>
      </div>
    </div>
  );
};
