"""CPU-only WhisperX forced word-level alignment mapping spoken_text -> display_text."""

from __future__ import annotations

import os
import re
from typing import Any
import numpy as np
from scipy.signal import resample_poly

from v2.pipeline.pronunciation import normalize_for_tts
from v2.pipeline.tts_kokoro import SynthesizedBeat


_PUNCT_RE = re.compile(r"[^\w\-]")


def _is_emphasis(word: str, highlight_phrase: str) -> bool:
    clean_w = _PUNCT_RE.sub("", word).lower()
    if not clean_w:
        return False
    highlight_tokens = [
        _PUNCT_RE.sub("", t).lower() for t in highlight_phrase.split() if t.strip()
    ]
    return clean_w in highlight_tokens


class WhisperXAligner:
    """Aligns spoken_text via WhisperX Wav2Vec2 and maps millisecond spans onto display_text tokens."""

    def __init__(self, language_code: str = "en") -> None:
        os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")
        import whisperx

        self._whisperx = whisperx
        self._align_model, self._metadata = whisperx.load_align_model(
            language_code=language_code,
            device="cpu",
        )

    def align_beats(self, beats: list[SynthesizedBeat]) -> list[dict[str, Any]]:
        all_words: list[dict[str, Any]] = []

        for item in beats:
            audio_16k = resample_poly(item.audio_24k, 2, 3).astype(np.float32)
            speech_sec = len(audio_16k) / 16000.0
            segment = [
                {
                    "text": item.beat.spoken_text,
                    "start": 0.0,
                    "end": speech_sec,
                }
            ]

            aligned = self._whisperx.align(
                segment,
                self._align_model,
                self._metadata,
                audio_16k,
                "cpu",
                return_char_alignments=False,
            )

            raw_words = aligned.get("word_segments") or []
            display_tokens = [t for t in item.beat.display_text.split() if t.strip()]
            beat_words = self._reconcile_tokens(
                raw_words=raw_words,
                display_tokens=display_tokens,
                beat_start_ms=item.start_ms,
                beat_speech_end_ms=item.speech_end_ms,
                beat_id=item.beat.id,
                highlight_phrase=item.beat.highlight_phrase,
            )
            all_words.extend(beat_words)

        return all_words

    @staticmethod
    def _reconcile_tokens(
        raw_words: list[dict[str, Any]],
        display_tokens: list[str],
        beat_start_ms: int,
        beat_speech_end_ms: int,
        beat_id: int,
        highlight_phrase: str,
    ) -> list[dict[str, Any]]:
        """Map spoken-word timestamps cleanly onto display tokens (preserving RCLONE / XSalsa20)."""
        n = len(display_tokens)
        if n == 0:
            return []

        speech_span = max(200, beat_speech_end_ms - beat_start_ms)
        aligned_starts: list[int | None] = [None] * n
        aligned_ends: list[int | None] = [None] * n

        # Flatten expected spoken subtokens per display token
        raw_idx = 0
        for i, disp_tok in enumerate(display_tokens):
            spoken_subs = [s for s in normalize_for_tts(disp_tok).split() if s.strip()]
            if not spoken_subs:
                spoken_subs = [disp_tok]

            first_start: int | None = None
            last_end: int | None = None
            for sub in spoken_subs:
                clean_sub = _PUNCT_RE.sub("", sub).lower()
                # Look ahead within a small window to stay robust if WhisperX splits/skips punctuation
                scan_limit = min(len(raw_words), raw_idx + 3)
                for k in range(raw_idx, scan_limit):
                    rw = raw_words[k]
                    rw_word = _PUNCT_RE.sub("", str(rw.get("word", ""))).lower()
                    if not rw_word:
                        continue
                    if (
                        rw_word == clean_sub
                        or clean_sub.startswith(rw_word)
                        or rw_word.startswith(clean_sub)
                        or clean_sub.replace("-", "") == rw_word.replace("-", "")
                    ):
                        if "start" in rw and "end" in rw:
                            s_ms = beat_start_ms + max(0, round(float(rw["start"]) * 1000))
                            e_ms = beat_start_ms + max(
                                s_ms - beat_start_ms + 40,
                                round(float(rw["end"]) * 1000),
                            )
                            if first_start is None:
                                first_start = min(s_ms, beat_speech_end_ms - 40)
                            last_end = min(e_ms, beat_speech_end_ms)
                        raw_idx = k + 1
                        break

            aligned_starts[i] = first_start
            aligned_ends[i] = last_end

        # Interpolate any missing display tokens smoothly between neighboring anchors
        for i in range(n):
            if aligned_starts[i] is not None and aligned_ends[i] is not None:
                continue
            prev_end = beat_start_ms
            for j in range(i - 1, -1, -1):
                if aligned_ends[j] is not None:
                    prev_end = aligned_ends[j]  # type: ignore[assignment]
                    break
            next_start = beat_speech_end_ms
            gap_count = 1
            for j in range(i + 1, n):
                if aligned_starts[j] is not None:
                    next_start = aligned_starts[j]  # type: ignore[assignment]
                    break
                gap_count += 1
            slot = max(40, (next_start - prev_end) // gap_count)
            aligned_starts[i] = prev_end
            aligned_ends[i] = min(beat_speech_end_ms, max(prev_end + 40, prev_end + slot))

        out: list[dict[str, Any]] = []
        floor_ms = beat_start_ms
        fallback_step = max(40, speech_span // n)
        for i, token in enumerate(display_tokens):
            s_ms = max(floor_ms, aligned_starts[i] if aligned_starts[i] is not None else floor_ms)
            e_ms = max(s_ms + 30, aligned_ends[i] if aligned_ends[i] is not None else s_ms + fallback_step)
            e_ms = min(e_ms, beat_speech_end_ms)
            if e_ms <= s_ms:
                e_ms = s_ms + 30
            floor_ms = e_ms
            out.append(
                {
                    "word": token,
                    "start_ms": int(s_ms),
                    "end_ms": int(e_ms),
                    "beat_id": beat_id,
                    "emphasis": _is_emphasis(token, highlight_phrase),
                }
            )
        return out
