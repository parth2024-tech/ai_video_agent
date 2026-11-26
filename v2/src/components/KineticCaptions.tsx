import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { Beat, WordTiming } from "../../schema/timeline";
import {
  contrastInkOn,
  hexLuminance,
  resolveStyleTheme,
  type ResolvedStyleTheme,
} from "./styleTheme";

type KineticCaptionsProps = {
  beat: Beat;
  words: WordTiming[];
  showDebugCamera?: boolean;
  theme?: ResolvedStyleTheme;
};

/**
 * Word-exact kinetic typography inside the Instagram safe zone.
 * Adapts visual caption treatment (figma_box | marker_highlight | word_pop_block | minimal_underline)
 * to the active VideoStyleSpec while preserving WCAG contrast on both dark and light surfaces.
 */
export const KineticCaptions: React.FC<KineticCaptionsProps> = ({
  beat,
  words,
  showDebugCamera = false,
  theme: propTheme,
}) => {
  const theme = propTheme ?? resolveStyleTheme(null);
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const currentMs = (frame / fps) * 1000;

  const beatStartFrame = Math.round((beat.start_ms / 1000) * fps);
  const localFrame = Math.max(0, frame - beatStartFrame);

  const entranceSpring = spring({
    frame: localFrame,
    fps,
    config: { damping: 18, stiffness: 180 },
  });

  const translateY = interpolate(entranceSpring, [0, 1], [14, 0]);
  const opacity = interpolate(entranceSpring, [0, 1], [0, 1]);

  // Split display_text cleanly preserving single word spaces (no orphan leading spaces or gap before punctuation)
  const phrase = beat.highlight_phrase;
  const phraseIdx = beat.display_text.toLowerCase().indexOf(phrase.toLowerCase());
  const rawBefore =
    phraseIdx >= 0 ? beat.display_text.slice(0, phraseIdx) : beat.display_text;
  const hasTrailingSpaceBefore = /\s+$/.test(rawBefore);
  const beforeText = rawBefore.replace(/\s+$/, "");
  const matchedPhrase =
    phraseIdx >= 0
      ? beat.display_text.slice(phraseIdx, phraseIdx + phrase.length)
      : "";
  const afterText =
    phraseIdx >= 0 ? beat.display_text.slice(phraseIdx + phrase.length) : "";
  const punctMatch = afterText.match(/^([.,!?;:]+)(.*)$/s);
  const trailingPunct = punctMatch ? punctMatch[1] : "";
  const rawRest = punctMatch ? punctMatch[2] : afterText;
  const hasLeadingSpaceAfter = /^\s+/.test(rawRest);
  const restAfterText = rawRest.replace(/^\s+/, "");

  const beatWords = words.filter((w) => w.beat_id === beat.id);

  const firstHighlightWord = beatWords.find((w) =>
    matchedPhrase.toLowerCase().includes(w.word.replace(/[.,!?]/g, "").toLowerCase()),
  );
  const boxTriggerFrame = firstHighlightWord
    ? Math.round((firstHighlightWord.start_ms / 1000) * fps)
    : beatStartFrame + Math.round(fps * 0.4);

  const boxSpring = spring({
    frame: Math.max(0, frame - boxTriggerFrame),
    fps,
    config: { damping: 14, stiffness: 210 },
  });

  const boxScale = interpolate(boxSpring, [0, 1], [0.92, 1]);
  const underlineWidthPct = interpolate(boxSpring, [0, 1], [0, 100]);

  let wordCursor = 0;
  const normalizeWord = (s: string) =>
    s.replace(/[.,!?;:'"()[\]]/g, "").toLowerCase();

  const renderTokenizedSegment = (
    segment: string,
    keyPrefix: string,
    forceHighContrast = false,
  ) => {
    if (!segment) return null;
    const tokens = segment.split(/(\s+)/);
    return tokens.map((token, idx) => {
      if (/^\s+$/.test(token)) {
        return <React.Fragment key={`${keyPrefix}-sp-${idx}`}> </React.Fragment>;
      }
      const cleanToken = normalizeWord(token);
      let matchedIdx = -1;
      for (let i = wordCursor; i < beatWords.length; i++) {
        if (normalizeWord(beatWords[i].word) === cleanToken) {
          matchedIdx = i;
          break;
        }
      }
      if (matchedIdx >= 0) {
        wordCursor = matchedIdx + 1;
      }
      const timing =
        matchedIdx >= 0
          ? beatWords[matchedIdx]
          : beatWords.find((w) => normalizeWord(w.word) === cleanToken);
      const isSpoken = timing ? currentMs >= timing.start_ms : true;
      const isCurrent =
        timing ? currentMs >= timing.start_ms && currentMs <= timing.end_ms : false;

      const isPopBlock = theme.captionStyle === "word_pop_block" && isCurrent;
      const activeTextColor = forceHighContrast
        ? theme.textPrimaryHex
        : isPopBlock
          ? contrastInkOn(beat.accent_color)
          : isCurrent
            ? theme.isLightSurface
              ? theme.textPrimaryHex
              : beat.accent_color
            : isSpoken
              ? theme.textPrimaryHex
              : theme.textMutedHex;

      return (
        <span
          key={`${keyPrefix}-w-${idx}`}
          data-word-state={isCurrent || isSpoken ? "active" : "inactive"}
          style={{
            color: activeTextColor,
            backgroundColor: isPopBlock ? beat.accent_color : undefined,
            borderRadius: isPopBlock ? "6px" : undefined,
            padding: isPopBlock ? "0px 6px" : undefined,
            display: "inline-block",
            transform: isCurrent
              ? isPopBlock
                ? "translateY(-2px) scale(1.04)"
                : "translateY(-2px)"
              : "translateY(0px)",
            textDecoration:
              isCurrent && theme.isLightSurface && !isPopBlock
                ? `underline 3px ${beat.accent_color}`
                : undefined,
            textUnderlineOffset: "5px",
          }}
        >
          {token}
        </span>
      );
    });
  };

  const renderHighlightedPhrase = () => {
    if (!matchedPhrase) return null;
    if (theme.captionStyle === "marker_highlight") {
      const markerWash =
        hexLuminance(beat.accent_color) > 0.35
          ? `${beat.accent_color}55`
          : theme.isLightSurface
            ? "rgba(251, 191, 36, 0.38)"
            : `${beat.accent_color}88`;
      return (
        <span className="inline whitespace-nowrap">
          <span className="relative inline-block px-1.5 py-0.5">
            <span
              className="pointer-events-none absolute bottom-0.5 left-0 rounded-sm"
              style={{
                width: `${underlineWidthPct}%`,
                height: "36%",
                backgroundColor: markerWash,
              }}
            />
            <span
              className="relative z-10 font-black"
              style={{
                color: theme.isLightSurface ? theme.textPrimaryHex : "#F8FAFC",
                boxShadow: `inset 0 -4px 0 ${beat.accent_color}`,
              }}
            >
              {renderTokenizedSegment(matchedPhrase, "hl", true)}
            </span>
          </span>
          {trailingPunct && (
            <span style={{ color: theme.textPrimaryHex }}>{trailingPunct}</span>
          )}
        </span>
      );
    }

    if (theme.captionStyle === "brutalist_sticker") {
      const ink = contrastInkOn(beat.accent_color);
      return (
        <span className="inline whitespace-nowrap">
          <span
            className="relative inline-block rounded-none px-2.5 py-0.5"
            style={{
              transform: `scale(${boxScale}) rotate(-1.2deg)`,
              backgroundColor: beat.accent_color,
              border: `3px solid ${theme.surfaceBorderHex}`,
              boxShadow: `4px 4px 0px ${theme.surfaceBorderHex}`,
              color: ink,
            }}
          >
            <span className="relative z-10 font-black" style={{ color: ink }}>
              {matchedPhrase}
            </span>
          </span>
          {trailingPunct && (
            <span style={{ color: theme.textPrimaryHex }}>{trailingPunct}</span>
          )}
        </span>
      );
    }

    if (theme.captionStyle === "clean_subtitle") {
      return (
        <span className="inline whitespace-nowrap">
          <span
            className="relative inline-block rounded-md px-1.5 py-0.5"
            style={{
              backgroundColor: `${beat.accent_color}1C`,
              color: theme.textPrimaryHex,
            }}
          >
            <span className="relative z-10 font-black" style={{ color: theme.textPrimaryHex }}>
              {renderTokenizedSegment(matchedPhrase, "hl", true)}
            </span>
          </span>
          {trailingPunct && (
            <span style={{ color: theme.textPrimaryHex }}>{trailingPunct}</span>
          )}
        </span>
      );
    }

    if (theme.captionStyle === "minimal_underline") {
      return (
        <span className="inline whitespace-nowrap">
          <span className="relative inline-block pb-1">
            <span className="relative z-10" style={{ color: theme.textPrimaryHex }}>
              {renderTokenizedSegment(matchedPhrase, "hl", true)}
            </span>
            <span
              className="absolute bottom-0 left-0 h-[4px] rounded-full"
              style={{
                width: `${underlineWidthPct}%`,
                backgroundColor: beat.accent_color,
              }}
            />
          </span>
          {trailingPunct && (
            <span style={{ color: theme.textPrimaryHex }}>{trailingPunct}</span>
          )}
        </span>
      );
    }

    if (theme.captionStyle === "word_pop_block") {
      const ink = contrastInkOn(beat.accent_color);
      return (
        <span className="inline whitespace-nowrap">
          <span
            className="relative inline-block rounded-md px-2 py-0.5"
            style={{
              transform: `scale(${boxScale})`,
              backgroundColor: beat.accent_color,
              color: ink,
            }}
          >
            <span className="relative z-10 font-black" style={{ color: ink }}>
              {matchedPhrase}
            </span>
          </span>
          {trailingPunct && (
            <span style={{ color: theme.textPrimaryHex }}>{trailingPunct}</span>
          )}
        </span>
      );
    }

    // Default: figma_box
    return (
      <span className="inline whitespace-nowrap">
        <span
          className="relative inline-block px-1.5 py-0.5"
          style={{
            transform: `scale(${boxScale})`,
            border: `2px solid ${beat.accent_color}`,
            backgroundColor: `${beat.accent_color}18`,
            borderRadius: "6px",
          }}
        >
          <span
            className="absolute -top-1.5 -left-1.5 h-2.5 w-2.5 bg-white"
            style={{ border: `2px solid ${beat.accent_color}` }}
          />
          <span
            className="absolute -top-1.5 -right-1.5 h-2.5 w-2.5 bg-white"
            style={{ border: `2px solid ${beat.accent_color}` }}
          />
          <span
            className="absolute -bottom-1.5 -left-1.5 h-2.5 w-2.5 bg-white"
            style={{ border: `2px solid ${beat.accent_color}` }}
          />
          <span
            className="absolute -bottom-1.5 -right-1.5 h-2.5 w-2.5 bg-white"
            style={{ border: `2px solid ${beat.accent_color}` }}
          />

          <span className="relative z-10" style={{ color: theme.textPrimaryHex }}>
            {renderTokenizedSegment(matchedPhrase, "hl", true)}
          </span>

          <span
            className="absolute bottom-0 left-0 h-[4px] rounded-full"
            style={{
              width: `${underlineWidthPct}%`,
              backgroundColor: beat.accent_color,
            }}
          />
        </span>
        {trailingPunct && (
          <span style={{ color: theme.textPrimaryHex }}>
            {trailingPunct}
          </span>
        )}
      </span>
    );
  };

  return (
    <div
      data-safe-zone-check="true"
      data-caption-box="true"
      className="w-full"
      style={{
        opacity,
        transform: `translateY(${translateY}px)`,
      }}
    >
      {/* Narrative topic eyebrow */}
      <div className="mb-3 flex items-center gap-2.5">
        <span
          className="inline-block h-2.5 w-2.5 rounded-sm"
          style={{ backgroundColor: beat.accent_color }}
        />
        <span
          className="font-mono text-[18px] font-semibold tracking-wider uppercase"
          style={{ color: theme.textMutedHex }}
        >
          {beat.eyebrow}
          {showDebugCamera ? ` · ${beat.camera_mode}` : ""}
        </span>
      </div>

      {/* Headline with style-aware font + natural spacing */}
      <h1
        data-overflow-check="true"
        className="py-2 text-[46px] leading-[1.15] font-extrabold tracking-tight"
        style={{
          fontFamily: theme.headingFontFamily,
          color: theme.textPrimaryHex,
          textTransform: theme.captionUppercase ? "uppercase" : undefined,
        }}
      >
        {renderTokenizedSegment(beforeText, "pre")}
        {hasTrailingSpaceBefore ? " " : ""}
        {renderHighlightedPhrase()}
        {hasLeadingSpaceAfter ? " " : ""}
        {renderTokenizedSegment(restAfterText, "post")}
      </h1>
    </div>
  );
};
