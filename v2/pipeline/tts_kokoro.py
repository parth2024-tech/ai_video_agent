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
    threshold: float = 0.011,
    pre_pad_ms: int = 10,
    post_pad_ms: int = 15,
) -> np.ndarray:
    """Trim leading/trailing silence and clamp internal clause pauses to <= 40 ms."""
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

    # Tighten long internal pauses (> 70 ms) down to 40 ms for 165-185 WPM pacing
    win = int(sr * 0.010)
    max_gap_wins = 7  # 70 ms
    keep_gap_samples = int(sr * 0.040)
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
    TTS_SPEC_VERSION = "kokoro-v1.0-calibrated-wpm-v7"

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
                beat.spoken_text,
                voice=self.voice,
                speed=self.speed,
                split_pattern=r"\n+",
            ):
                if audio is not None and len(audio) > 0:
                    raw_chunks.append(np.asarray(audio, dtype=np.float32))

            if not raw_chunks:
                raise RuntimeError(f"Kokoro produced empty audio for beat {beat.id}")

            beat_audio = _trim_silence(np.concatenate(raw_chunks), self.SAMPLE_RATE)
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

    def synthesize_calibrated(
        self,
        beats: list[BeatPlan],
        out_dir: Path,
        target_wpm: float = 175.0,
        min_wpm: float = 165.0,
        max_wpm: float = 185.0,
    ) -> tuple[list[SynthesizedBeat], Path, int, float]:
        """Synthesize beats and recalibrate Kokoro speed within [1.05, 1.26] if WPM drifts outside bounds."""
        results, narration_wav, duration_ms = self.synthesize_beats(beats, out_dir)
        word_count = sum(len(b.display_text.split()) for b in beats)
        measured_wpm = word_count / max(1e-6, duration_ms / 60000.0)

        if min_wpm <= measured_wpm <= max_wpm:
            return results, narration_wav, duration_ms, measured_wpm

        raw_ratio = target_wpm / max(60.0, measured_wpm)
        new_speed = round(max(1.05, min(1.26, self.speed * raw_ratio)), 2)
        orig_speed = self.speed
        orig_pause = self.pause_ms

        if abs(new_speed - orig_speed) < 0.01 and measured_wpm < min_wpm and self.pause_ms > 70:
            self.pause_ms = 70
        elif measured_wpm < min_wpm and new_speed >= 1.24 and self.pause_ms > 70:
            # Trim inter-beat pause slightly when hitting max speed clamp on dense jargon
            self.pause_ms = 70

        if abs(new_speed - orig_speed) >= 0.01 or self.pause_ms != orig_pause:
            print(
                f"    -> Raw WPM={measured_wpm:.1f} outside [{min_wpm:.0f}, {max_wpm:.0f}]; "
                f"recalibrating Kokoro speed {orig_speed:.2f} -> {new_speed:.2f} "
                f"(pause={self.pause_ms}ms)...",
                flush=True,
            )
            self.speed = new_speed
            results, narration_wav, duration_ms = self.synthesize_beats(beats, out_dir)
            measured_wpm = word_count / max(1e-6, duration_ms / 60000.0)

        return results, narration_wav, duration_ms, measured_wpm
