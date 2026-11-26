"""Style Indexer & Retriever bridging learned VideoStyleProfiles to the Director & Script Planner."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Optional

from v2.skills_compiler.style_schema import VideoStyleProfile

DEFAULT_STYLES_DIR = Path(__file__).resolve().parents[1] / "styles"
BUILTIN_DEFAULT_STYLE_ID = "dark_macbook_studio_v1"


def builtin_dark_studio_style() -> VideoStyleProfile:
    """Fallback style matching the classic v2 dark MacBook + terminal studio palette."""
    return VideoStyleProfile(
        style_id=BUILTIN_DEFAULT_STYLE_ID,
        name="Dark Tech MacBook Studio",
        source_url="builtin://dark_macbook_studio_v1",
        source_creator="v2 Core Studio",
        best_for=["cli", "developer tools", "terminal", "open-source github repos"],
        anti_patterns=[
            "Avoid using this single dark terminal style for every video topic or non-CLI explainers."
        ],
        surface_polarity="dark",
        background_hex="#090B10",
        surface_card_hex="#0B101A",
        surface_border_hex="#1E293B",
        text_primary_hex="#F8FAFC",
        text_muted_hex="#94A3B8",
        accent_palette=["#00F0FF", "#10B981", "#38BDF8", "#FBBF24", "#FB7185"],
        backdrop_texture="radial_glow",
        font_family_heading="sans",
        caption_style="figma_box",
        caption_uppercase=False,
        preferred_shot_mix=["kinetic_hook", "flow_diagram", "laptop_3d"],
        pacing_profile="snappy_modern",
        preferred_skill_categories=["motion_graphics", "camera_move", "transition"],
        default_easing="cubic-bezier(0.16, 1, 0.3, 1)",
        letterbox_bars=False,
        after_window_sec=[0.0, 5.0],
        implementation_notes="Classic dark radial studio with 3D MacBook stage, Figma selection box captions, and cyan/emerald telemetry.",
    )


def load_compiled_styles(
    styles_dir: Optional[Path] = None,
    include_builtin_fallback: bool = True,
) -> dict[str, VideoStyleProfile]:
    """Read and Pydantic-validate every style directory under v2/styles/*/style.json."""
    root = styles_dir or DEFAULT_STYLES_DIR
    registry: dict[str, VideoStyleProfile] = {}
    if root.exists() and root.is_dir():
        for entry in sorted(root.iterdir(), key=lambda p: p.name):
            if not entry.is_dir():
                continue
            style_path = entry / "style.json"
            if not style_path.is_file():
                continue
            style = VideoStyleProfile.model_validate_json(style_path.read_text(encoding="utf-8"))
            registry[style.style_id] = style
    if include_builtin_fallback and BUILTIN_DEFAULT_STYLE_ID not in registry:
        registry[BUILTIN_DEFAULT_STYLE_ID] = builtin_dark_studio_style()
    return registry


def build_style_prompt_cards(
    styles: Optional[dict[str, VideoStyleProfile]] = None,
    styles_dir: Optional[Path] = None,
) -> list[dict[str, Any]]:
    """Build compact prompt summaries of available learned video creation styles."""
    loaded = styles if styles is not None else load_compiled_styles(styles_dir)
    return [
        {
            "style_id": sid,
            "name": st.name,
            "polarity": st.surface_polarity,
            "caption_style": st.caption_style,
            "heading_font": st.font_family_heading,
            "pacing": st.pacing_profile,
            "best_for": list(st.best_for[:4]),
            "preferred_shot_mix": list(st.preferred_shot_mix),
            "accents": list(st.accent_palette[:4]),
        }
        for sid, st in loaded.items()
    ]


def format_styles_for_director(
    styles: Optional[dict[str, VideoStyleProfile]] = None,
    styles_dir: Optional[Path] = None,
) -> str:
    cards = build_style_prompt_cards(styles=styles, styles_dir=styles_dir)
    return json.dumps(cards, separators=(",", ":"))


def select_style_for_topic(
    topic_text: str,
    requested_style: Optional[str] = None,
    styles_dir: Optional[Path] = None,
    avoid_style_id: Optional[str] = None,
) -> VideoStyleProfile:
    """Deterministically pick an explicit style or match the best diverse learned style to the topic."""
    styles = load_compiled_styles(styles_dir)
    if requested_style and requested_style != "auto":
        if requested_style not in styles:
            raise ValueError(
                f"Unknown style '{requested_style}'. Available styles: {sorted(styles.keys())}"
            )
        return styles[requested_style]

    candidates = [s for sid, s in styles.items() if sid != avoid_style_id] or list(styles.values())
    learned_candidates = [s for s in candidates if not s.source_url.startswith("builtin://")]
    pool = learned_candidates if learned_candidates else candidates

    low = topic_text.lower()
    scored: list[tuple[int, int, VideoStyleProfile]] = []
    for st in pool:
        keyword_hits = sum(
            2
            for tag in st.best_for
            for tok in tag.lower().split()
            if len(tok) >= 3 and tok in low
        )
        # Stable tie-breaker hashed on topic + style_id so varied topics pick varied styles instead of collapsing onto one
        digest = hashlib.sha256(f"{low}:{st.style_id}".encode("utf-8")).digest()
        tie_break = int.from_bytes(digest[:4], "big")
        scored.append((keyword_hits, tie_break, st))

    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return scored[0][2]
