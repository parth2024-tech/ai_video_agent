import type { WordTiming } from "../../schema/timeline";

export type TimedDisplayWord = {
  text: string;
  clean: string;
  start_ms: number;
  end_ms: number;
  emphasis: boolean;
};

export type CaptionBurst = {
  index: number;
  text: string;
  words: TimedDisplayWord[];
  start_ms: number;
  end_ms: number;
};

export function normalizeCaptionToken(token: string): string {
  return token.replace(/[.,!?;:'"()[\]—–-]/g, "").toLowerCase();
}

/**
 * Align display_text tokens to WhisperX timings, then slice into 2–4 word bursts
 * broken on punctuation, speech pauses (>180ms), or line char limits.
 */
export function buildCaptionBursts(
  displayText: string,
  beatWords: WordTiming[],
  beatStartMs: number,
  beatEndMs: number,
): CaptionBurst[] {
  const rawTokens = displayText.trim().split(/\s+/).filter(Boolean);
  if (rawTokens.length === 0) {
    return [];
  }

  const totalDur = Math.max(400, beatEndMs - beatStartMs);
  const timedWords: TimedDisplayWord[] = [];
  let cursor = 0;

  for (let i = 0; i < rawTokens.length; i++) {
    const raw = rawTokens[i];
    const clean = normalizeCaptionToken(raw);
    let matchedIdx = -1;
    for (let j = cursor; j < beatWords.length; j++) {
      if (normalizeCaptionToken(beatWords[j].word) === clean && clean.length > 0) {
        matchedIdx = j;
        break;
      }
    }
    if (matchedIdx >= 0) {
      cursor = matchedIdx + 1;
      const bw = beatWords[matchedIdx];
      timedWords.push({
        text: raw,
        clean,
        start_ms: bw.start_ms,
        end_ms: Math.max(bw.start_ms + 40, bw.end_ms),
        emphasis: Boolean(bw.emphasis),
      });
    } else {
      const slotStart = Math.round(beatStartMs + (i / rawTokens.length) * totalDur);
      const slotEnd = Math.round(beatStartMs + ((i + 1) / rawTokens.length) * totalDur);
      timedWords.push({
        text: raw,
        clean,
        start_ms: slotStart,
        end_ms: Math.max(slotStart + 60, slotEnd),
        emphasis: false,
      });
    }
  }

  // Ensure monotonic fallback boundaries
  for (let i = 1; i < timedWords.length; i++) {
    if (timedWords[i].start_ms < timedWords[i - 1].start_ms) {
      timedWords[i].start_ms = timedWords[i - 1].end_ms;
      timedWords[i].end_ms = Math.max(timedWords[i].start_ms + 50, timedWords[i].end_ms);
    }
  }

  const bursts: TimedDisplayWord[][] = [];
  let current: TimedDisplayWord[] = [];

  for (let i = 0; i < timedWords.length; i++) {
    const w = timedWords[i];
    const prev = current.length > 0 ? current[current.length - 1] : null;
    const gapMs = prev ? w.start_ms - prev.end_ms : 0;
    const nextChars = current.map((x) => x.text).concat(w.text).join(" ").length;
    const prevEndedClause = prev ? /[.,!?;:]$/.test(prev.text) : false;

    const shouldFlush =
      current.length >= 4 ||
      (current.length >= 2 && (prevEndedClause || gapMs > 180 || nextChars > 24)) ||
      (current.length === 3 && nextChars > 18);

    if (shouldFlush) {
      bursts.push(current);
      current = [w];
    } else {
      current.push(w);
    }
  }
  if (current.length > 0) {
    bursts.push(current);
  }

  // Avoid orphan 1-word trailing burst if prior burst has >= 3 words (rebalance 3+1 -> 2+2)
  if (bursts.length >= 2) {
    const last = bursts[bursts.length - 1];
    const prev = bursts[bursts.length - 2];
    if (last.length === 1 && prev.length >= 3) {
      const moved = prev.pop()!;
      last.unshift(moved);
    } else if (last.length === 1 && prev.length === 2) {
      prev.push(last[0]);
      bursts.pop();
    }
  }

  return bursts.map((chunk, idx) => ({
    index: idx,
    text: chunk.map((w) => w.text).join(" "),
    words: chunk,
    start_ms: chunk[0].start_ms,
    end_ms:
      idx < bursts.length - 1
        ? bursts[idx + 1][0].start_ms
        : Math.max(chunk[chunk.length - 1].end_ms, beatEndMs),
  }));
}

export function selectActiveBurst(
  bursts: CaptionBurst[],
  currentMs: number,
): CaptionBurst | null {
  if (bursts.length === 0) return null;
  for (let i = 0; i < bursts.length; i++) {
    if (currentMs < bursts[i].end_ms || i === bursts.length - 1) {
      return bursts[i];
    }
  }
  return bursts[bursts.length - 1];
}
