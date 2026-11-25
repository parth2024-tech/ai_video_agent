"""Strict Pydantic v2 schema and deterministic validation gate for compiled EditingSkill artifacts."""

from __future__ import annotations

import json
import math
import re
import subprocess
from pathlib import Path
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

EDITING_SKILL_SCHEMA_VERSION = "editing-skill-v1"
CUBIC_BEZIER_RE = re.compile(
    r"^cubic-bezier\(\s*([-+]?\d*\.?\d+)\s*,\s*([-+]?\d*\.?\d+)\s*,\s*([-+]?\d*\.?\d+)\s*,\s*([-+]?\d*\.?\d+)\s*\)$"
)
SNAKE_ID_RE = re.compile(r"^[a-z][a-z0-9_]{2,63}$")


class AudioCue(BaseModel):
    sfx_type: Literal["whoosh", "riser", "hit", "pop", "click", "glitch", "none"]
    offset_ms: int = Field(
        ge=-5000,
        le=5000,
        description="Milliseconds relative to visual trigger (negative = before cut)",
    )
    gain_db: float = Field(default=-14.0, ge=-30.0, le=0.0)


class KeyframeTransform(BaseModel):
    property: Literal["scale", "x", "y", "rotation", "opacity", "blur_px", "crop_y"]
    from_val: float
    to_val: float
    delay_ms: int = Field(
        default=0,
        ge=0,
        le=30000,
        description="Start delay in milliseconds relative to skill trigger (enables multi-phase sequences)",
    )
    duration_ms: int = Field(gt=0, le=5000)
    easing: str = Field(description="CSS cubic-bezier(...) or 'linear' or 'spring'")

    @field_validator("from_val", "to_val")
    @classmethod
    def _validate_finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("Transform numeric values must be finite.")
        return value

    @field_validator("easing")
    @classmethod
    def _validate_easing(cls, value: str) -> str:
        clean = " ".join(value.strip().lower().split())
        if clean in {"linear", "spring"}:
            return clean
        match = CUBIC_BEZIER_RE.match(clean)
        if not match:
            raise ValueError(
                f"Invalid easing '{value}'. Expected 'linear', 'spring', or 'cubic-bezier(x1, y1, x2, y2)'."
            )
        coords = [float(g) for g in match.groups()]
        if not all(math.isfinite(c) for c in coords):
            raise ValueError(f"Non-finite cubic-bezier coordinates in '{value}'.")
        x1, y1, x2, y2 = coords
        if not (0.0 <= x1 <= 1.0 and 0.0 <= x2 <= 1.0):
            raise ValueError(
                f"cubic-bezier x1/x2 control points must lie in [0, 1], got x1={x1}, x2={x2}."
            )
        return f"cubic-bezier({x1:g}, {y1:g}, {x2:g}, {y2:g})"


class EditingSkill(BaseModel):
    schema_version: str = Field(default=EDITING_SKILL_SCHEMA_VERSION)
    skill_id: str = Field(description="snake_case unique identifier, e.g., punch_in_emphasis_v1")
    name: str = Field(min_length=3, max_length=120)
    category: Literal[
        "transition",
        "motion_graphics",
        "kinetic_typography",
        "camera_move",
        "pacing_cut",
        "color_grade",
    ]
    source_url: str = Field(min_length=3)
    source_nle: Literal["premiere", "after_effects", "davinci", "capcut", "final_cut", "other"]

    # Semantic metadata for the Phase 3 Autonomous Director
    narrative_intent: list[str] = Field(min_length=1)
    trigger_condition: str = Field(min_length=5, max_length=320)
    anti_patterns: list[str] = Field(min_length=1)

    # Executable visual + audio parameters
    transforms: list[KeyframeTransform] = Field(min_length=1)
    hold_ms: int = Field(default=0, ge=0, le=30000)
    audio_cues: list[AudioCue] = Field(default_factory=list)

    # Reference clips for the Phase 4 Visual Critic
    before_window_sec: Optional[list[float]] = Field(default=None, description="[start, end]")
    after_window_sec: list[float] = Field(description="[start, end] of the final result preview")

    # Translation hint for Remotion / FFmpeg
    compiler_target: Literal[
        "remotion_spring",
        "remotion_interpolate",
        "ffmpeg_filter",
        "shader_glsl",
    ]
    implementation_notes: str = Field(min_length=5, max_length=1000)

    @field_validator("skill_id")
    @classmethod
    def _validate_skill_id(cls, value: str) -> str:
        clean = value.strip()
        if not SNAKE_ID_RE.match(clean):
            raise ValueError(
                f"skill_id '{value}' must be snake_case matching {SNAKE_ID_RE.pattern}."
            )
        return clean

    @field_validator("narrative_intent", "anti_patterns")
    @classmethod
    def _validate_nonempty_items(cls, items: list[str]) -> list[str]:
        cleaned = [item.strip() for item in items if item and item.strip()]
        if not cleaned:
            raise ValueError("List must contain at least one non-empty item.")
        return cleaned

    @field_validator("before_window_sec")
    @classmethod
    def _validate_before_window(cls, win: Optional[list[float]]) -> Optional[list[float]]:
        if win is None:
            return None
        if len(win) != 2 or not all(math.isfinite(x) for x in win):
            raise ValueError("before_window_sec must be [start, end] finite numbers.")
        start, end = float(win[0]), float(win[1])
        if start < 0.0 or end <= start:
            raise ValueError(f"before_window_sec must satisfy 0 <= start < end, got {win}.")
        return [round(start, 3), round(end, 3)]

    @field_validator("after_window_sec")
    @classmethod
    def _validate_after_window(cls, win: list[float]) -> list[float]:
        if len(win) != 2 or not all(math.isfinite(x) for x in win):
            raise ValueError("after_window_sec must be [start, end] finite numbers.")
        start, end = float(win[0]), float(win[1])
        span = end - start
        if start < 0.0 or not (0.5 <= span <= 15.0):
            raise ValueError(
                f"after_window_sec must have start >= 0 and duration in [0.5, 15.0]s, got {win} (duration={span:.3f}s)."
            )
        return [round(start, 3), round(end, 3)]

    @model_validator(mode="after")
    def _validate_non_noop_transforms(self) -> EditingSkill:
        if not any(abs(t.to_val - t.from_val) > 1e-6 for t in self.transforms):
            raise ValueError(
                "No-op skill rejected: at least one KeyframeTransform must have from_val != to_val."
            )
        has_spring = any(t.easing == "spring" for t in self.transforms)
        if has_spring and self.compiler_target != "remotion_spring":
            raise ValueError(
                f"Transforms using 'spring' easing must set compiler_target='remotion_spring', got '{self.compiler_target}'."
            )
        if not has_spring and self.compiler_target == "remotion_spring":
            raise ValueError(
                "compiler_target='remotion_spring' requires at least one transform with easing='spring' (use 'remotion_interpolate' for cubic-bezier/linear curves)."
            )
        return self


def probe_video_duration(video_path: Path) -> float:
    """Return video container duration in seconds via ffprobe."""
    proc = subprocess.run(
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
        capture_output=True,
        text=True,
        check=True,
    )
    dur = float(proc.stdout.strip())
    if not math.isfinite(dur) or dur <= 0.0:
        raise ValueError(f"Invalid video duration reported by ffprobe: {proc.stdout!r}")
    return dur


def slice_reference_clip(
    video_path: Path,
    start_sec: float,
    end_sec: float,
    out_clip: Path,
) -> Path:
    """Deterministically slice ground-truth reference_after.mp4 and verify via ffprobe."""
    out_clip.parent.mkdir(parents=True, exist_ok=True)
    duration = end_sec - start_sec
    if duration < 0.5 or duration > 15.0:
        raise ValueError(f"Reference clip duration must be 0.5..15.0s, got {duration:.3f}s.")

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-ss",
            f"{start_sec:.3f}",
            "-t",
            f"{duration:.3f}",
            "-i",
            str(video_path),
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-ar",
            "48000",
            "-movflags",
            "+faststart",
            str(out_clip),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    sliced_dur = probe_video_duration(out_clip)
    if sliced_dur < 0.3:
        raise RuntimeError(f"Sliced reference clip too short ({sliced_dur:.3f}s): {out_clip}")
    return out_clip


def validate_and_finalize_skill(
    raw_payload: str | dict[str, Any],
    video_path: Optional[Path] = None,
    reference_out_path: Optional[Path] = None,
    max_video_sec: Optional[float] = None,
) -> EditingSkill:
    """Deterministic validation gate: schema, bounds, non-noop transforms, and clip slicing."""
    if isinstance(raw_payload, str):
        skill = EditingSkill.model_validate_json(raw_payload)
    else:
        skill = EditingSkill.model_validate(raw_payload)

    if max_video_sec is not None:
        if skill.after_window_sec[1] > max_video_sec + 0.25:
            raise ValueError(
                f"after_window_sec end ({skill.after_window_sec[1]}s) exceeds video duration ({max_video_sec:.2f}s)."
            )
        if skill.before_window_sec and skill.before_window_sec[1] > max_video_sec + 0.25:
            raise ValueError(
                f"before_window_sec end ({skill.before_window_sec[1]}s) exceeds video duration ({max_video_sec:.2f}s)."
            )

    if video_path is not None and reference_out_path is not None:
        slice_reference_clip(
            video_path=video_path,
            start_sec=skill.after_window_sec[0],
            end_sec=skill.after_window_sec[1],
            out_clip=reference_out_path,
        )

    return skill


def export_skill_json_schema(out_path: Path) -> Path:
    """Write EditingSkill JSON Schema cleanly to disk."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(EditingSkill.model_json_schema(), indent=2) + "\n",
        encoding="utf-8",
    )
    return out_path


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Export EditingSkill JSON schema.")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).resolve().with_name("editing_skill.schema.json"),
    )
    args = parser.parse_args()
    export_skill_json_schema(args.out)
    print(f"Wrote EditingSkill JSON schema to {args.out}")
