"""Strict Pydantic v2 schema and WCAG deterministic gate for Video Creation Style Profiles."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from v2.skills_compiler.skill_schema import (
    CUBIC_BEZIER_RE,
    SNAKE_ID_RE,
    slice_reference_clip,
)

VIDEO_STYLE_SCHEMA_VERSION = "video-style-v1"
HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
BANNED_PURPLE_HEX = {"#6366F1", "#7C3AED", "#8B5CF6", "#A855F7", "#9333EA", "#4F46E5"}

SurfacePolarity = Literal["dark", "light", "warm_paper"]
BackdropTexture = Literal[
    "none",
    "subtle_grid",
    "dot_grid",
    "paper_grain",
    "blueprint_grid",
    "radial_glow",
    "soft_mesh",
]
HeadingFont = Literal["sans", "serif", "mono"]
CaptionTreatment = Literal[
    "figma_box",
    "marker_highlight",
    "word_pop_block",
    "minimal_underline",
    "clean_subtitle",
    "brutalist_sticker",
]
CardShadowStyle = Literal["soft", "hard_offset", "glass", "none"]
CalloutSkin = Literal[
    "notification_pill",
    "stat_badge",
    "editorial_footnote",
    "brutalist_sticker",
    "glass_chip",
    "none",
]
TransitionStyle = Literal[
    "spring_cut",
    "slide_wipe",
    "radial_mask",
    "cross_zoom_blur",
    "card_shuffle",
]
PacingProfile = Literal["measured_editorial", "snappy_modern", "fast_kinetic", "silky_minimal"]
ShotPrimitive = Literal[
    "laptop_3d",
    "mobile_device",
    "kinetic_hook",
    "flow_diagram",
    "editorial_card",
    "bento_metrics",
    "split_compare",
    "card_stack",
    "hero_metric",
    "kinetic_statement",
]
SkillCategory = Literal[
    "transition",
    "motion_graphics",
    "kinetic_typography",
    "camera_move",
    "pacing_cut",
    "color_grade",
]


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    clean = hex_color.lstrip("#")
    return (int(clean[0:2], 16), int(clean[2:4], 16), int(clean[4:6], 16))


def _srgb_to_linear(c8: int) -> float:
    c = c8 / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def relative_luminance(hex_color: str) -> float:
    r, g, b = _hex_to_rgb(hex_color)
    return (
        0.2126 * _srgb_to_linear(r)
        + 0.7152 * _srgb_to_linear(g)
        + 0.0722 * _srgb_to_linear(b)
    )


def contrast_ratio(hex_a: str, hex_b: str) -> float:
    la = relative_luminance(hex_a)
    lb = relative_luminance(hex_b)
    hi = max(la, lb)
    lo = min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


class VideoStyleProfile(BaseModel):
    schema_version: str = Field(default=VIDEO_STYLE_SCHEMA_VERSION)
    style_id: str = Field(description="snake_case identifier, e.g., vox_editorial_paper_v1")
    name: str = Field(min_length=3, max_length=120)
    source_url: str = Field(min_length=3)
    source_creator: str = Field(min_length=2, max_length=100)

    # Director routing & anti-slop guardrails
    best_for: list[str] = Field(min_length=1)
    anti_patterns: list[str] = Field(min_length=1)

    # Palette & Surface
    surface_polarity: SurfacePolarity
    background_hex: str
    surface_card_hex: str
    surface_border_hex: str
    text_primary_hex: str
    text_muted_hex: str
    accent_palette: list[str] = Field(min_length=2, max_length=6)
    backdrop_texture: BackdropTexture

    # Typography, Captions & Chrome Skins
    font_family_heading: HeadingFont
    caption_style: CaptionTreatment
    caption_uppercase: bool = False
    card_border_px: int = Field(default=1, ge=1, le=6)
    card_shadow_style: CardShadowStyle = "soft"
    callout_skin: CalloutSkin = "notification_pill"
    transition_style: TransitionStyle = "spring_cut"

    # Composition, Pacing & Skill Affinity
    preferred_shot_mix: list[ShotPrimitive] = Field(min_length=2, max_length=6)
    pacing_profile: PacingProfile
    preferred_skill_categories: list[SkillCategory] = Field(min_length=1)
    default_easing: str = Field(default="cubic-bezier(0.16, 1, 0.3, 1)")
    letterbox_bars: bool = False

    # Reference clip from tutorial demonstration
    after_window_sec: list[float] = Field(description="[start, end] reference window")
    implementation_notes: str = Field(min_length=5, max_length=1000)

    @field_validator("style_id")
    @classmethod
    def _validate_style_id(cls, value: str) -> str:
        clean = value.strip()
        if not SNAKE_ID_RE.match(clean):
            raise ValueError(f"style_id '{value}' must be snake_case matching {SNAKE_ID_RE.pattern}.")
        if clean.startswith(("video_title", "creator_style", "example_")):
            raise ValueError(f"style_id '{value}' is a prompt placeholder; use a descriptive style name.")
        return clean

    @field_validator("best_for", "anti_patterns")
    @classmethod
    def _validate_nonempty_str_list(cls, items: list[str]) -> list[str]:
        cleaned = [item.strip() for item in items if item and item.strip()]
        if not cleaned:
            raise ValueError("List must contain at least one non-empty item.")
        return cleaned

    @field_validator(
        "background_hex",
        "surface_card_hex",
        "surface_border_hex",
        "text_primary_hex",
        "text_muted_hex",
    )
    @classmethod
    def _validate_hex(cls, value: str) -> str:
        up = value.strip().upper()
        if not HEX_COLOR_RE.match(up):
            raise ValueError(f"Invalid hex color '{value}'; expected #RRGGBB.")
        if up in BANNED_PURPLE_HEX:
            raise ValueError(f"Banned AI-slop purple hex '{up}' is forbidden.")
        return up

    @field_validator("accent_palette")
    @classmethod
    def _validate_accents(cls, items: list[str]) -> list[str]:
        out: list[str] = []
        for item in items:
            up = item.strip().upper()
            if not HEX_COLOR_RE.match(up):
                raise ValueError(f"Invalid accent hex '{item}'; expected #RRGGBB.")
            if up in BANNED_PURPLE_HEX:
                raise ValueError(f"Banned AI-slop purple accent '{up}' is forbidden.")
            if up not in out:
                out.append(up)
        if len(out) < 2:
            raise ValueError("accent_palette must contain at least 2 distinct valid hex colors.")
        return out

    @field_validator("default_easing")
    @classmethod
    def _validate_easing(cls, value: str) -> str:
        clean = " ".join(value.strip().lower().split())
        if clean in {"linear", "spring"}:
            return clean
        match = CUBIC_BEZIER_RE.match(clean)
        if not match:
            raise ValueError(
                f"Invalid default_easing '{value}'. Expected 'linear', 'spring', or 'cubic-bezier(x1,y1,x2,y2)'."
            )
        coords = [float(g) for g in match.groups()]
        if not all(math.isfinite(c) for c in coords):
            raise ValueError("Non-finite cubic-bezier values.")
        x1, y1, x2, y2 = coords
        if not (0.0 <= x1 <= 1.0 and 0.0 <= x2 <= 1.0):
            raise ValueError(f"cubic-bezier x1/x2 must lie in [0,1], got ({x1}, {x2}).")
        return f"cubic-bezier({x1:g}, {y1:g}, {x2:g}, {y2:g})"

    @field_validator("after_window_sec")
    @classmethod
    def _validate_after_window(cls, win: list[float]) -> list[float]:
        if len(win) != 2 or not all(math.isfinite(x) for x in win):
            raise ValueError("after_window_sec must be [start, end] finite numbers.")
        start, end = float(win[0]), float(win[1])
        span = end - start
        if start < 0.0 or not (0.5 <= span <= 15.0):
            raise ValueError(
                f"after_window_sec must have start >= 0 and duration in [0.5, 15.0]s, got {win}."
            )
        return [round(start, 3), round(end, 3)]

    @model_validator(mode="after")
    def _validate_wcag_and_polarity(self) -> VideoStyleProfile:
        bg_lum = relative_luminance(self.background_hex)
        if self.surface_polarity == "dark" and bg_lum > 0.25:
            raise ValueError(
                f"surface_polarity='dark' requires dark background_hex (lum <= 0.25), got {self.background_hex} (lum={bg_lum:.3f})."
            )
        if self.surface_polarity in {"light", "warm_paper"} and bg_lum < 0.55:
            raise ValueError(
                f"surface_polarity='{self.surface_polarity}' requires light background_hex (lum >= 0.55), got {self.background_hex} (lum={bg_lum:.3f})."
            )
        cr_bg = contrast_ratio(self.text_primary_hex, self.background_hex)
        cr_card = contrast_ratio(self.text_primary_hex, self.surface_card_hex)
        if cr_bg < 4.5 or cr_card < 4.5:
            raise ValueError(
                f"WCAG AA failure: text_primary_hex ({self.text_primary_hex}) needs >=4.5:1 against background ({cr_bg:.2f}) and card ({cr_card:.2f})."
            )
        cr_muted = contrast_ratio(self.text_muted_hex, self.background_hex)
        if cr_muted < 3.0:
            raise ValueError(
                f"WCAG contrast failure: text_muted_hex ({self.text_muted_hex}) needs >=3.0:1 against background ({cr_muted:.2f})."
            )
        low_accents = [
            acc for acc in self.accent_palette if contrast_ratio(acc, self.background_hex) < 2.1
        ]
        if low_accents:
            raise ValueError(
                f"Accent visibility failure: accents {low_accents} have <2.1:1 contrast against background {self.background_hex}."
            )
        return self


def validate_and_finalize_style(
    raw_payload: str | dict[str, Any],
    video_path: Optional[Path] = None,
    reference_out_path: Optional[Path] = None,
    max_video_sec: Optional[float] = None,
) -> VideoStyleProfile:
    """Validate VideoStyleProfile JSON and optionally slice its grounded reference clip."""
    if isinstance(raw_payload, str):
        style = VideoStyleProfile.model_validate_json(raw_payload)
    else:
        style = VideoStyleProfile.model_validate(raw_payload)

    if max_video_sec is not None and style.after_window_sec[1] > max_video_sec + 0.25:
        raise ValueError(
            f"after_window_sec end ({style.after_window_sec[1]}s) exceeds video duration ({max_video_sec:.2f}s)."
        )

    if video_path is not None and reference_out_path is not None:
        slice_reference_clip(
            video_path=video_path,
            start_sec=style.after_window_sec[0],
            end_sec=style.after_window_sec[1],
            out_clip=reference_out_path,
        )
    return style


def export_style_json_schema(out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(VideoStyleProfile.model_json_schema(), indent=2) + "\n",
        encoding="utf-8",
    )
    return out_path
