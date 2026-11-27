"""Style Indexer & Domain-Aware Router bridging Design Archetypes & learned styles to the Director."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Optional

from v2.skills_compiler.style_schema import VideoStyleProfile

DEFAULT_STYLES_DIR = Path(__file__).resolve().parents[1] / "styles"
BUILTIN_DEFAULT_STYLE_ID = "dev_macbook_3d"

ARCHETYPE_ALIASES = {
    "dark_macbook_studio_v1": "dev_macbook_3d",
}


def builtin_design_archetypes() -> dict[str, VideoStyleProfile]:
    """Five contrast-verified design systems spanning developer, editorial, mobile, data bento, and brutalist aesthetics."""
    presets = [
        VideoStyleProfile(
            style_id="dev_macbook_3d",
            name="Dark Developer Hardware",
            source_url="builtin://dev_macbook_3d",
            source_creator="Design Archetype 1",
            best_for=["cli", "rust", "go", "terminal", "compiler", "grep", "docker", "linux", "sdk"],
            anti_patterns=[
                "Never use dark terminal hardware on consumer fintech or history explainers."
            ],
            surface_polarity="dark",
            background_hex="#090B10",
            surface_card_hex="#0B101A",
            surface_border_hex="#1E293B",
            text_primary_hex="#F8FAFC",
            text_muted_hex="#94A3B8",
            accent_palette=["#00F0FF", "#10B981", "#38BDF8", "#FBBF24", "#FB7185"],
            backdrop_texture="dot_grid",
            font_family_heading="mono",
            caption_style="figma_box",
            caption_uppercase=False,
            card_border_px=1,
            card_shadow_style="soft",
            callout_skin="notification_pill",
            transition_style="spring_cut",
            preferred_shot_mix=["kinetic_hook", "flow_diagram", "laptop_3d"],
            pacing_profile="snappy_modern",
            preferred_skill_categories=["motion_graphics", "camera_move", "transition"],
            default_easing="cubic-bezier(0.16, 1, 0.3, 1)",
            letterbox_bars=False,
            after_window_sec=[0.0, 5.0],
            implementation_notes="Obsidian dot-grid stage with 3D MacBook Pro, Figma selection box captions, and terminal notification pill.",
        ),
        VideoStyleProfile(
            style_id="editorial_kinetic",
            name="Warm Editorial & Kinetic Paper",
            source_url="builtin://editorial_kinetic",
            source_creator="Design Archetype 2",
            best_for=["explainer", "education", "history", "guide", "essay", "concept", "reverse", "architecture"],
            anti_patterns=[
                "Zero device hardware frames on paper editorial essays."
            ],
            surface_polarity="warm_paper",
            background_hex="#FAF8F5",
            surface_card_hex="#FFFDF8",
            surface_border_hex="#D6CCBC",
            text_primary_hex="#18181B",
            text_muted_hex="#52525B",
            accent_palette=["#D97706", "#0F766E", "#BE123C"],
            backdrop_texture="paper_grain",
            font_family_heading="serif",
            caption_style="marker_highlight",
            caption_uppercase=False,
            card_border_px=1,
            card_shadow_style="soft",
            callout_skin="editorial_footnote",
            transition_style="slide_wipe",
            preferred_shot_mix=["kinetic_statement", "card_stack", "split_compare", "flow_diagram", "editorial_card"],
            pacing_profile="measured_editorial",
            preferred_skill_categories=["transition", "kinetic_typography"],
            default_easing="cubic-bezier(0.16, 1, 0.3, 1)",
            letterbox_bars=False,
            after_window_sec=[0.0, 5.0],
            implementation_notes="Warm off-white editorial paper with grain texture, serif headlines, highlighter sweeps, and zero laptop chrome.",
        ),
        VideoStyleProfile(
            style_id="mobile_glass_frame",
            name="Mobile-First Glass Showcase",
            source_url="builtin://mobile_glass_frame",
            source_creator="Design Archetype 3",
            best_for=["paisakit", "fintech", "finance", "pwa", "consumer", "mobile", "upi", "cibil", "tax", "wallet", "nextjs", "react"],
            anti_patterns=[
                "Never force a consumer mobile/PWA product into a heavy developer laptop terminal."
            ],
            surface_polarity="light",
            background_hex="#EEF4FF",
            surface_card_hex="#FFFFFF",
            surface_border_hex="#CBD5E1",
            text_primary_hex="#0F172A",
            text_muted_hex="#475569",
            accent_palette=["#0284C7", "#059669", "#D97706"],
            backdrop_texture="soft_mesh",
            font_family_heading="sans",
            caption_style="minimal_underline",
            caption_uppercase=False,
            card_border_px=1,
            card_shadow_style="glass",
            callout_skin="none",
            transition_style="radial_mask",
            preferred_shot_mix=["kinetic_statement", "mobile_device", "bento_metrics", "hero_metric", "card_stack", "split_compare"],
            pacing_profile="silky_minimal",
            preferred_skill_categories=["camera_move", "motion_graphics"],
            default_easing="cubic-bezier(0.16, 1, 0.3, 1)",
            letterbox_bars=False,
            after_window_sec=[0.0, 5.0],
            implementation_notes="Soft radial mesh backdrop with 9:19.5 floating phone bezel, glassmorphic cards, and touch-ripple indicators.",
        ),
        VideoStyleProfile(
            style_id="bento_data_motion",
            name="Modular Bento & Data Storyteller",
            source_url="builtin://bento_data_motion",
            source_creator="Design Archetype 4",
            best_for=["benchmark", "comparison", "analytics", "metrics", "data", "performance", "saas", "dashboard"],
            anti_patterns=[
                "Avoid prose paragraphs where crisp metric tiles communicate faster."
            ],
            surface_polarity="light",
            background_hex="#F4F6FA",
            surface_card_hex="#FFFFFF",
            surface_border_hex="#CBD5E1",
            text_primary_hex="#0F172A",
            text_muted_hex="#475569",
            accent_palette=["#0284C7", "#059669", "#EA580C"],
            backdrop_texture="subtle_grid",
            font_family_heading="sans",
            caption_style="clean_subtitle",
            caption_uppercase=False,
            card_border_px=1,
            card_shadow_style="soft",
            callout_skin="stat_badge",
            transition_style="cross_zoom_blur",
            preferred_shot_mix=["bento_metrics", "hero_metric", "split_compare", "card_stack", "flow_diagram"],
            pacing_profile="silky_minimal",
            preferred_skill_categories=["motion_graphics", "camera_move"],
            default_easing="cubic-bezier(0.16, 1, 0.3, 1)",
            letterbox_bars=False,
            after_window_sec=[0.0, 5.0],
            implementation_notes="Clean architectural light grid of animated Bento metric tiles, bar telemetry, and stat callout badges.",
        ),
        VideoStyleProfile(
            style_id="neo_brutalist_pop",
            name="High-Contrast Neo-Pop / Brutalist",
            source_url="builtin://neo_brutalist_pop",
            source_creator="Design Archetype 5",
            best_for=["scam", "fraud", "myth", "alert", "warning", "contrarian", "audit", "security", "stop"],
            anti_patterns=[
                "Avoid soft blur shadows or muted pastels in brutalist hooks."
            ],
            surface_polarity="light",
            background_hex="#FEF9C3",
            surface_card_hex="#FFFFFF",
            surface_border_hex="#090B10",
            text_primary_hex="#090B10",
            text_muted_hex="#334155",
            accent_palette=["#1D4ED8", "#DC2626", "#047857"],
            backdrop_texture="dot_grid",
            font_family_heading="sans",
            caption_style="brutalist_sticker",
            caption_uppercase=True,
            card_border_px=3,
            card_shadow_style="hard_offset",
            callout_skin="brutalist_sticker",
            transition_style="card_shuffle",
            preferred_shot_mix=["kinetic_statement", "card_stack", "hero_metric", "split_compare"],
            pacing_profile="fast_kinetic",
            preferred_skill_categories=["pacing_cut", "kinetic_typography"],
            default_easing="spring",
            letterbox_bars=False,
            after_window_sec=[0.0, 5.0],
            implementation_notes="High-contrast electric yellow canvas with crisp 3px dark borders, hard offset shadows, and bold sticker callouts.",
        ),
    ]
    return {p.style_id: p for p in presets}


def builtin_dark_studio_style() -> VideoStyleProfile:
    """Backward-compatible helper returning the classic dev_macbook_3d archetype."""
    return builtin_design_archetypes()[BUILTIN_DEFAULT_STYLE_ID]


def load_compiled_styles(
    styles_dir: Optional[Path] = None,
    include_builtin_fallback: bool = True,
) -> dict[str, VideoStyleProfile]:
    """Read and Pydantic-validate learned styles under v2/styles/*/style.json + 5 design archetypes."""
    root = styles_dir or DEFAULT_STYLES_DIR
    registry: dict[str, VideoStyleProfile] = {}
    if include_builtin_fallback:
        registry.update(builtin_design_archetypes())
    if root.exists() and root.is_dir():
        for entry in sorted(root.iterdir(), key=lambda p: p.name):
            if not entry.is_dir():
                continue
            style_path = entry / "style.json"
            if not style_path.is_file():
                continue
            style = VideoStyleProfile.model_validate_json(style_path.read_text(encoding="utf-8"))
            registry[style.style_id] = style
    return registry


def build_style_prompt_cards(
    styles: Optional[dict[str, VideoStyleProfile]] = None,
    styles_dir: Optional[Path] = None,
) -> list[dict[str, Any]]:
    loaded = styles if styles is not None else load_compiled_styles(styles_dir)
    return [
        {
            "style_id": sid,
            "name": st.name,
            "polarity": st.surface_polarity,
            "caption_style": st.caption_style,
            "callout_skin": st.callout_skin,
            "transition": st.transition_style,
            "heading_font": st.font_family_heading,
            "pacing": st.pacing_profile,
            "best_for": list(st.best_for[:5]),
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
    """Domain-to-Design routing: explicitly honor --style or pick the best matching visual archetype."""
    styles = load_compiled_styles(styles_dir)
    if requested_style and requested_style != "auto":
        resolved = ARCHETYPE_ALIASES.get(requested_style, requested_style)
        if resolved not in styles:
            raise ValueError(
                f"Unknown style '{requested_style}'. Available styles: {sorted(styles.keys())}"
            )
        return styles[resolved]

    # When caller passes a custom styles_dir with explicit style JSONs and no archetype override matches,
    # score across all loaded styles excluding only avoid_style_id.
    candidates = [s for sid, s in styles.items() if sid != avoid_style_id] or list(styles.values())

    low = topic_text.lower()
    # Explicit domain signals weigh strongest so fintech PWAs -> mobile_glass_frame, CLI -> dev_macbook_3d, etc.
    domain_boosts = {
        "mobile_glass_frame": ("paisakit", "fintech", "upi", "cibil", "pwa", "mobile", "wallet", "finance", "consumer", "next.js", "nextjs"),
        "neo_brutalist_pop": ("scam", "fraud", "myth", "alert", "warning", "stop", "contrarian"),
        "editorial_kinetic": ("editorial", "history", "essay", "explainer", "reverse engineering", "concept", "how "),
        "bento_data_motion": ("benchmark", "compare", "comparison", "analytics", "metrics", "dashboard", "performance"),
        "dev_macbook_3d": ("cli", "rust", "cargo", "grep", "ripgrep", "rclone", "terminal", "compiler", "binary", "ssh", "docker", "linux"),
    }

    scored: list[tuple[int, int, VideoStyleProfile]] = []
    for st in candidates:
        keyword_hits = sum(
            2
            for tag in st.best_for
            for tok in tag.lower().split()
            if len(tok) >= 3 and tok in low
        )
        domain_hits = sum(
            5 for kw in domain_boosts.get(st.style_id, ()) if kw in low
        )
        learned_bonus = (
            12
            if (styles_dir is not None and keyword_hits > 0 and not st.source_url.startswith("builtin://"))
            else (4 if (keyword_hits > 0 and not st.source_url.startswith("builtin://")) else 0)
        )
        digest = hashlib.sha256(f"{low}:{st.style_id}".encode("utf-8")).digest()
        tie_break = int.from_bytes(digest[:4], "big")
        scored.append((keyword_hits + domain_hits + learned_bonus, tie_break, st))

    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return scored[0][2]
