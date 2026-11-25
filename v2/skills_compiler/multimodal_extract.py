"""Stages 2 & 3: Fluff filter, FFmpeg scene-diff UI keyframe extraction, and audio transient detection."""

from __future__ import annotations

import json
import os
import re
import subprocess
import wave
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np
from pydantic import BaseModel, Field

from v2.pipeline.director_agent import (
    _call_gemini,
    _call_groq,
    _call_ollama,
    _ephemeral_ollama_server,
    _extract_json_object,
    _pick_ollama_model,
)
from v2.skills_compiler.ingest import TranscriptSegment

TextLLMCallable = Callable[[str, str], str]

SHOWINFO_PTS_RE = re.compile(r"pts_time:([0-9]+(?:\.[0-9]+)?)")
SETUP_KEYWORDS = (
    "keyframe",
    "easy ease",
    "speed graph",
    "bezier",
    "scale",
    "opacity",
    "rotation",
    "blur",
    "position",
    "anchor",
    "spring",
    "frame",
    "whoosh",
    "riser",
    "offset",
    "effect controls",
    "graph editor",
    "transform",
)
AFTER_KEYWORDS = (
    "final result",
    "after",
    "preview",
    "play it back",
    "here is how it looks",
    "look at the final",
    "looks like this",
    "with the sound",
    "boom",
)
BEFORE_KEYWORDS = (
    "before",
    "raw clip",
    "without the effect",
    "original clip",
    "currently",
    "boring",
)
FLUFF_KEYWORDS = (
    "subscribe",
    "sponsor",
    "like this video",
    "nordvpn",
    "squarespace",
    "smash the like",
    "check out the description",
)


class TutorialWindows(BaseModel):
    before_preview: Optional[list[float]] = Field(default=None)
    parameter_setup: list[float]
    after_preview: list[float]
    fps_hint: float = Field(default=30.0, ge=10.0, le=240.0)


class KeyframeSample(BaseModel):
    path: Path
    timestamp_sec: float
    source_tag: str = "scene_diff"


class AudioTransient(BaseModel):
    timestamp_sec: float
    relative_ms: int = Field(description="Offset relative to after_preview start (negative = pre-cut)")
    peak_db: float
    spectral_centroid_hz: float
    rough_kind: str


def _clamp_window(
    start: float,
    end: float,
    duration_sec: float,
    min_span: float = 0.5,
    max_span: float = 15.0,
) -> list[float]:
    s = max(0.0, min(start, max(0.0, duration_sec - min_span)))
    e = min(duration_sec, max(s + min_span, end))
    if e - s > max_span:
        e = min(duration_sec, s + max_span)
    return [round(s, 2), round(e, 2)]


def _heuristic_tutorial_windows(
    transcript: list[TranscriptSegment],
    duration_sec: float,
) -> TutorialWindows:
    """Deterministic fallback window extractor scoring editing keywords vs tutorial fluff."""
    fps_hint = 30.0
    full_text = " ".join(seg.text.lower() for seg in transcript)
    fps_match = re.search(r"\b(24|30|60)\s*fps\b", full_text)
    if fps_match:
        fps_hint = float(fps_match.group(1))

    scored_setup: list[tuple[int, int, TranscriptSegment]] = []
    after_segs: list[TranscriptSegment] = []
    before_segs: list[TranscriptSegment] = []

    for idx, seg in enumerate(transcript):
        low = seg.text.lower()
        if any(f in low for f in FLUFF_KEYWORDS):
            continue
        setup_hits = sum(1 for kw in SETUP_KEYWORDS if kw in low)
        if setup_hits > 0:
            scored_setup.append((setup_hits, idx, seg))
        if any(kw in low for kw in AFTER_KEYWORDS):
            after_segs.append(seg)
        if any(kw in low for kw in BEFORE_KEYWORDS):
            before_segs.append(seg)

    if scored_setup:
        first_idx = min(x[1] for x in scored_setup)
        last_idx = max(x[1] for x in scored_setup)
        setup_win = _clamp_window(
            transcript[first_idx].start,
            transcript[last_idx].end,
            duration_sec,
            min_span=0.8,
            max_span=90.0,
        )
    else:
        setup_win = _clamp_window(duration_sec * 0.25, duration_sec * 0.75, duration_sec, 0.8, 90.0)

    if after_segs:
        last_after = after_segs[-1]
        after_end = max(last_after.end, min(duration_sec, last_after.start + 3.0))
        after_win = _clamp_window(last_after.start, after_end, duration_sec, 0.5, 15.0)
    else:
        after_start = max(setup_win[1], duration_sec - min(4.0, duration_sec * 0.3))
        after_win = _clamp_window(after_start, duration_sec, duration_sec, 0.5, 15.0)

    before_win: Optional[list[float]] = None
    if before_segs:
        b_seg = before_segs[0]
        before_win = _clamp_window(b_seg.start, max(b_seg.end, b_seg.start + 1.2), duration_sec, 0.5, 10.0)

    return TutorialWindows(
        before_preview=before_win,
        parameter_setup=setup_win,
        after_preview=after_win,
        fps_hint=fps_hint,
    )


def _default_text_llm_call(system_prompt: str, user_prompt: str) -> Optional[str]:
    gemini_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    groq_key = os.environ.get("GROQ_API_KEY")
    if gemini_key:
        return _call_gemini(gemini_key, system_prompt, user_prompt)
    if groq_key:
        return _call_groq(groq_key, system_prompt, user_prompt)
    explicit_ollama = os.environ.get("OLLAMA_HOST")
    try:
        with _ephemeral_ollama_server(explicit_ollama) as base_url:
            model = _pick_ollama_model(base_url)
            return _call_ollama(base_url, model, system_prompt, user_prompt, temperature=0.1)
    except Exception:
        return None


def filter_tutorial_windows(
    transcript: list[TranscriptSegment],
    duration_sec: float,
    text_llm_fn: Optional[TextLLMCallable] = None,
    use_llm: bool = True,
) -> TutorialWindows:
    """Identify before_preview, parameter_setup, and after_preview windows, ignoring tutorial fluff."""
    fallback = _heuristic_tutorial_windows(transcript, duration_sec)
    if not use_llm or len(transcript) < 3:
        return fallback

    sys_prompt = """Extract high-signal editing timestamp windows from a tutorial transcript (JSON only).
Strip out YouTube intros, subscribe reminders, sponsorships, and unrelated banter.
Return ONLY JSON:
{
  "before_preview": [start_sec, end_sec] or null,
  "parameter_setup": [start_sec, end_sec],
  "after_preview": [start_sec, end_sec],
  "fps_hint": 30
}
Ensure 0.5 <= (after_preview[1] - after_preview[0]) <= 15.0."""

    compact_transcript = [
        {"s": seg.start, "e": seg.end, "t": seg.text[:160]}
        for seg in transcript[:80]
    ]
    user_prompt = (
        f"DURATION_SEC:{round(duration_sec, 2)}\n"
        f"TRANSCRIPT:{json.dumps(compact_transcript, separators=(',', ':'))}"
    )

    try:
        raw = text_llm_fn(sys_prompt, user_prompt) if text_llm_fn else _default_text_llm_call(sys_prompt, user_prompt)
        if not raw:
            return fallback
        obj = _extract_json_object(raw)
        ps = obj.get("parameter_setup") or fallback.parameter_setup
        ap = obj.get("after_preview") or fallback.after_preview
        bp = obj.get("before_preview")
        fps = float(obj.get("fps_hint") or fallback.fps_hint)
        clamped_before = (
            _clamp_window(float(bp[0]), float(bp[1]), duration_sec, 0.5, 12.0)
            if isinstance(bp, list) and len(bp) == 2
            else fallback.before_preview
        )
        return TutorialWindows(
            before_preview=clamped_before,
            parameter_setup=_clamp_window(float(ps[0]), float(ps[1]), duration_sec, 0.8, 90.0),
            after_preview=_clamp_window(float(ap[0]), float(ap[1]), duration_sec, 0.5, 15.0),
            fps_hint=fps if 10.0 <= fps <= 240.0 else 30.0,
        )
    except Exception:
        return fallback


def _extract_single_frame(video_path: Path, timestamp_sec: float, out_jpg: Path) -> Path:
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-ss",
            f"{max(0.0, timestamp_sec):.3f}",
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-vf",
            "scale=1280:-1:out_range=full,format=yuvj420p",
            "-strict",
            "-1",
            "-q:v",
            "2",
            str(out_jpg),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return out_jpg


def extract_ui_keyframes(
    video_path: Path,
    start_sec: float,
    end_sec: float,
    out_dir: Path,
    scene_threshold: float = 0.12,
    max_frames: int = 8,
    tag_prefix: str = "setup",
) -> list[KeyframeSample]:
    """Extract UI/panel change keyframes via FFmpeg scene diff, with static-window fallback."""
    out_dir.mkdir(parents=True, exist_ok=True)
    span = max(0.2, end_sec - start_sec)
    pattern = out_dir / f"{tag_prefix}_kf_%03d.jpg"

    proc = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-ss",
            f"{max(0.0, start_sec):.3f}",
            "-t",
            f"{span:.3f}",
            "-i",
            str(video_path),
            "-vf",
            f"select='gt(scene,{scene_threshold:.3f})',showinfo,scale=1280:-1:out_range=full,format=yuvj420p",
            "-fps_mode",
            "vfr",
            "-strict",
            "-1",
            "-q:v",
            "2",
            str(pattern),
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    pts_offsets = [float(m.group(1)) for m in SHOWINFO_PTS_RE.finditer(proc.stderr)]
    jpgs = sorted(out_dir.glob(f"{tag_prefix}_kf_*.jpg"))
    if proc.returncode != 0 and not jpgs and "Error" in proc.stderr and "Nothing was written" not in proc.stderr:
        raise RuntimeError(f"FFmpeg keyframe extraction failed (rc={proc.returncode}): {proc.stderr[-400:]}")
    samples: list[KeyframeSample] = []
    for idx, jpg in enumerate(jpgs[:max_frames]):
        ts = round(start_sec + pts_offsets[idx], 3) if idx < len(pts_offsets) else round(start_sec + span * 0.5, 3)
        samples.append(KeyframeSample(path=jpg, timestamp_sec=ts, source_tag=f"{tag_prefix}_scene"))

    # Ensure late-window parameter UI states are sampled even if scene diffs cluster early
    if len(samples) < 2 or max(s.timestamp_sec for s in samples) < start_sec + span * 0.55:
        fallback_ratios = [0.2, 0.55, 0.85] if len(samples) < 2 else [0.58, 0.88]
        samples = samples[: max(0, max_frames - len(fallback_ratios))]
        for f_idx, ratio in enumerate(fallback_ratios):
            if len(samples) >= max_frames:
                break
            ts = round(start_sec + span * ratio, 3)
            out_jpg = out_dir / f"{tag_prefix}_uniform_{f_idx + 1:02d}.jpg"
            _extract_single_frame(video_path, ts, out_jpg)
            samples.append(KeyframeSample(path=out_jpg, timestamp_sec=ts, source_tag=f"{tag_prefix}_uniform"))

    samples.sort(key=lambda s: s.timestamp_sec)
    return samples[:max_frames]


def detect_audio_transients(
    audio_wav: Path,
    window_start: float,
    window_end: float,
    pre_roll_sec: float = 0.5,
    min_gap_ms: int = 120,
    min_peak_db: float = -36.0,
) -> list[AudioTransient]:
    """Detect SFX hits, risers, and whoosh peaks via short-time RMS + spectral flux."""
    with wave.open(str(audio_wav), "rb") as wf:
        sr = wf.getframerate()
        n_channels = wf.getnchannels()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)

    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if n_channels > 1:
        samples = samples.reshape(-1, n_channels).mean(axis=1)

    scan_start = max(0.0, window_start - pre_roll_sec)
    scan_end = min(len(samples) / sr, max(scan_start + 0.1, window_end))
    i0 = int(scan_start * sr)
    i1 = int(scan_end * sr)
    clip = samples[i0:i1]
    if len(clip) < int(0.04 * sr):
        return []

    win_len = max(256, int(0.02 * sr))
    hop = max(128, int(0.01 * sr))
    hann = np.hanning(win_len).astype(np.float32)
    freqs = np.fft.rfftfreq(win_len, d=1.0 / sr)

    rms_vals: list[float] = []
    flux_vals: list[float] = []
    centroids: list[float] = []
    times: list[float] = []
    prev_mag: Optional[np.ndarray] = None

    for pos in range(0, len(clip) - win_len + 1, hop):
        frame = clip[pos : pos + win_len]
        rms = float(np.sqrt(np.mean(frame * frame) + 1e-12))
        mag = np.abs(np.fft.rfft(frame * hann))
        flux = 0.0 if prev_mag is None else float(np.sum(np.maximum(0.0, mag - prev_mag)))
        mag_sum = float(np.sum(mag) + 1e-9)
        centroid = float(np.sum(freqs * mag) / mag_sum)
        prev_mag = mag
        rms_vals.append(rms)
        flux_vals.append(flux)
        centroids.append(centroid)
        times.append(scan_start + (pos + win_len * 0.5) / sr)

    if len(flux_vals) < 3:
        return []

    flux_arr = np.asarray(flux_vals, dtype=np.float32)
    rms_arr = np.asarray(rms_vals, dtype=np.float32)
    norm_flux = flux_arr / (float(np.max(flux_arr)) + 1e-9)
    norm_rms = rms_arr / (float(np.max(rms_arr)) + 1e-9)
    onset_score = 0.65 * norm_flux + 0.35 * norm_rms
    threshold = float(np.mean(onset_score) + 1.8 * np.std(onset_score))

    min_gap_frames = max(1, int((min_gap_ms / 1000.0) * sr / hop))
    peaks: list[int] = []
    for idx in range(1, len(onset_score) - 1):
        if onset_score[idx] < threshold:
            continue
        if onset_score[idx] >= onset_score[idx - 1] and onset_score[idx] >= onset_score[idx + 1]:
            peak_db = 20.0 * float(np.log10(max(rms_arr[idx], 1e-6)))
            if peak_db < min_peak_db:
                continue
            if peaks and (idx - peaks[-1]) < min_gap_frames:
                if onset_score[idx] > onset_score[peaks[-1]]:
                    peaks[-1] = idx
            else:
                peaks.append(idx)

    results: list[AudioTransient] = []
    for p in peaks[:12]:
        t_sec = round(times[p], 3)
        centroid = round(centroids[p], 1)
        peak_db = round(20.0 * float(np.log10(max(rms_arr[p], 1e-6))), 2)
        if centroid < 450.0:
            kind = "hit"
        elif centroid < 1800.0:
            kind = "whoosh"
        else:
            kind = "pop"
        results.append(
            AudioTransient(
                timestamp_sec=t_sec,
                relative_ms=int(round((t_sec - window_start) * 1000.0)),
                peak_db=peak_db,
                spectral_centroid_hz=centroid,
                rough_kind=kind,
            )
        )
    return results
