import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { Beat, WordTiming } from "../../schema/timeline";

type KineticCaptionsProps = {
  beat: Beat;
  words: WordTiming[];
  showDebugCamera?: boolean;
};

/**
 * Word-exact kinetic typography inside the Instagram safe zone.
 * Uses real DOM/HarfBuzz shaping and spring physics driven by timeline.json word timestamps.
 */
export const KineticCaptions: React.FC<KineticCaptionsProps> = ({
  beat,
  words,
  showDebugCamera = false,
}) => {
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

  // Split display_text around highlight_phrase so we can wrap the highlight in a Figma selection box
  const phrase = beat.highlight_phrase;
  const phraseIdx = beat.display_text.toLowerCase().indexOf(phrase.toLowerCase());
  const beforeText =
    phraseIdx >= 0 ? beat.display_text.slice(0, phraseIdx) : beat.display_text;
  const matchedPhrase =
    phraseIdx >= 0
      ? beat.display_text.slice(phraseIdx, phraseIdx + phrase.length)
      : "";
  const afterText =
    phraseIdx >= 0 ? beat.display_text.slice(phraseIdx + phrase.length) : "";
  const punctMatch = afterText.match(/^([.,!?;:]+)(.*)$/s);
  const trailingPunct = punctMatch ? punctMatch[1] : "";
  const restAfterText = punctMatch ? punctMatch[2] : afterText;

  const beatWords = words.filter((w) => w.beat_id === beat.id);

  // Trigger Figma box spring when the first emphasis word (or midpoint) starts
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

  const renderTokenizedSegment = (segment: string, keyPrefix: string) => {
    if (!segment) return null;
    const tokens = segment.split(/(\s+)/);
    return tokens.map((token, idx) => {
      if (/^\s+$/.test(token)) {
        return <span key={`${keyPrefix}-sp-${idx}`}>{token}</span>;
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

      return (
        <span
          key={`${keyPrefix}-w-${idx}`}
          data-word-state={isCurrent || isSpoken ? "active" : "inactive"}
          style={{
            color: isCurrent
              ? beat.accent_color
              : isSpoken
                ? "#F8FAFC"
                : "#64748B",
            display: "inline-block",
            transform: isCurrent ? "translateY(-2px)" : "translateY(0px)",
          }}
        >
          {token}
        </span>
      );
    });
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
      {/* Narrative topic eyebrow (debug camera enum hidden behind showDebugCamera) */}
      <div className="mb-3 flex items-center gap-2.5">
        <span
          className="inline-block h-2.5 w-2.5 rounded-sm"
          style={{ backgroundColor: beat.accent_color }}
        />
        <span className="font-mono text-[18px] font-semibold tracking-wider text-slate-400 uppercase">
          {beat.eyebrow}
          {showDebugCamera ? ` · ${beat.camera_mode}` : ""}
        </span>
      </div>

      {/* Headline with HarfBuzz shaping + Figma selection box */}
      <h1
        data-overflow-check="true"
        className="py-2 text-[42px] leading-[1.16] font-extrabold tracking-tight text-slate-50"
      >
        {renderTokenizedSegment(beforeText, "pre")}
        {matchedPhrase && (
          <span className="inline-flex items-baseline whitespace-nowrap">
            <span
              className="relative ml-0.5 inline-block px-1.5 py-0.5"
              style={{
                transform: `scale(${boxScale})`,
                border: `2px solid ${beat.accent_color}`,
                backgroundColor: `${beat.accent_color}18`,
                borderRadius: "6px",
              }}
            >
              {/* Figma Corner Handles */}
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

              <span className="relative z-10 text-white">
                {renderTokenizedSegment(matchedPhrase, "hl")}
              </span>

              {/* Spring-driven laser underline */}
              <span
                className="absolute bottom-0 left-0 h-[4px] rounded-full"
                style={{
                  width: `${underlineWidthPct}%`,
                  backgroundColor: beat.accent_color,
                }}
              />
            </span>
            {trailingPunct && (
              <span className="ml-0 text-slate-50">{trailingPunct}</span>
            )}
          </span>
        )}
        {renderTokenizedSegment(restAfterText, "post")}
      </h1>
    </div>
  );
};
