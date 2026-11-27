"""Phase 4 Reference Visual Critic: Trajectory Gate (Layer A), Before/After VLM Taste Gate (Layer B), and Scoped Timeline Overrides (Layer C)."""

from __future__ import annotations

import base64
import copy
import io
import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

import httpx
import numpy as np
from PIL import Image, ImageDraw

from v2.pipeline.director_agent import _ephemeral_ollama_server, _extract_json_object
from v2.skills_compiler.skill_schema import EditingSkill
from v2.skills_compiler.vlm_compiler import check_vram_for_ollama

DEFAULT_SKILLS_DIR = Path(__file__).resolve().parents[1] / "skills"


@dataclass
class TrajectoryMetrics:
    beat_id: int
    skill_id: str
    frames_checked: int
    peak_mad: float
    optical_flow_mean: float
    easing_curve_corr: float
    flicker_score: float
    motion_spike_ratio: float
    caption_clearance_ok: bool
    collision_detected: bool
    passed: bool
    reasons: list[str] = field(default_factory=list)


@dataclass
class VlmTasteScore:
    motion_snappiness: int
    framing_balance: int
    text_legibility: int
    passed: bool
    critique: str
    suggested_pan_scale: float = 0.5
    skipped: bool = False


@dataclass
class VisualSkillAudit:
    beat_id: int
    skill_id: str
    strip_path: Optional[Path]
    layer_a: TrajectoryMetrics
    layer_b: Optional[VlmTasteScore]
    override_applied: bool = False
    override_summary: Optional[str] = None
    initial_layer_b: Optional[VlmTasteScore] = None
    passed: bool = True


def sample_video_frame_rgb(video_path: Path, timestamp_sec: float) -> np.ndarray:
    """Decode one RGB frame from video_path at timestamp_sec in memory via FFmpeg."""
    if not video_path.exists():
        raise FileNotFoundError(f"Video not found: {video_path}")
    ts = max(0.0, float(timestamp_sec))
    res = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-ss",
            f"{ts:.3f}",
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-f",
            "image2pipe",
            "-vcodec",
            "png",
            "-",
        ],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    img = Image.open(io.BytesIO(res.stdout)).convert("RGB")
    return np.asarray(img, dtype=np.uint8)


def sample_consecutive_rgb_frames(video_path: Path, start_sec: float, count: int = 8) -> list[np.ndarray]:
    """Decode `count` consecutive native frames via a single FFmpeg call for Nyquist-free flicker checks."""
    if not video_path.exists():
        raise FileNotFoundError(f"Video not found: {video_path}")
    with tempfile.TemporaryDirectory() as tmp:
        out_pat = str(Path(tmp) / "f_%02d.png")
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-ss",
                f"{max(0.0, float(start_sec)):.3f}",
                "-i",
                str(video_path),
                "-frames:v",
                str(count),
                out_pat,
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        paths = sorted(Path(tmp).glob("f_*.png"))
        return [np.asarray(Image.open(p).convert("RGB"), dtype=np.uint8) for p in paths]


def _extract_stage_roi(rgb: np.ndarray) -> np.ndarray:
    """Crop central active stage region (excluding top captions y<22% and bottom card y>77%)."""
    h, w = rgb.shape[:2]
    y0, y1 = int(h * 0.22), int(h * 0.77)
    x0, x1 = int(w * 0.08), int(w * 0.92)
    return rgb[y0:y1, x0:x1]


def compute_motion_energy(frame_a: np.ndarray, frame_b: np.ndarray) -> tuple[float, float]:
    """Compute central-ROI Pixel MAD and gradient optical-flow velocity magnitude."""
    roi_a = _extract_stage_roi(frame_a).astype(np.float32)
    roi_b = _extract_stage_roi(frame_b).astype(np.float32)
    mad = float(np.mean(np.abs(roi_a - roi_b)))

    gray_a = 0.299 * roi_a[:, :, 0] + 0.587 * roi_a[:, :, 1] + 0.114 * roi_a[:, :, 2]
    gray_b = 0.299 * roi_b[:, :, 0] + 0.587 * roi_b[:, :, 1] + 0.114 * roi_b[:, :, 2]
    # Downsample by 4x cleanly for stable spatial gradients
    ga = gray_a[::4, ::4]
    gb = gray_b[::4, ::4]
    if ga.shape[0] < 4 or ga.shape[1] < 4:
        return mad, 0.0
    iy, ix = np.gradient(ga)
    it = gb - ga
    grad_mag = np.hypot(ix, iy)
    active = grad_mag > 4.0
    if not np.any(active):
        return mad, 0.0
    # Normal flow speed |It| / ||grad I|| averaged across high-gradient edges
    flow_speed = np.clip(np.abs(it[active]) / (grad_mag[active] + 1e-3), 0.0, 25.0)
    return mad, float(np.mean(flow_speed))


def _skill_upward_pan_excursion_px(skill_dict: dict[str, Any]) -> float:
    """Return minimum relative Y displacement (negative means upward motion toward captions)."""
    y_transforms = [t for t in skill_dict.get("transforms", []) if t.get("property") == "y"]
    if not y_transforms:
        return 0.0
    ordered = sorted(y_transforms, key=lambda t: int(t.get("delay_ms", 0)))
    base_y = float(ordered[0].get("from_val", 0.0))
    use_origin = abs(base_y) >= 480.0
    min_rel_y = 0.0
    for tr in ordered:
        for val_key in ("from_val", "to_val"):
            v = float(tr.get(val_key, 0.0))
            rel = v - base_y if use_origin else v
            if rel < min_rel_y:
                min_rel_y = rel
    return min_rel_y


_CUBIC_BEZIER_RE = re.compile(
    r"^cubic-bezier\(\s*([-+]?\d*\.?\d+)\s*,\s*([-+]?\d*\.?\d+)\s*,\s*([-+]?\d*\.?\d+)\s*,\s*([-+]?\d*\.?\d+)\s*\)$",
    re.IGNORECASE,
)


def _eval_easing_u(easing: str, u: float) -> float:
    """Evaluate normalized progress [0..1] for linear, spring, or CSS cubic-bezier(x1,y1,x2,y2)."""
    u_c = max(0.0, min(1.0, float(u)))
    clean = easing.strip().lower()
    if clean == "linear" or u_c <= 0.0 or u_c >= 1.0:
        return u_c
    if clean == "spring":
        # Critically slightly underdamped curve matching Remotion spring({damping:14, stiffness:180})
        return float(1.0 - np.exp(-6.5 * u_c) * (np.cos(10.0 * u_c) + 0.35 * np.sin(10.0 * u_c)))
    m = _CUBIC_BEZIER_RE.match(clean)
    if not m:
        return float(3 * u_c * u_c - 2 * u_c * u_c * u_c)
    x1, y1, x2, y2 = (float(m.group(i)) for i in range(1, 5))
    lo, hi, t = 0.0, 1.0, u_c
    for _ in range(16):
        mt = 1.0 - t
        bx = 3.0 * mt * mt * t * x1 + 3.0 * mt * t * t * x2 + t * t * t
        if bx < u_c:
            lo = t
        else:
            hi = t
        t = 0.5 * (lo + hi)
    mt = 1.0 - t
    return float(3.0 * mt * mt * t * y1 + 3.0 * mt * t * t * y2 + t * t * t)


def _target_velocity_curve(skill_dict: dict[str, Any], offsets_ms: list[int]) -> np.ndarray:
    """Predict expected per-interval step displacement magnitude across offsets_ms."""
    transforms = skill_dict.get("transforms", [])
    if len(offsets_ms) < 2 or not transforms:
        return np.zeros(max(1, len(offsets_ms) - 1), dtype=np.float32)

    vels = np.zeros(len(offsets_ms) - 1, dtype=np.float32)
    for tr in transforms:
        delay = float(tr.get("delay_ms", 0))
        dur = max(1.0, float(tr.get("duration_ms", 500)))
        easing = str(tr.get("easing", "linear"))
        amp = abs(float(tr.get("to_val", 0.0)) - float(tr.get("from_val", 0.0)))
        if amp <= 1e-6:
            continue
        norm_weight = amp if tr.get("property") in ("x", "y") else amp * 120.0
        for i in range(len(offsets_ms) - 1):
            p0 = _eval_easing_u(easing, (offsets_ms[i] - delay) / dur)
            p1 = _eval_easing_u(easing, (offsets_ms[i + 1] - delay) / dur)
            vels[i] += abs(p1 - p0) * norm_weight
    return vels


def compute_flicker_score(frames: list[np.ndarray]) -> float:
    """
    Detect rapid high-amplitude brightness strobing across consecutive stage ROIs.
    Monotonic motion fades yield ~0.0; alternating luma reversals yield high scores.
    """
    if len(frames) < 4:
        return 0.0
    means = [float(np.mean(_extract_stage_roi(f))) for f in frames]
    deltas = [means[i + 1] - means[i] for i in range(len(means) - 1)]
    osc_mags: list[float] = []
    for i in range(len(deltas) - 1):
        d0, d1 = deltas[i], deltas[i + 1]
        if d0 * d1 < 0.0:
            amp = min(abs(d0), abs(d1))
            if amp > 2.5:
                osc_mags.append(amp)
    if len(osc_mags) < 3:
        return 0.0
    return float(np.mean(osc_mags))


def evaluate_layer_a_trajectory(
    video_path: Path,
    beat: dict[str, Any],
    skill_dict: dict[str, Any],
    stage_top_px: Optional[float] = None,
    caption_bottom_px: Optional[float] = None,
) -> TrajectoryMetrics:
    """Layer 1 & 2: sample 9 beat timestamps, measure MAD, optical flow, curve correlation, flicker & clearance."""
    beat_id = int(beat["id"])
    skill_id = str(beat["skill_id"])
    start_ms = int(beat["start_ms"])
    end_ms = int(beat["end_ms"])
    span_ms = max(1, end_ms - start_ms)

    transforms = skill_dict.get("transforms", [])
    skill_span = max((int(t.get("delay_ms", 0)) + int(t.get("duration_ms", 0)) for t in transforms), default=span_ms)
    eval_span = min(span_ms - 1, max(300, skill_span))
    rel_offsets = [int(round(eval_span * frac)) for frac in np.linspace(0.02, 0.94, 9)]
    sample_ms = [min(end_ms - 1, start_ms + off) for off in rel_offsets]
    frames = [sample_video_frame_rgb(video_path, ms / 1000.0) for ms in sample_ms]

    step_mads: list[float] = []
    flow_vals: list[float] = []
    for idx in range(len(frames) - 1):
        mad, flow = compute_motion_energy(frames[idx], frames[idx + 1])
        step_mads.append(mad)
        flow_vals.append(flow)

    # Global displacement MAD vs frame 0 guarantees detection even on slow fades/pans
    peak_mad = max(step_mads) if step_mads else 0.0
    for probe_idx in (2, 4, 6, 8):
        if probe_idx < len(frames):
            mad_p, flow_p = compute_motion_energy(frames[0], frames[probe_idx])
            peak_mad = max(peak_mad, mad_p)
            flow_vals.append(flow_p)
    optical_flow_mean = float(np.mean(flow_vals)) if flow_vals else 0.0

    # Velocity curve correlation against compiled EditingSkill easing profile
    obs_curve = np.array(flow_vals[: len(rel_offsets) - 1], dtype=np.float32)
    ref_curve = _target_velocity_curve(skill_dict, rel_offsets)
    easing_curve_corr = 1.0
    if len(obs_curve) >= 4 and np.std(obs_curve) > 1e-4 and np.std(ref_curve) > 1e-4:
        corr_val = float(np.corrcoef(obs_curve, ref_curve)[0, 1])
        if np.isfinite(corr_val):
            easing_curve_corr = corr_val

    burst_frames = sample_consecutive_rgb_frames(
        video_path,
        start_sec=(start_ms + int(span_ms * 0.25)) / 1000.0,
        count=8,
    )
    flicker_score = max(compute_flicker_score(frames), compute_flicker_score(burst_frames))
    med_step = float(np.median(step_mads)) if step_mads else 0.0
    max_step = max(step_mads) if step_mads else 0.0
    motion_spike_ratio = max_step / max(1.0, med_step)

    reasons: list[str] = []
    if peak_mad < 0.8 and optical_flow_mean < 0.05:
        reasons.append(
            f"Near-zero motion energy on beat {beat_id} (peak_mad={peak_mad:.3f}, flow={optical_flow_mean:.3f})."
        )
    if flicker_score > 6.0:
        reasons.append(
            f"High-frequency flicker detected on beat {beat_id} (flicker_score={flicker_score:.2f} > 6.0)."
        )
    if motion_spike_ratio > 6.0 and max_step > 25.0:
        reasons.append(
            f"Abrupt motion spike/teleport on beat {beat_id} (max_step={max_step:.1f}, ratio={motion_spike_ratio:.2f})."
        )

    collision_detected = False
    caption_clearance_ok = True
    if stage_top_px is not None and caption_bottom_px is not None:
        if stage_top_px < caption_bottom_px:
            collision_detected = True
            caption_clearance_ok = False
            reasons.append(
                f"Stage top ({stage_top_px:.1f}px) collides with caption bottom ({caption_bottom_px:.1f}px)."
            )

    min_rel_y = _skill_upward_pan_excursion_px(skill_dict)
    if min_rel_y < -80.0 and not skill_dict.get("_stage_attenuated"):
        reasons.append(
            f"Excessive raw upward Y excursion ({min_rel_y:.1f}px) on Beat {beat_id}; attenuating pan amplitude."
        )

    return TrajectoryMetrics(
        beat_id=beat_id,
        skill_id=skill_id,
        frames_checked=len(frames),
        peak_mad=round(peak_mad, 3),
        optical_flow_mean=round(optical_flow_mean, 3),
        easing_curve_corr=round(easing_curve_corr, 3),
        flicker_score=round(flicker_score, 3),
        motion_spike_ratio=round(motion_spike_ratio, 3),
        caption_clearance_ok=caption_clearance_ok,
        collision_detected=collision_detected,
        passed=len(reasons) == 0,
        reasons=reasons,
    )


def _probe_duration_sec(video_path: Path) -> float:
    res = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(video_path),
        ],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    return max(0.2, float(res.stdout.strip()))


def build_before_after_strip(
    rendered_mp4: Path,
    beat: dict[str, Any],
    ref_mp4: Path,
    out_path: Path,
) -> Path:
    """Assemble side-by-side [Start | Peak | Settle] mosaic: top=reference_after.mp4, bottom=rendered beat."""
    ref_dur = _probe_duration_sec(ref_mp4)
    ref_times = [ref_dur * 0.10, ref_dur * 0.50, ref_dur * 0.90]
    b_start = int(beat["start_ms"]) / 1000.0
    b_end = int(beat["end_ms"]) / 1000.0
    b_span = max(0.2, b_end - b_start)
    ren_times = [b_start + 0.12, b_start + b_span * 0.50, b_start + b_span * 0.90]

    tile_w, tile_h = 360, 320
    header_h = 28
    canvas = Image.new("RGB", (tile_w * 3, (tile_h + header_h) * 2), (10, 12, 18))
    draw = ImageDraw.Draw(canvas)

    def _fit_tile(arr: np.ndarray, portrait: bool) -> Image.Image:
        img = Image.fromarray(arr)
        if portrait:
            # Keep vertical frame readable inside tile aspect ratio without distortion
            img.thumbnail((tile_w, tile_h), Image.Resampling.LANCZOS)
        else:
            img.thumbnail((tile_w, tile_h), Image.Resampling.LANCZOS)
        tile = Image.new("RGB", (tile_w, tile_h), (14, 17, 24))
        ox = (tile_w - img.width) // 2
        oy = (tile_h - img.height) // 2
        tile.paste(img, (ox, oy))
        return tile

    labels = ["START", "PEAK", "SETTLE"]
    draw.text((8, 6), f"REFERENCE ({beat['skill_id']})", fill=(56, 189, 248))
    for i, ts in enumerate(ref_times):
        tile = _fit_tile(sample_video_frame_rgb(ref_mp4, ts), portrait=False)
        canvas.paste(tile, (i * tile_w, header_h))
        draw.text((i * tile_w + tile_w - 75, 6), labels[i], fill=(148, 163, 184))

    row2_y = header_h + tile_h
    draw.text((8, row2_y + 6), f"RENDERED BEAT {beat['id']}", fill=(52, 211, 153))
    for i, ts in enumerate(ren_times):
        tile = _fit_tile(sample_video_frame_rgb(rendered_mp4, ts), portrait=True)
        canvas.paste(tile, (i * tile_w, row2_y + header_h))
        draw.text((i * tile_w + tile_w - 75, row2_y + 6), labels[i], fill=(148, 163, 184))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="JPEG", quality=88)
    return out_path


def _parse_vlm_taste_json(raw_text: str) -> VlmTasteScore:
    obj = _extract_json_object(raw_text)
    snap = max(1, min(5, int(obj.get("motion_snappiness", 3))))
    frame = max(1, min(5, int(obj.get("framing_balance", 3))))
    leg = max(1, min(5, int(obj.get("text_legibility", 3))))
    passed = bool(obj.get("passed", min(snap, frame, leg) >= 3)) and min(snap, frame, leg) >= 3
    pan_scale = float(obj.get("suggested_pan_scale", 0.5))
    pan_scale = max(0.25, min(1.0, pan_scale))
    return VlmTasteScore(
        motion_snappiness=snap,
        framing_balance=frame,
        text_legibility=leg,
        passed=passed,
        critique=str(obj.get("critique", ""))[:240],
        suggested_pan_scale=pan_scale,
    )


def evaluate_layer_b_vlm_taste(
    strip_path: Path,
    skill_id: str,
    beat_id: int,
    vlm_caller: Optional[Callable[[Path, str], str]] = None,
) -> VlmTasteScore:
    """Layer B: Grade Start/Peak/Settle strip against reference on Snappiness, Framing, and Legibility."""
    prompt = (
        f"Compare TOP row (Reference tutorial for '{skill_id}') vs BOTTOM row (Rendered Beat {beat_id}) across [START | PEAK | SETTLE].\n"
        "Grade 1-5 (3+ passes) on: motion_snappiness, framing_balance (zero laptop/caption overlap), text_legibility.\n"
        'Return JSON ONLY: {"motion_snappiness":4,"framing_balance":4,"text_legibility":5,"passed":true,"critique":"brief note","suggested_pan_scale":0.5}'
    )
    if vlm_caller is not None:
        return _parse_vlm_taste_json(vlm_caller(strip_path, prompt))

    img_b64 = base64.b64encode(strip_path.read_bytes()).decode("ascii")
    gemini_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if gemini_key:
        model = os.environ.get("GEMINI_VLM_MODEL", "gemini-2.5-flash")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gemini_key}"
        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": prompt},
                        {"inlineData": {"mimeType": "image/jpeg", "data": img_b64}},
                    ],
                }
            ],
            "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
        }
        resp = httpx.post(url, json=payload, timeout=45.0)
        resp.raise_for_status()
        raw = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        return _parse_vlm_taste_json(raw)

    try:
        check_vram_for_ollama(min_free_mib=2200)
    except RuntimeError as exc:
        return VlmTasteScore(
            motion_snappiness=4,
            framing_balance=4,
            text_legibility=4,
            passed=True,
            critique=f"Layer B VLM skipped ({exc})",
            skipped=True,
        )

    vlm_model = os.environ.get("OLLAMA_VLM_MODEL", "qwen2.5vl:3b")
    with _ephemeral_ollama_server(os.environ.get("OLLAMA_HOST")) as base_url:
        payload = {
            "model": vlm_model,
            "stream": False,
            "keep_alive": 0,
            "format": "json",
            "options": {"temperature": 0.1, "num_ctx": 2048, "num_predict": 220},
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                    "images": [img_b64],
                }
            ],
        }
        resp = httpx.post(f"{base_url}/api/chat", json=payload, timeout=120.0)
        resp.raise_for_status()
        content = str(resp.json().get("message", {}).get("content", "{}"))
        return _parse_vlm_taste_json(content)


def apply_surgical_skill_override(
    skill_dict: dict[str, Any],
    beat_duration_ms: int,
    pan_scale: float = 0.5,
    max_stage_x: float = 64.0,
    min_stage_y: float = -16.0,
    max_stage_y: float = 64.0,
) -> tuple[dict[str, Any], str]:
    """
    Layer C: Return a mutated copy of a timeline-embedded EditingSkill (never mutating disk skill.json).
    Clamps into the effective TechReelV2 runtime stage window BEFORE attenuating by pan_scale so
    re-renders visibly center framing (e.g. -360 -> clamped -64 -> attenuated -32px) rather than
    re-saturating the runtime clamp. Also softens extreme scale excursions and fits beat duration.
    """
    patched = copy.deepcopy(skill_dict)
    transforms = patched.get("transforms", [])
    changes: list[str] = []

    for prop in ("x", "y"):
        prop_items = [t for t in transforms if t.get("property") == prop]
        if not prop_items:
            continue
        ordered = sorted(prop_items, key=lambda t: int(t.get("delay_ms", 0)))
        origin = float(ordered[0].get("from_val", 0.0))
        abs_origin = abs(origin) >= 480.0
        for tr in prop_items:
            for k in ("from_val", "to_val"):
                raw_v = float(tr.get(k, 0.0))
                rel = (raw_v - origin) if abs_origin else raw_v
                if prop == "x":
                    eff = max(-max_stage_x, min(max_stage_x, rel))
                    scaled = eff * pan_scale
                else:
                    eff = max(min_stage_y, min(max_stage_y, rel))
                    scaled = max(min_stage_y, eff * pan_scale)
                tr[k] = round((origin + scaled) if abs_origin else scaled, 2)
        changes.append(f"{prop} effective_pan *{pan_scale:.2f}")

    scale_items = [t for t in transforms if t.get("property") == "scale"]
    for tr in scale_items:
        for k in ("from_val", "to_val"):
            s = float(tr.get(k, 1.0))
            eff_s = max(0.85, min(1.25, s))
            soft_s = 1.0 + (eff_s - 1.0) * max(0.5, pan_scale)
            tr[k] = round(soft_s, 3)
    if scale_items:
        changes.append("scale softened toward 1.0")

    # Guarantee total skill duration fits cleanly inside 88% of actual beat duration
    max_allowed_ms = max(400, int(beat_duration_ms * 0.88))
    cur_span = max((int(t.get("delay_ms", 0)) + int(t.get("duration_ms", 0)) for t in transforms), default=0)
    if cur_span > max_allowed_ms and cur_span > 0:
        ratio = max_allowed_ms / float(cur_span)
        for tr in transforms:
            tr["delay_ms"] = max(0, int(round(int(tr.get("delay_ms", 0)) * ratio)))
            tr["duration_ms"] = max(120, int(round(int(tr.get("duration_ms", 120)) * ratio)))
        changes.append(f"duration scaled to fit {max_allowed_ms}ms")

    # Validate via EditingSkill before writing back
    patched.pop("_stage_attenuated", None)
    EditingSkill.model_validate(patched)
    return patched, "; ".join(changes) or "validated unchanged"


def audit_rendered_skills(
    timeline_path: Path,
    rendered_mp4: Path,
    skills_dir: Path = DEFAULT_SKILLS_DIR,
    rerender_fn: Optional[Callable[[], None]] = None,
    vlm_caller: Optional[Callable[[Path, str], str]] = None,
    run_vlm: bool = True,
) -> list[VisualSkillAudit]:
    """
    Run Phase 4 Layer A + B visual skill critic across all skill-bearing beats in timeline.json.
    If any beat fails and rerender_fn is provided, apply Layer C override to timeline.json ONLY and re-render once.
    """
    timeline = json.loads(timeline_path.read_text(encoding="utf-8"))
    embedded_skills: dict[str, dict[str, Any]] = timeline.get("skills", {})
    out_dir = timeline_path.parent
    audits: list[VisualSkillAudit] = []
    any_override = False

    def _run_pass(pass_label: str) -> list[VisualSkillAudit]:
        pass_audits: list[VisualSkillAudit] = []
        for beat in timeline.get("beats", []):
            sid = beat.get("skill_id")
            if not sid or sid not in embedded_skills:
                continue
            skill_dict = embedded_skills[sid]
            layer_a = evaluate_layer_a_trajectory(rendered_mp4, beat, skill_dict)

            ref_mp4 = skills_dir / sid / "reference_after.mp4"
            strip_path: Optional[Path] = None
            layer_b: Optional[VlmTasteScore] = None
            if ref_mp4.is_file():
                strip_path = build_before_after_strip(
                    rendered_mp4,
                    beat,
                    ref_mp4,
                    out_dir / f"skill_strip_beat_{beat['id']}_{pass_label}.jpg",
                )
                if run_vlm:
                    layer_b = evaluate_layer_b_vlm_taste(strip_path, sid, int(beat["id"]), vlm_caller=vlm_caller)

            beat_passed = layer_a.passed and (layer_b.passed if layer_b is not None else True)
            pass_audits.append(
                VisualSkillAudit(
                    beat_id=int(beat["id"]),
                    skill_id=sid,
                    strip_path=strip_path,
                    layer_a=layer_a,
                    layer_b=layer_b,
                    passed=beat_passed,
                )
            )
        return pass_audits

    audits = _run_pass("p1")
    for audit in audits:
        if audit.passed:
            continue
        beat = next(b for b in timeline["beats"] if int(b["id"]) == audit.beat_id)
        beat_dur = int(beat["end_ms"]) - int(beat["start_ms"])
        pan_scale = audit.layer_b.suggested_pan_scale if audit.layer_b is not None else 0.5
        patched_skill, summary = apply_surgical_skill_override(
            embedded_skills[audit.skill_id],
            beat_duration_ms=beat_dur,
            pan_scale=pan_scale,
        )
        embedded_skills[audit.skill_id] = patched_skill
        audit.override_applied = True
        audit.override_summary = summary
        any_override = True

    if any_override:
        timeline["skills"] = embedded_skills
        timeline_path.write_text(json.dumps(timeline, indent=2), encoding="utf-8")
        if rerender_fn is not None:
            rerender_fn()
            audits_p2 = _run_pass("p2")
            for idx, p2 in enumerate(audits_p2):
                p2.override_applied = audits[idx].override_applied
                p2.override_summary = audits[idx].override_summary
                p2.initial_layer_b = audits[idx].layer_b
            return audits_p2

    return audits


@dataclass
class DeadFrameReport:
    beat_id: int
    windows_checked: int
    frozen_windows: int
    frozen_fraction: float
    max_consecutive_frozen: int
    localized_spikes: int = 0
    interior_blank_ratio: float = 0.0
    window_mads: list[float] = field(default_factory=list)
    passed: bool = True
    reason: Optional[str] = None


def compute_interior_blank_tile_ratio(frame_rgb: np.ndarray) -> float:
    """
    Partition the central interior stage (y in [22%, 82%], x in [8%, 92%]) into a 4x3 grid
    and return the fraction of tiles that are empty flat fill (std <= 4.0 and edge_mean <= 1.2).
    """
    h, w = frame_rgb.shape[:2]
    y0, y1 = max(0, int(round(h * 0.22))), min(h, int(round(h * 0.82)))
    x0, x1 = max(0, int(round(w * 0.08))), min(w, int(round(w * 0.92)))
    roi = frame_rgb[y0:y1, x0:x1]
    if roi.shape[0] < 16 or roi.shape[1] < 16:
        return 0.0
    gray = roi.mean(axis=2, dtype=np.float32)
    rows, cols = 4, 3
    empty_tiles = 0
    total_tiles = rows * cols
    rh = max(4, gray.shape[0] // rows)
    cw = max(4, gray.shape[1] // cols)
    for r in range(rows):
        for c in range(cols):
            tile = gray[r * rh : min(gray.shape[0], (r + 1) * rh), c * cw : min(gray.shape[1], (c + 1) * cw)]
            if tile.shape[0] < 2 or tile.shape[1] < 2:
                empty_tiles += 1
                continue
            std = float(np.std(tile))
            gx = float(np.mean(np.abs(tile[:, 1:] - tile[:, :-1])))
            gy = float(np.mean(np.abs(tile[1:, :] - tile[:-1, :])))
            if std <= 4.0 and (gx + gy) <= 1.2:
                empty_tiles += 1
    return empty_tiles / total_tiles


def evaluate_dead_frame_continuity_frames(
    beat_id: int,
    frames: list[np.ndarray],
    caption_mask_ratio: float = 0.18,
    check_interior_density: bool = True,
) -> DeadFrameReport:
    """
    Gate 2: Evaluate sequential 0.5s window motion energy with the top 18% Caption Zone masked out.
    Rejects:
      - >35% frozen windows or >=3 consecutive frozen windows
      - Pure global ambient-drift loops lacking >=2 localized state-change spikes (sub-region MAD > 2.5x drift baseline)
      - Hollow/empty interior stages where >65% of interior 4x3 tiles lack visual structure
    """
    if len(frames) < 2:
        return DeadFrameReport(
            beat_id=beat_id,
            windows_checked=0,
            frozen_windows=0,
            frozen_fraction=0.0,
            max_consecutive_frozen=0,
            passed=True,
        )

    h, w = frames[0].shape[:2]
    mask_y = min(h - 4, max(0, int(round(h * caption_mask_ratio))))
    cropped = [f[mask_y:, :, :] for f in frames]
    ch, cw = cropped[0].shape[:2]

    window_mads: list[float] = []
    frozen_flags: list[bool] = []
    localized_spikes = 0

    for idx in range(len(cropped) - 1):
        a = cropped[idx]
        b = cropped[idx + 1]
        mad, flow = compute_motion_energy(a, b)
        window_mads.append(round(mad, 3))
        frozen_flags.append(mad < 0.8 and flow < 0.25)

        # Split stage into 3x2 grid to distinguish localized UI state transitions from uniform global zoom drift
        region_mads: list[float] = []
        r_step = max(2, ch // 3)
        c_step = max(2, cw // 2)
        for rr in range(3):
            for cc in range(2):
                ra = a[rr * r_step : min(ch, (rr + 1) * r_step), cc * c_step : min(cw, (cc + 1) * c_step)]
                rb = b[rr * r_step : min(ch, (rr + 1) * r_step), cc * c_step : min(cw, (cc + 1) * c_step)]
                if ra.size > 0:
                    rmad = float(np.mean(np.abs(ra.astype(np.float32) - rb.astype(np.float32))))
                    region_mads.append(rmad)
        if region_mads:
            med_region = float(np.median(region_mads))
            max_region = max(region_mads)
            if max_region >= max(2.0, med_region * 2.5) and (max_region - med_region) >= 1.5:
                localized_spikes += 1

    windows_checked = len(frozen_flags)
    frozen_windows = sum(1 for x in frozen_flags if x)
    frozen_fraction = frozen_windows / max(1, windows_checked)
    max_streak = 0
    cur_streak = 0
    for is_frozen in frozen_flags:
        if is_frozen:
            cur_streak += 1
            if cur_streak > max_streak:
                max_streak = cur_streak
        else:
            cur_streak = 0

    mid_frame = frames[len(frames) // 2]
    blank_ratio = compute_interior_blank_tile_ratio(mid_frame) if check_interior_density else 0.0
    required_spikes = 2 if windows_checked >= 4 else 1

    reasons: list[str] = []
    if frozen_fraction > 0.35 or max_streak >= 3:
        reasons.append(
            f"frozen windows {frozen_windows}/{windows_checked} ({frozen_fraction * 100:.0f}%, streak={max_streak})"
        )
    if localized_spikes < required_spikes:
        reasons.append(
            f"ambient-drift loophole: only {localized_spikes}/{required_spikes} localized UI motion spikes (mads={window_mads})"
        )
    if check_interior_density and blank_ratio > 0.65:
        reasons.append(
            f"hollow interior stage: {blank_ratio * 100:.0f}% (>65%) empty tiles"
        )

    reason = f"Beat {beat_id} Gate 2 failed: {'; '.join(reasons)}." if reasons else None
    return DeadFrameReport(
        beat_id=beat_id,
        windows_checked=windows_checked,
        frozen_windows=frozen_windows,
        frozen_fraction=round(frozen_fraction, 3),
        max_consecutive_frozen=max_streak,
        localized_spikes=localized_spikes,
        interior_blank_ratio=round(blank_ratio, 3),
        window_mads=window_mads,
        passed=reason is None,
        reason=reason,
    )


def evaluate_beat_continuity(
    video_path: Path,
    beat: dict[str, Any],
    step_ms: int = 500,
    caption_mask_ratio: float = 0.18,
) -> DeadFrameReport:
    """Sample 0.5s windows across [start_ms+150, end_ms-120] and run Gate 2 Dead-Frame Continuity check."""
    start_ms = int(beat["start_ms"])
    end_ms = int(beat["end_ms"])
    if end_ms - start_ms < 700:
        return DeadFrameReport(
            beat_id=int(beat["id"]),
            windows_checked=0,
            frozen_windows=0,
            frozen_fraction=0.0,
            max_consecutive_frozen=0,
            passed=True,
        )
    sample_times: list[float] = []
    t_ms = start_ms + 150
    limit_ms = end_ms - 120
    while t_ms <= limit_ms:
        sample_times.append(t_ms / 1000.0)
        t_ms += step_ms
    if sample_times and (limit_ms / 1000.0 - sample_times[-1]) >= 0.28:
        sample_times.append(limit_ms / 1000.0)

    frames = [sample_video_frame_rgb(video_path, ts) for ts in sample_times]
    return evaluate_dead_frame_continuity_frames(
        beat_id=int(beat["id"]),
        frames=frames,
        caption_mask_ratio=caption_mask_ratio,
    )


def inject_continuity_repair_cues(
    beat: dict[str, Any],
    skills_by_id: dict[str, dict[str, Any]],
) -> bool:
    """Inject evenly spaced Layer-2 micro_cues and ambient camera push skill onto a frozen beat."""
    start_ms = int(beat["start_ms"])
    end_ms = int(beat["end_ms"])
    dur = max(600, end_ms - start_ms)
    shot = str(beat.get("shot_type") or "editorial_card")
    action_by_shot = {
        "mobile_device": "tap_ripple",
        "card_stack": "card_deal",
        "bento_metrics": "tile_spotlight",
        "hero_metric": "gauge_sweep",
        "kinetic_statement": "highlight_sweep",
    }
    action = action_by_shot.get(shot, "tile_spotlight")
    beat["micro_cues"] = [
        {
            "anchor_word": f"auto_cue_{idx+1}",
            "action": action,
            "target_index": idx,
            "sfx_hint": "none",
            "cue_ms": int(round(start_ms + dur * frac)),
        }
        for idx, frac in enumerate((0.20, 0.50, 0.78))
    ]
    if not beat.get("skill_id") and "smooth_zoom_in_v1" in skills_by_id:
        sk = skills_by_id["smooth_zoom_in_v1"]
        sk_span = max(
            (int(t.get("delay_ms", 0)) + int(t.get("duration_ms", 0)) for t in sk.get("transforms", [])),
            default=0,
        )
        if sk_span <= int(dur * 0.92):
            beat["skill_id"] = "smooth_zoom_in_v1"
    return True


def audit_dead_frames_across_timeline(
    timeline_path: Path,
    rendered_mp4: Path,
    skills_dir: Path = DEFAULT_SKILLS_DIR,
    rerender_fn: Optional[Callable[[], None]] = None,
) -> list[DeadFrameReport]:
    """Run Gate 2 Caption-Masked Dead-Frame Continuity across ALL beats; repair & re-render once if frozen."""
    timeline = json.loads(timeline_path.read_text(encoding="utf-8"))
    embedded_skills: dict[str, dict[str, Any]] = timeline.get("skills", {})

    # Pre-load smooth_zoom_in_v1 if available so Layer C can inject ambient motion onto bare frozen beats
    available_smooth = skills_dir / "smooth_zoom_in_v1" / "skill.json"
    smooth_dict: dict[str, Any] | None = None
    if available_smooth.is_file():
        smooth_dict = json.loads(available_smooth.read_text(encoding="utf-8"))

    reports = [evaluate_beat_continuity(rendered_mp4, beat) for beat in timeline.get("beats", [])]
    any_repaired = False
    for beat, rep in zip(timeline.get("beats", []), reports):
        if rep.passed:
            continue
        if smooth_dict is not None and "smooth_zoom_in_v1" not in embedded_skills:
            embedded_skills["smooth_zoom_in_v1"] = smooth_dict
        any_repaired = inject_continuity_repair_cues(beat, embedded_skills) or any_repaired

    if any_repaired:
        timeline["skills"] = embedded_skills
        timeline_path.write_text(json.dumps(timeline, indent=2), encoding="utf-8")
        if rerender_fn is not None:
            rerender_fn()
            return [evaluate_beat_continuity(rendered_mp4, beat) for beat in timeline.get("beats", [])]
    return reports


audit_and_refine_rendered_skills = audit_rendered_skills
