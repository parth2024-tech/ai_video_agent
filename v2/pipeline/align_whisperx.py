"""CPU-only WhisperX forced word-level alignment for v2 kinetic captions."""

from __future__ import annotations

import os
import re
from typing import Any
import numpy as np
from scipy.signal import resample_poly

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
    """Produces millisecond-accurate WordTiming entries via WhisperX Wav2Vec2 forced alignment."""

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
            # Resample 24 kHz -> 16 kHz required by WhisperX / Wav2Vec2
            audio_16k = resample_poly(item.audio_24k, 2, 3).astype(np.float32)
            speech_sec = len(audio_16k) / 16000.0
            segment = [
                {
                    "text": item.beat.headline,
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
            headline_tokens = [t for t in item.beat.headline.split() if t.strip()]
            beat_words = self._reconcile_tokens(
                raw_words=raw_words,
                headline_tokens=headline_tokens,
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
        headline_tokens: list[str],
        beat_start_ms: int,
        beat_speech_end_ms: int,
        beat_id: int,
        highlight_phrase: str,
    ) -> list[dict[str, Any]]:
        """Ensure every headline token gets monotonic [start_ms, end_ms] even if Wav2Vec2 skips symbols."""
        n = len(headline_tokens)
        if n == 0:
            return []

        speech_span = max(200, beat_speech_end_ms - beat_start_ms)
        aligned_starts: list[int | None] = [None] * n
        aligned_ends: list[int | None] = [None] * n

        # Match WhisperX output greedily in order
        raw_idx = 0
        for i, token in enumerate(headline_tokens):
            clean_tok = _PUNCT_RE.sub("", token).lower()
            while raw_idx < len(raw_words):
                rw = raw_words[raw_idx]
                raw_idx += 1
                rw_word = _PUNCT_RE.sub("", str(rw.get("word", ""))).lower()
                if not rw_word:
                    continue
                if rw_word == clean_tok or clean_tok.startswith(rw_word) or rw_word.startswith(clean_tok):
                    if "start" in rw and "end" in rw:
                        s_ms = beat_start_ms + max(0, round(float(rw["start"]) * 1000))
                        e_ms = beat_start_ms + max(s_ms - beat_start_ms + 40, round(float(rw["end"]) * 1000))
                        aligned_starts[i] = min(s_ms, beat_speech_end_ms - 40)
                        aligned_ends[i] = min(e_ms, beat_speech_end_ms)
                    break

        # Interpolate any missing tokens smoothly between neighboring anchors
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

        # Guarantee strict monotonicity and schema compliance (end_ms >= 1, end_ms > start_ms)
        out: list[dict[str, Any]] = []
        floor_ms = beat_start_ms
        fallback_step = max(40, speech_span // n)
        for i, token in enumerate(headline_tokens):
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
