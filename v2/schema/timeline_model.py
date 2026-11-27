"""Single Source of Truth Pydantic v2 schema for the v2 video timeline contract."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from v2.skills_compiler.skill_schema import EditingSkill


class SafeZone(BaseModel):
    model_config = ConfigDict(extra="forbid")

    top: int = Field(..., ge=0)
    bottom: int = Field(..., le=1920)
    left: int = Field(..., ge=0)
    right: int = Field(..., le=1080)


class ScreenLine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(..., max_length=48)
    detail: str = Field(..., max_length=72)
    tone: Literal["cyan", "emerald", "amber", "rose", "slate"]


class Screen(BaseModel):
    model_config = ConfigDict(extra="forbid")

    window_title: str = Field(..., min_length=1, max_length=64)
    mode: Literal[
        "terminal_remotes",
        "cloud_transfer",
        "finder_mount",
        "crypt_vault",
        "backup_check",
        "cta_dm",
    ]
    command: str = Field(..., max_length=96)
    prompt: Optional[str] = Field(default=None, max_length=24)
    subtitle: Optional[str] = Field(default=None, max_length=96)
    metric_label: Optional[str] = Field(default=None, max_length=48)
    metric_value: Optional[str] = Field(default=None, max_length=48)
    progress_pct: Optional[float] = Field(default=None, ge=0, le=100)
    lines: list[ScreenLine]


class Notification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., max_length=48)
    body: str = Field(..., max_length=72)


ShotTypeLiteral = Literal[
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


MicroCueActionLiteral = Literal[
    "tap_ripple",
    "card_deal",
    "tile_spotlight",
    "gauge_sweep",
    "scroll_to_item",
    "badge_pop",
    "highlight_sweep",
]


class MicroCue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    anchor_word: str = Field(..., min_length=1, max_length=48)
    action: MicroCueActionLiteral
    target_index: int = Field(default=0, ge=0, le=8)
    sfx_hint: Literal["soft_tap", "ui_pop", "tick", "none"] = "none"
    cue_ms: Optional[int] = Field(default=None, ge=0)


class VideoStyleSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    style_id: str = Field(..., pattern=r"^[a-z][a-z0-9_]{2,63}$")
    name: str = Field(..., min_length=3, max_length=120)
    surface_polarity: Literal["dark", "light", "warm_paper"] = "dark"
    background_hex: str = Field(..., pattern=r"^#[0-9a-fA-F]{6}$")
    surface_card_hex: str = Field(..., pattern=r"^#[0-9a-fA-F]{6}$")
    surface_border_hex: str = Field(..., pattern=r"^#[0-9a-fA-F]{6}$")
    text_primary_hex: str = Field(..., pattern=r"^#[0-9a-fA-F]{6}$")
    text_muted_hex: str = Field(..., pattern=r"^#[0-9a-fA-F]{6}$")
    backdrop_texture: Literal[
        "none",
        "subtle_grid",
        "dot_grid",
        "paper_grain",
        "blueprint_grid",
        "radial_glow",
        "soft_mesh",
    ] = "radial_glow"
    font_family_heading: Literal["sans", "serif", "mono"] = "sans"
    caption_style: Literal[
        "figma_box",
        "marker_highlight",
        "word_pop_block",
        "minimal_underline",
        "clean_subtitle",
        "brutalist_sticker",
    ] = "figma_box"
    caption_uppercase: bool = False
    card_border_px: int = Field(default=1, ge=1, le=6)
    card_shadow_style: Literal["soft", "hard_offset", "glass", "none"] = "soft"
    callout_skin: Literal[
        "notification_pill",
        "stat_badge",
        "editorial_footnote",
        "brutalist_sticker",
        "glass_chip",
        "none",
    ] = "notification_pill"
    transition_style: Literal[
        "spring_cut",
        "slide_wipe",
        "radial_mask",
        "cross_zoom_blur",
        "card_shuffle",
    ] = "spring_cut"
    letterbox_bars: bool = False
    default_easing: str = Field(default="cubic-bezier(0.16, 1, 0.3, 1)")


class Beat(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int = Field(..., ge=1)
    start_ms: int = Field(..., ge=0)
    end_ms: int = Field(..., ge=1)
    eyebrow: str = Field(..., min_length=1, max_length=40)
    shot_type: ShotTypeLiteral
    camera_mode: Literal[
        "HERO_ISOMETRIC",
        "SCREEN_FOCUS",
        "KEYBOARD_MACRO",
        "WIDE_DESK",
    ]
    accent_color: str = Field(..., pattern=r"^#[0-9a-fA-F]{6}$")
    display_text: str = Field(..., min_length=1, max_length=140)
    spoken_text: str = Field(..., min_length=1, max_length=240)
    highlight_phrase: str = Field(..., min_length=1)
    notification: Optional[Notification] = None
    screen: Screen
    skill_id: Optional[str] = Field(default=None, pattern=r"^[a-z][a-z0-9_]{2,63}$")
    micro_cues: list[MicroCue] = Field(default_factory=list)
    show_callout: bool = Field(default=True)
    surface_mode: Literal["default", "inverted"] = Field(default="default")


class WordTiming(BaseModel):
    model_config = ConfigDict(extra="forbid")

    word: str = Field(..., min_length=1)
    start_ms: int = Field(..., ge=0)
    end_ms: int = Field(..., ge=1)
    beat_id: int = Field(..., ge=1)
    emphasis: bool = Field(default=False)


class SfxEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal[
        "keystroke",
        "ui_pop",
        "whoosh_in",
        "notify_chime",
        "success_tick",
    ]
    at_ms: int = Field(..., ge=0)
    gain_db: float = Field(..., ge=-48, le=6)


class VideoTimelineV2(BaseModel):
    """Canonical timeline manifest for the v2 Remotion + Audio/NVENC pipeline."""

    model_config = ConfigDict(extra="forbid", title="VideoTimelineV2")

    version: Literal["2.0"]
    topic: str = Field(..., min_length=1)
    fps: Literal[30, 60]
    width: Literal[1080]
    height: Literal[1920]
    duration_ms: int = Field(..., ge=500)
    safe_zone: SafeZone
    beats: list[Beat] = Field(..., min_length=1)
    words: list[WordTiming]
    sfx_events: list[SfxEvent]
    skills: dict[str, EditingSkill] = Field(default_factory=dict)
    style: Optional[VideoStyleSpec] = None


def export_json_schema(out_path: Path) -> str:
    schema = VideoTimelineV2.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = "https://ai-video-agent.local/schemas/timeline.schema.json"
    rendered = json.dumps(schema, indent=2) + "\n"
    out_path.write_text(rendered, encoding="utf-8")
    return rendered


def main() -> None:
    parser = argparse.ArgumentParser(description="Export canonical timeline.schema.json from Pydantic v2")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).resolve().parent / "timeline.schema.json",
    )
    args = parser.parse_args()
    export_json_schema(args.out)
    print(f"✅ Exported canonical JSON Schema -> {args.out}")


if __name__ == "__main__":
    main()
