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
from v2.skills_compiler.ingest import TranscriptSegment, TranscriptWord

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
    "percent",
    "%",
    "zoom",
    "stopwatch",
    "double click",
    "panel",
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
    "and now we have",
    "you have a smooth",
    "let's see what this looks like",
    "let's take a look",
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
OUTRO_PHRASES = (
    "thanks for watching",
    "thank you for watching",
    "subscribe",
    "stay tuned",
    "link in the description",
    "check out the description",
    "see you in the next",
    "time for stuff coming up",
    "smash the like",
    "drop a like",
    "like this video",
    "comments below",
    "if this helped",
    "sponsor",
    "nordvpn",
    "squarespace",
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


def _is_outro_or_fluff(seg: TranscriptSegment) -> bool:
    low = seg.text.lower()
    return any(p in low for p in OUTRO_PHRASES)


def _trailing_outro_start(transcript: list[TranscriptSegment], duration_sec: float) -> float:
    """Return timestamp where trailing outro begins, or duration_sec if none detected."""
    outro_start = duration_sec
    for seg in reversed(transcript):
        if _is_outro_or_fluff(seg) and seg.start >= duration_sec * 0.45:
            outro_start = seg.start
        elif seg.end < outro_start - 1.5:
            break
    return outro_start


def _window_hits_outro(win: list[float], transcript: list[TranscriptSegment], duration_sec: float) -> bool:
    outro_start = _trailing_outro_start(transcript, duration_sec)
    if win[1] > outro_start + 0.3 and (win[1] - outro_start) >= 0.4 * (win[1] - win[0]):
        return True
    overlap_outro = sum(
        max(0.0, min(win[1], seg.end) - max(win[0], seg.start))
        for seg in transcript
        if _is_outro_or_fluff(seg)
    )
    return overlap_outro > 0.45 * max(0.1, win[1] - win[0])


def _enforce_window_invariants(
    win: TutorialWindows,
    transcript: list[TranscriptSegment],
    duration_sec: float,
    fallback: TutorialWindows,
) -> TutorialWindows:
    """Guarantee parameter_setup reaches final keyframe mention and after_preview avoids outro/CTA."""
    outro_start = _trailing_outro_start(transcript, duration_sec)
    setup_win = list(win.parameter_setup)
    after_win = list(win.after_preview)

    # Extend parameter_setup end to cover the final parameter mention before playback/outro
    if fallback.parameter_setup[1] > setup_win[1] and fallback.parameter_setup[1] <= outro_start - 0.8:
        setup_win = _clamp_window(
            setup_win[0],
            fallback.parameter_setup[1],
            duration_sec,
            min_span=0.8,
            max_span=max(180.0, duration_sec),
        )

    # Never allow after_preview to land on an outro/CTA or inside setup when post-setup playback exists
    if _window_hits_outro(after_win, transcript, duration_sec) or after_win[0] < setup_win[1] - 0.5:
        post_span = outro_start - setup_win[1]
        if post_span >= 1.5:
            after_win = _clamp_window(
                setup_win[1],
                min(outro_start, setup_win[1] + 10.0),
                outro_start,
                min_span=0.5,
                max_span=10.0,
            )
        else:
            after_win = list(fallback.after_preview)
    elif after_win[1] > outro_start and outro_start - after_win[0] >= 1.2:
        after_win = _clamp_window(after_win[0], outro_start, outro_start, min_span=0.5, max_span=12.0)

    return TutorialWindows(
        before_preview=win.before_preview,
        parameter_setup=setup_win,
        after_preview=after_win,
        fps_hint=win.fps_hint,
    )


def _heuristic_tutorial_windows(
    transcript: list[TranscriptSegment],
    duration_sec: float,
) -> TutorialWindows:
    """Deterministic fallback window extractor scoring editing keywords vs tutorial fluff/outro."""
    fps_hint = 30.0
    full_text = " ".join(seg.text.lower() for seg in transcript)
    fps_match = re.search(r"\b(24|30|60)\s*fps\b", full_text)
    if fps_match:
        fps_hint = float(fps_match.group(1))

    outro_start = _trailing_outro_start(transcript, duration_sec)
    scored_setup: list[tuple[int, int, TranscriptSegment]] = []
    after_segs: list[TranscriptSegment] = []
    before_segs: list[TranscriptSegment] = []

    for idx, seg in enumerate(transcript):
        if _is_outro_or_fluff(seg):
            continue
        low = seg.text.lower()
        is_after_cue = any(kw in low for kw in AFTER_KEYWORDS)
        setup_hits = 0 if is_after_cue else sum(1 for kw in SETUP_KEYWORDS if kw in low)
        if setup_hits > 0:
            scored_setup.append((setup_hits, idx, seg))
        if is_after_cue:
            after_segs.append(seg)
        if any(kw in low for kw in BEFORE_KEYWORDS):
            before_segs.append(seg)

    if scored_setup:
        first_idx = min(x[1] for x in scored_setup)
        last_idx = max(x[1] for x in scored_setup)
        setup_win = _clamp_window(
            transcript[first_idx].start,
            min(transcript[last_idx].end, outro_start - 1.5 if outro_start > 10.0 else duration_sec),
            duration_sec,
            min_span=0.8,
            max_span=max(180.0, duration_sec),
        )
    else:
        setup_win = _clamp_window(duration_sec * 0.25, duration_sec * 0.75, duration_sec, 0.8, 90.0)

    # Prefer post-setup playback window directly following setup_win and before outro_start
    post_gap = outro_start - setup_win[1]
    post_after_segs = [s for s in after_segs if s.start >= setup_win[1] - 0.5 and s.start < outro_start - 0.5]
    if post_after_segs:
        first_post = post_after_segs[0]
        after_end = min(outro_start, max(first_post.end, first_post.start + 8.0))
        after_win = _clamp_window(first_post.start, after_end, outro_start, 0.5, 10.0)
    elif post_gap >= 1.5:
        after_win = _clamp_window(setup_win[1], min(outro_start, setup_win[1] + 9.0), outro_start, 0.5, 10.0)
    elif after_segs:
        first_after = after_segs[0]
        after_end = min(outro_start, max(first_after.end, first_after.start + 6.0))
        after_win = _clamp_window(first_after.start, after_end, outro_start, 0.5, 12.0)
    else:
        after_start = max(0.0, outro_start - min(5.0, outro_start * 0.3))
        after_win = _clamp_window(after_start, outro_start, outro_start, 0.5, 10.0)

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
            resp = httpx.post(
                f"{base_url}/api/chat",
                json={
                    "model": model,
                    "stream": False,
                    "keep_alive": 0,
                    "think": False,
                    "format": "json",
                    "options": {"temperature": 0.1, "num_ctx": 2048, "num_predict": 220},
                    "messages": [
                        {"role": "system", "content": f"/no_think\n{system_prompt}"},
                        {"role": "user", "content": user_prompt},
                    ],
                },
                timeout=45.0,
            )
            if resp.status_code == 400 and "think" in resp.text.lower():
                return _call_ollama(base_url, model, system_prompt, user_prompt, temperature=0.1)
            resp.raise_for_status()
            msg = resp.json().get("message", {})
            return str(msg.get("content") or msg.get("thinking") or "")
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
Strip out YouTube intros, subscribe reminders, sponsorships, and OUTRO phrases ("thanks for watching", "stay tuned", "see you next time").
Return ONLY JSON:
{
  "before_preview": [start_sec, end_sec] or null,
  "parameter_setup": [start_sec, end_sec] (must cover ALL parameter/keyframe steps through the final adjustment),
  "after_preview": [start_sec, end_sec] (the 3-10s result playback IMMEDIATELY following parameter_setup and strictly BEFORE any outro),
  "fps_hint": 30
}
Ensure 0.5 <= (after_preview[1] - after_preview[0]) <= 15.0 and NEVER select outro chatter."""

    compact_transcript = [
        {"s": seg.start, "e": seg.end, "t": seg.text[:140]}
        for seg in transcript[:140]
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
        parsed = TutorialWindows(
            before_preview=clamped_before,
            parameter_setup=_clamp_window(float(ps[0]), float(ps[1]), duration_sec, 0.8, max(180.0, duration_sec)),
            after_preview=_clamp_window(float(ap[0]), float(ap[1]), duration_sec, 0.5, 15.0),
            fps_hint=fps if 10.0 <= fps <= 240.0 else 30.0,
        )
        return _enforce_window_invariants(parsed, transcript, duration_sec, fallback)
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
            "scale='min(1920,iw)':-1:out_range=full,format=yuvj420p",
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
            f"select='gt(scene,{scene_threshold:.3f})',showinfo,scale='min(1920,iw)':-1:out_range=full,format=yuvj420p",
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
    if len(samples) < 2 or max(s.timestamp_sec for s in samples) < start_sec + span * 0.65:
        fallback_ratios = [0.2, 0.5, 0.85] if len(samples) < 2 else [0.55, 0.85, 0.94]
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
    min_peak_db: float = -28.0,
    speech_words: Optional[list[TranscriptWord]] = None,
) -> list[AudioTransient]:
    """Detect non-speech SFX hits, risers, and whoosh peaks via Whisper word masking + non-vocal band energy."""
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
    sub_mask = freqs < 250.0
    high_mask = freqs > 4000.0

    rms_vals: list[float] = []
    flux_vals: list[float] = []
    centroids: list[float] = []
    non_vocal_ratios: list[float] = []
    times: list[float] = []
    prev_mag: Optional[np.ndarray] = None

    for pos in range(0, len(clip) - win_len + 1, hop):
        frame = clip[pos : pos + win_len]
        rms = float(np.sqrt(np.mean(frame * frame) + 1e-12))
        mag = np.abs(np.fft.rfft(frame * hann))
        flux = 0.0 if prev_mag is None else float(np.sum(np.maximum(0.0, mag - prev_mag)))
        mag_sq = mag * mag
        total_e = float(np.sum(mag_sq) + 1e-12)
        non_vocal_e = float(np.sum(mag_sq[sub_mask]) + np.sum(mag_sq[high_mask]))
        centroid = float(np.sum(freqs * mag) / (float(np.sum(mag)) + 1e-9))
        prev_mag = mag
        rms_vals.append(rms)
        flux_vals.append(flux)
        centroids.append(centroid)
        non_vocal_ratios.append(non_vocal_e / total_e)
        times.append(scan_start + (pos + win_len * 0.5) / sr)

    if len(flux_vals) < 3:
        return []

    flux_arr = np.asarray(flux_vals, dtype=np.float32)
    rms_arr = np.asarray(rms_vals, dtype=np.float32)
    norm_flux = flux_arr / (float(np.max(flux_arr)) + 1e-9)
    norm_rms = rms_arr / (float(np.max(rms_arr)) + 1e-9)
    onset_score = 0.65 * norm_flux + 0.35 * norm_rms
    threshold = float(np.mean(onset_score) + 2.4 * np.std(onset_score))

    def _inside_speech(ts: float) -> bool:
        if not speech_words:
            return False
        return any((w.start - 0.05) <= ts <= (w.end + 0.05) for w in speech_words)

    min_gap_frames = max(1, int((min_gap_ms / 1000.0) * sr / hop))
    peaks: list[int] = []
    for idx in range(1, len(onset_score) - 1):
        if onset_score[idx] < threshold:
            continue
        if onset_score[idx] >= onset_score[idx - 1] and onset_score[idx] >= onset_score[idx + 1]:
            ts = times[idx]
            if _inside_speech(ts):
                continue
            peak_db = 20.0 * float(np.log10(max(rms_arr[idx], 1e-6)))
            if peak_db < min_peak_db:
                continue
            # Filter out isolated speech formants (300-3000 Hz) lacking sub-bass (<250 Hz) or high (>4 kHz) energy
            if non_vocal_ratios[idx] < 0.35 and 250.0 <= centroids[idx] <= 4000.0:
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
        if centroid < 250.0:
            kind = "hit"
        elif centroid > 4000.0:
            kind = "pop"
        else:
            kind = "whoosh"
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
