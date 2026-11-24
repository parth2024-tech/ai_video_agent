"""CPU-only Kokoro-82M neural speech synthesis for v2 pipeline."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

from v2.pipeline.script_planner import BeatPlan


@dataclass
class SynthesizedBeat:
    beat: BeatPlan
    wav_path: Path
    audio_24k: np.ndarray
    start_ms: int
    end_ms: int
    speech_end_ms: int


def _trim_silence(
    audio: np.ndarray,
    sr: int,
    threshold: float = 0.008,
    pre_pad_ms: int = 20,
    post_pad_ms: int = 30,
) -> np.ndarray:
    """Trim leading/trailing silence and clamp internal clause pauses to <= 70 ms."""
    if audio.size == 0:
        return audio
    above = np.flatnonzero(np.abs(audio) > threshold)
    if above.size == 0:
        return audio
    pre_samples = int(sr * pre_pad_ms / 1000)
    post_samples = int(sr * post_pad_ms / 1000)
    start = max(0, int(above[0]) - pre_samples)
    end = min(len(audio), int(above[-1]) + 1 + post_samples)
    trimmed = audio[start:end]

    # Tighten long internal pauses (> 100 ms) down to 70 ms for 165-185 WPM pacing
    win = int(sr * 0.010)
    max_gap_wins = 10  # 100 ms
    keep_gap_samples = int(sr * 0.070)
    n_wins = len(trimmed) // win
    if n_wins < max_gap_wins + 4:
        return trimmed

    rms = np.sqrt(np.mean(trimmed[: n_wins * win].reshape(n_wins, win) ** 2, axis=1))
    silent = rms < (threshold * 0.85)
    pieces: list[np.ndarray] = []
    i = 0
    while i < n_wins:
        if not silent[i]:
            j = i
            while j < n_wins and not silent[j]:
                j += 1
            pieces.append(trimmed[i * win : j * win])
            i = j
        else:
            j = i
            while j < n_wins and silent[j]:
                j += 1
            seg = trimmed[i * win : j * win]
            if (j - i) > max_gap_wins:
                half = keep_gap_samples // 2
                pieces.append(np.concatenate([seg[:half], seg[-half:]]))
            else:
                pieces.append(seg)
            i = j
    tail = trimmed[n_wins * win :]
    if tail.size > 0:
        pieces.append(tail)
    return np.concatenate(pieces).astype(np.float32)


class KokoroSynthesizer:
    """Synthesizes beat stems via Kokoro-82M strictly on CPU (preserving GPU VRAM)."""

    SAMPLE_RATE = 24000
    OUTPUT_RATE = 48000

    def __init__(
        self,
        voice: str = "am_michael",
        speed: float = 1.12,
        pause_ms: int = 140,
        repo_id: str = "hexgrad/Kokoro-82M",
    ) -> None:
        os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")
        from kokoro import KPipeline

        self.voice = voice
        self.speed = speed
        self.pause_ms = pause_ms
        self._pipeline = KPipeline(lang_code="a", repo_id=repo_id, device="cpu")

    def synthesize_beats(
        self,
        beats: list[BeatPlan],
        out_dir: Path,
    ) -> tuple[list[SynthesizedBeat], Path, int]:
        out_dir.mkdir(parents=True, exist_ok=True)
        results: list[SynthesizedBeat] = []
        concat_chunks: list[np.ndarray] = []
        cursor_ms = 0
        pause_samples = int(self.SAMPLE_RATE * self.pause_ms / 1000)
        pause_arr = np.zeros(pause_samples, dtype=np.float32)

        for idx, beat in enumerate(beats):
            raw_chunks: list[np.ndarray] = []
            for _, _, audio in self._pipeline(
                beat.narration,
                voice=self.voice,
                speed=self.speed,
                split_pattern=r"\n+",
            ):
                if audio is not None and len(audio) > 0:
                    raw_chunks.append(np.asarray(audio, dtype=np.float32))

            if not raw_chunks:
                raise RuntimeError(f"Kokoro produced empty audio for beat {beat.id}")

            beat_audio = _trim_silence(np.concatenate(raw_chunks), self.SAMPLE_RATE)
            # Apply natural broadcast beat-level dynamic contour so LRA stays >= 4.0 LU
            contour_db = [2.5, -0.5, -3.5, 1.5, -3.0, 2.5]
            beat_gain_db = contour_db[idx % len(contour_db)]
            beat_audio = (beat_audio * (10.0 ** (beat_gain_db / 20.0))).astype(np.float32)
            peak = float(np.max(np.abs(beat_audio)))
            if peak > 0.94:
                beat_audio = beat_audio * (0.94 / peak)

            wav_path = out_dir / f"beat_{beat.id}.wav"
            sf.write(str(wav_path), beat_audio, self.SAMPLE_RATE, subtype="FLOAT")

            speech_ms = round(len(beat_audio) * 1000 / self.SAMPLE_RATE)
            is_last = idx == len(beats) - 1
            tail_ms = 160 if is_last else self.pause_ms
            start_ms = cursor_ms
            speech_end_ms = start_ms + speech_ms
            end_ms = speech_end_ms + tail_ms
            cursor_ms = end_ms

            concat_chunks.append(beat_audio)
            if is_last:
                concat_chunks.append(
                    np.zeros(int(self.SAMPLE_RATE * tail_ms / 1000), dtype=np.float32)
                )
            else:
                concat_chunks.append(pause_arr)

            results.append(
                SynthesizedBeat(
                    beat=beat,
                    wav_path=wav_path,
                    audio_24k=beat_audio,
                    start_ms=start_ms,
                    end_ms=end_ms,
                    speech_end_ms=speech_end_ms,
                )
            )

        master_24k = np.concatenate(concat_chunks).astype(np.float32)
        master_48k = resample_poly(master_24k, 2, 1).astype(np.float32)
        narration_wav = out_dir / "narration_raw.wav"
        sf.write(str(narration_wav), master_48k, self.OUTPUT_RATE, subtype="PCM_24")
        total_duration_ms = max(500, cursor_ms)
        return results, narration_wav, total_duration_ms
