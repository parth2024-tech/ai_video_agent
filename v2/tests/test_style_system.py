"""Unit tests for multi-style video creation learning, WCAG contrast gate, and style-aware planning."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import jsonschema

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from v2.pipeline.pronunciation import normalize_for_tts
from v2.pipeline.repo_ingestor import RepoFacts
from v2.pipeline.run_v2 import build_timeline_dict
from v2.pipeline.script_critic import evaluate_script_plan
from v2.pipeline.script_planner import (
    BeatPlan,
    NotificationSpec,
    ScreenLineSpec,
    ScreenSpec,
    ScriptPlan,
    apply_style_to_script_plan,
)
from v2.pipeline.tts_kokoro import SynthesizedBeat
from v2.schema.timeline_model import VideoTimelineV2
from v2.skills_compiler.deconstructor import deconstruct_style_tutorial
from v2.skills_compiler.style_retriever import (
    builtin_design_archetypes,
    load_compiled_styles,
    select_style_for_topic,
)
from v2.skills_compiler.style_schema import VideoStyleProfile


def _make_editorial_style(style_id: str = "vox_editorial_paper_v1") -> VideoStyleProfile:
    return VideoStyleProfile(
        style_id=style_id,
        name="Vox Editorial Paper",
        source_url="https://www.youtube.com/watch?v=ZaFQyP3H9tk",
        source_creator="Vox Style Breakdown",
        best_for=["explainer", "architecture", "history", "system"],
        anti_patterns=["Never use neon terminal chrome on warm paper"],
        surface_polarity="warm_paper",
        background_hex="#F5EFE4",
        surface_card_hex="#FFFDF8",
        surface_border_hex="#D6CCBC",
        text_primary_hex="#18181B",
        text_muted_hex="#52525B",
        accent_palette=["#D97706", "#0F766E", "#BE123C"],
        backdrop_texture="paper_grain",
        font_family_heading="serif",
        caption_style="marker_highlight",
        caption_uppercase=False,
        preferred_shot_mix=["editorial_card", "split_compare", "bento_metrics"],
        pacing_profile="measured_editorial",
        preferred_skill_categories=["transition", "kinetic_typography"],
        default_easing="cubic-bezier(0.16, 1, 0.3, 1)",
        letterbox_bars=False,
        after_window_sec=[2.0, 3.8],
        implementation_notes="Warm documentary paper with highlighter captions and editorial cards.",
    )


class TestMultiStyleSystem(unittest.TestCase):
    def test_wcag_and_purple_slop_gates(self) -> None:
        bad_low_contrast = _make_editorial_style().model_dump()
        bad_low_contrast["text_primary_hex"] = "#E7E5E4"
        with self.assertRaises(ValueError):
            VideoStyleProfile.model_validate(bad_low_contrast)

        bad_purple = _make_editorial_style().model_dump()
        bad_purple["accent_palette"] = ["#6366F1", "#10B981"]
        with self.assertRaises(ValueError):
            VideoStyleProfile.model_validate(bad_purple)

        bad_polarity = _make_editorial_style().model_dump()
        bad_polarity["surface_polarity"] = "dark"
        with self.assertRaises(ValueError):
            VideoStyleProfile.model_validate(bad_polarity)

    def test_style_retriever_picks_diverse_learned_styles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            s1 = _make_editorial_style("vox_editorial_paper_v1")
            s2 = VideoStyleProfile(
                style_id="keynote_light_minimal_v1",
                name="Apple Keynote Light Minimal",
                source_url="https://www.youtube.com/watch?v=MT9bj7xy2Wg",
                source_creator="Keynote Studio",
                best_for=["metrics", "saas", "benchmark", "product"],
                anti_patterns=["Avoid cluttered dark terminals"],
                surface_polarity="light",
                background_hex="#F8FAFC",
                surface_card_hex="#FFFFFF",
                surface_border_hex="#CBD5E1",
                text_primary_hex="#0F172A",
                text_muted_hex="#475569",
                accent_palette=["#0284C7", "#059669", "#EA580C"],
                backdrop_texture="subtle_grid",
                font_family_heading="sans",
                caption_style="minimal_underline",
                caption_uppercase=False,
                preferred_shot_mix=["bento_metrics", "split_compare", "editorial_card"],
                pacing_profile="silky_minimal",
                preferred_skill_categories=["camera_move", "motion_graphics"],
                default_easing="cubic-bezier(0.16, 1, 0.3, 1)",
                letterbox_bars=False,
                after_window_sec=[1.0, 4.0],
                implementation_notes="Clean white modular Bento cards.",
            )
            for st in (s1, s2):
                d = root / st.style_id
                d.mkdir(parents=True)
                (d / "style.json").write_text(st.model_dump_json(indent=2), encoding="utf-8")

            loaded = load_compiled_styles(root)
            self.assertIn("vox_editorial_paper_v1", loaded)
            self.assertIn("keynote_light_minimal_v1", loaded)

            pick_arch = select_style_for_topic("distributed system architecture explainer", styles_dir=root)
            pick_metrics = select_style_for_topic("saas product benchmark metrics", styles_dir=root)
            self.assertEqual(pick_arch.style_id, "vox_editorial_paper_v1")
            self.assertEqual(pick_metrics.style_id, "keynote_light_minimal_v1")

    def test_non_laptop_style_passes_critic_and_validates_timeline_schema(self) -> None:
        style = _make_editorial_style()
        facts = RepoFacts(
            source_url="https://github.com/BurntSushi/ripgrep",
            owner="BurntSushi",
            repo_name="ripgrep",
            tagline="ripgrep recursively searches directories for a regex pattern while respecting gitignore.",
            stars=51400,
            stars_display="51.4k",
            license="MIT",
            primary_language="Rust",
            languages=["Rust"],
            binary_names=["rg", "ripgrep"],
            cli_commands=[
                "rg fast README.md",
                "rg --type rust fn",
                "rg --pcre2 foo",
                "rg --json foo",
                "cargo install ripgrep",
            ],
            benchmarks_and_numbers=["Searches huge trees in 0.082s with SIMD acceleration", "51.4k GitHub stars"],
            verified_numbers=["51400", "51.4k", "0.082s", "0.082", "2"],
            key_features=["Respects .gitignore automatically", "SIMD and PCRE2 regex modes"],
            readme_excerpt="ripgrep (rg) uses Rust, SIMD, UTF-8, --json, and --pcre2 for fast code search.",
            facts_sha256="abc123",
        )
        texts = [
            ("Stop slow recursive grep searches across massive codebases.", "recursive grep", "rg fast README.md", "51.4k"),
            ("Ripgrep automatically skips gitignore paths while scanning directories with SIMD speed and zero extra flags.", "skips gitignore", "rg fast README.md", "0.082s"),
            ("Filter specific codebases cleanly using --type rust rules while scanning thousands of source files instantly.", "type rust", "rg --type rust fn", "Rust CLI"),
            ("Unlock full lookahead regex patterns with --pcre2 support whenever standard engines fall short on complex code.", "pcre2 support", "rg --pcre2 foo", "PCRE2"),
            ("Stream structured --json search matches directly into editor pipelines while preserving exact line byte offsets cleanly.", "json search", "rg --json foo", "JSON Out"),
            ("Run cargo install ripgrep today to make code search instantaneous across every repository you open.", "cargo install", "cargo install ripgrep", "MIT"),
        ]
        beats = []
        tags = ["alpha", "beta", "gamma", "delta", "epsilon", "zeta"]
        for idx, (dt, hl, cmd, mv) in enumerate(texts, start=1):
            tag = tags[idx - 1]
            beats.append(
                BeatPlan(
                    id=idx,
                    eyebrow=f"0{idx} / SEARCH",
                    shot_type="laptop_3d",
                    display_text=dt,
                    spoken_text=normalize_for_tts(dt),
                    highlight_phrase=hl,
                    camera_mode="HERO_ISOMETRIC",
                    accent_color="#00F0FF",
                    notification=NotificationSpec(title=f"Stage {tag}", body=f"Search pass {tag} ready"),
                    screen=ScreenSpec(
                        window_title=f"rg — {tag}",
                        mode="terminal_remotes",
                        command=cmd,
                        prompt="~ ❯",
                        subtitle=f"Pass {tag} active",
                        metric_label="ENGINE",
                        metric_value=mv,
                        progress_pct=100,
                        lines=[
                            ScreenLineSpec(label="MODE", detail=f"Rust SIMD stream {tag}", tone="cyan"),
                            ScreenLineSpec(label="RULE", detail=f"Respects ignore rules {tag}", tone="emerald"),
                            ScreenLineSpec(label="OUT", detail=f"Verified UTF8 match {tag}", tone="amber"),
                        ],
                    ),
                )
            )
        base_plan = ScriptPlan(topic="ripgrep (Rust)", product_name="ripgrep", beats=beats)
        styled_plan = apply_style_to_script_plan(base_plan, style)

        critic = evaluate_script_plan(styled_plan, facts, style=style)
        self.assertTrue(critic.passed, f"Unexpected critic violations: {critic.violations}")
        self.assertNotIn("laptop_3d", {b.shot_type for b in styled_plan.beats})

        synth_beats = [
            SynthesizedBeat(
                beat=b,
                wav_path=Path(f"/tmp/b{b.id}.wav"),
                audio_24k=__import__("numpy").zeros(10, dtype="float32"),
                start_ms=(idx * 3500),
                end_ms=((idx + 1) * 3500),
                speech_end_ms=(idx * 3500) + 3200,
            )
            for idx, b in enumerate(styled_plan.beats)
        ]
        timeline = build_timeline_dict(
            topic=styled_plan.topic,
            fps=60,
            duration_ms=len(styled_plan.beats) * 3500,
            beats_synth=synth_beats,
            words=[],
            sfx_events=[],
            skills_by_id={},
            style=styled_plan.style,
        )
        VideoTimelineV2.model_validate(timeline)
        schema = json.loads((REPO_ROOT / "v2/schema/timeline.schema.json").read_text())
        jsonschema.validate(instance=timeline, schema=schema)

    def test_synthetic_style_tutorial_deconstructor_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            vid = tmp_dir / "style_tut.mp4"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=#F5EFE4:s=640x360:d=4",
                    "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "4",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(vid),
                ],
                capture_output=True,
                check=True,
            )
            transcript = [
                {"start": 0.0, "end": 1.8, "text": "Use warm paper background and marker highlight transitions."},
                {"start": 2.0, "end": 3.8, "text": "Here is the final editorial documentary result."},
            ]
            res = deconstruct_style_tutorial(
                str(vid),
                out_dir=tmp_dir / "styles",
                work_root=tmp_dir / "work",
                cache_dir=tmp_dir / "cache",
                use_cache=False,
                use_llm_window_filter=False,
                transcript_override=transcript,
                vlm_fn=lambda _s, _u, _imgs: _make_editorial_style().model_dump_json(),
            )
            self.assertTrue(res.style_json_path.is_file())
            self.assertTrue(res.reference_clip_path and res.reference_clip_path.is_file())
            self.assertEqual(res.style.style_id, "vox_editorial_paper_v1")

    def test_five_archetypes_domain_routing_and_anti_monotony_critic(self) -> None:
        archetypes = builtin_design_archetypes()
        self.assertEqual(
            set(archetypes.keys()),
            {
                "dev_macbook_3d",
                "editorial_kinetic",
                "mobile_glass_frame",
                "bento_data_motion",
                "neo_brutalist_pop",
            },
        )
        # Domain-to-Design routing produces distinct styles per domain
        self.assertEqual(
            select_style_for_topic("paisakit-hub React Next.js UPI CIBIL finance PWA").style_id,
            "mobile_glass_frame",
        )
        self.assertEqual(
            select_style_for_topic("ripgrep Rust CLI grep terminal tool").style_id,
            "dev_macbook_3d",
        )
        self.assertEqual(
            select_style_for_topic("reverse engineering concept explainer essay").style_id,
            "editorial_kinetic",
        )
        self.assertEqual(
            select_style_for_topic("UPI fraud scam warning alert").style_id,
            "neo_brutalist_pop",
        )
        self.assertEqual(
            select_style_for_topic("LLM throughput benchmark comparison analytics").style_id,
            "bento_data_motion",
        )

        # Anti-monotony critic rejects >2 consecutive identical shot_types on non-classic styles
        editorial = archetypes["editorial_kinetic"]
        facts = RepoFacts(
            source_url="https://github.com/BurntSushi/ripgrep",
            owner="BurntSushi",
            repo_name="ripgrep",
            tagline="Fast Rust CLI grep.",
            stars=100,
            stars_display="100",
            license="MIT",
            primary_language="Rust",
            languages=["Rust"],
            binary_names=["rg"],
            cli_commands=["rg fast README.md", "cargo install ripgrep"],
            benchmarks_and_numbers=[],
            verified_numbers=["100"],
            key_features=["Respects gitignore", "SIMD fast"],
            readme_excerpt="rg README.md gitignore SIMD cargo install ripgrep",
            facts_sha256="x",
        )
        monotonous_beats = [
            BeatPlan(
                id=idx,
                eyebrow=f"0{idx} / TEST",
                shot_type="editorial_card" if idx <= 4 else "split_compare",
                display_text=(
                    "Stop slow search."
                    if idx == 1
                    else "Ripgrep uses SIMD scans cleanly while respecting gitignore paths on every search you run today."
                    if idx < 6
                    else "Run cargo install ripgrep today to scan massive source directories without wasting developer time."
                ),
                spoken_text="test spoken text",
                highlight_phrase="SIMD" if 1 < idx < 6 else ("slow search" if idx == 1 else "cargo install"),
                camera_mode="HERO_ISOMETRIC",
                accent_color="#D97706",
                notification=NotificationSpec(title=f"Tag {idx}", body=f"Info {idx} active"),
                screen=ScreenSpec(
                    window_title=f"win {idx}",
                    mode="terminal_remotes",
                    command="cargo install ripgrep" if idx == 6 else "rg fast README.md",
                    metric_value="MIT",
                    lines=[
                        ScreenLineSpec(label="A", detail=f"row alpha {idx}", tone="cyan"),
                        ScreenLineSpec(label="B", detail=f"row beta {idx}", tone="emerald"),
                        ScreenLineSpec(label="C", detail=f"row gamma {idx}", tone="amber"),
                    ],
                ),
            )
            for idx in range(1, 7)
        ]
        bad_plan = ScriptPlan(topic="ripgrep", product_name="ripgrep", beats=monotonous_beats)
        res = evaluate_script_plan(bad_plan, facts, style=editorial)
        self.assertTrue(any("Anti-monotony" in v for v in res.violations), res.violations)
