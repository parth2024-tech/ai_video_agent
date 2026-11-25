import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from v2.pipeline.pronunciation import normalize_for_tts  # noqa: E402
from v2.pipeline.repo_ingestor import RepoFacts  # noqa: E402
from v2.pipeline.script_critic import evaluate_script_plan  # noqa: E402
from v2.pipeline.script_planner import (  # noqa: E402
    BeatPlan,
    NotificationSpec,
    ScreenLineSpec,
    ScreenSpec,
    ScriptPlan,
)
from v2.pipeline.visual_skill_critic import (  # noqa: E402
    _target_velocity_curve,
    apply_surgical_skill_override,
    audit_and_refine_rendered_skills,
    build_before_after_strip,
    compute_flicker_score,
    evaluate_layer_a_trajectory,
)


def _paisakit_facts() -> RepoFacts:
    return RepoFacts(
        source_url="https://github.com/parth2024-tech/paisakit-hub",
        owner="parth2024-tech",
        repo_name="paisakit-hub",
        tagline="Zero-jargon personal finance knowledge hub for young adults built with Next.js",
        stars=0,
        stars_display="0",
        license="MIT",
        primary_language="TypeScript",
        languages=["TypeScript"],
        binary_names=["paisakit-hub"],
        cli_commands=["npm install", "npm run dev", "npm run build"],
        verified_numbers=["3", "4", "750"],
        benchmarks_and_numbers=["Track 3: Credit & Scams (CIBIL 750+ roadmap)"],
        key_features=[
            "Track 1: Banking & UPI safety",
            "Track 2: First Paycheck & Taxes",
            "Track 3: Credit & Scams (CIBIL 750+ roadmap)",
            "Searchable A-Z Glossary",
            "Money IQ Quiz",
        ],
        readme_excerpt="PaisaKit personal finance hub with UPI, taxes, CIBIL 750+ roadmap, searchable glossary, and Money IQ quiz.",
        facts_sha256="paisakitsha",
    )


def _make_animated_mp4(path: Path, static: bool = False) -> None:
    overlay_expr = (
        "overlay=x=200:y=400:shortest=1"
        if static
        else "overlay=x='200+t*140':y='450+t*60':shortest=1"
    )
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=#090B10:s=720x960:r=30:d=2.2",
            "-f",
            "lavfi",
            "-i",
            "color=c=#38BDF8:s=220x220:r=30:d=2.2",
            "-filter_complex",
            f"[0:v][1:v]{overlay_expr}[v]",
            "-map",
            "[v]",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


class TestPhase4VisualCritic(unittest.TestCase):
    def test_feature_grounding_rejects_generic_typescript_build_cliche(self) -> None:
        facts = _paisakit_facts()
        lines = [
            "Stop guessing confusing money jargon every single week.",
            "Track 1 covers everyday banking and UPI safety rules so you avoid digital payment fraud.",
            "TypeScript code compiles instantly while you type so no more waiting for builds today.",  # generic cliche
            "Searchable A-Z glossary explains tax terms cleanly whenever unfamiliar finance phrases appear.",
            "Track 3 breaks down CIBIL 750+ roadmap rules while warning against hidden loan traps.",
            "Try paisakit-hub today and build lasting money habits with clear tracks.",
        ]
        tags = ["alpha", "beta", "gamma", "delta", "epsilon", "zeta"]
        beats = []
        for idx, text in enumerate(lines, start=1):
            tag = tags[idx - 1]
            beats.append(
                BeatPlan(
                    id=idx,
                    eyebrow=f"0{idx} / TRACK",
                    shot_type="kinetic_hook" if idx == 1 else ("flow_diagram" if idx == 2 else "laptop_3d"),
                    display_text=text,
                    spoken_text=normalize_for_tts(text),
                    highlight_phrase=text.split()[0],
                    camera_mode="HERO_ISOMETRIC" if idx in (1, 5) else ("SCREEN_FOCUS" if idx in (2, 4) else "KEYBOARD_MACRO"),
                    accent_color="#00F0FF",
                    notification=NotificationSpec(title=f"Hub {tag}", body=f"PaisaKit {text.split()[0]} {tag}"),
                    screen=ScreenSpec(
                        window_title="paisakit-hub — zsh",
                        mode="terminal_remotes",
                        command="npm run dev",
                        subtitle=f"Finance hub {tag}",
                        metric_label="STACK",
                        metric_value="TypeScript App",
                        lines=[
                            ScreenLineSpec(label="MOD", detail=f"Checked {text.split()[0]} {tag}", tone="cyan"),
                            ScreenLineSpec(label="RUN", detail=f"Next dev route {tag}", tone="emerald"),
                            ScreenLineSpec(label="OUT", detail=f"Rendered page {tag}", tone="amber"),
                        ],
                    ),
                )
            )
        plan = ScriptPlan(topic="paisakit-hub", product_name="paisakit-hub", beats=beats)
        res = evaluate_script_plan(plan, facts)
        self.assertFalse(res.passed)
        self.assertTrue(any("feature_grounding" in v and "Beat 3" in v for v in res.violations))

        # Replace Beat 3 with grounded Money IQ quiz & tax content -> passes
        plan.beats[2].display_text = "Take the Money IQ quiz right away to pick the right learning track for taxes."
        plan.beats[2].spoken_text = normalize_for_tts(plan.beats[2].display_text)
        plan.beats[2].highlight_phrase = "Money IQ quiz"
        plan.beats[2].screen.lines[0].detail = "Quiz track recommender active"
        plan.beats[5].screen.lines[0].detail = "Clear finance tracks ready"
        res_ok = evaluate_script_plan(plan, facts)
        self.assertTrue(res_ok.passed, f"Unexpected violations: {res_ok.violations}")

    def test_layer_a_trajectory_detects_static_vs_moving_stage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            static_mp4 = tmp_dir / "static.mp4"
            moving_mp4 = tmp_dir / "moving.mp4"
            _make_animated_mp4(static_mp4, static=True)
            _make_animated_mp4(moving_mp4, static=False)

            beat = {"id": 3, "start_ms": 0, "end_ms": 2000, "skill_id": "motion_array_v1"}
            skill = {
                "skill_id": "motion_array_v1",
                "transforms": [{"property": "x", "from_val": -10, "to_val": 40, "delay_ms": 0, "duration_ms": 1200, "easing": "linear"}],
            }

            m_static = evaluate_layer_a_trajectory(static_mp4, beat, skill)
            self.assertFalse(m_static.passed)
            self.assertEqual(m_static.peak_mad, 0.0)

            m_moving = evaluate_layer_a_trajectory(moving_mp4, beat, skill)
            self.assertTrue(m_moving.passed, f"Unexpected failure: {m_moving.reasons}")
            self.assertGreater(m_moving.peak_mad, 2.0)
            self.assertGreater(m_moving.optical_flow_mean, 0.2)

    def test_layer_c_surgical_override_attenuates_pan_without_mutating_canonical_skill(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            skills_dir = tmp_dir / "skills"
            (skills_dir / "pan_big_v1").mkdir(parents=True)
            canonical_skill = {
                "schema_version": "editing-skill-v1",
                "skill_id": "pan_big_v1",
                "name": "Big Pan Test",
                "category": "motion_graphics",
                "source_url": "local://test",
                "source_nle": "premiere",
                "narrative_intent": ["pan"],
                "trigger_condition": "pan test",
                "anti_patterns": ["clip"],
                "transforms": [
                    {"property": "scale", "from_val": 1.0, "to_val": 1.2, "delay_ms": 0, "duration_ms": 1500, "easing": "cubic-bezier(0.42, 0, 0.58, 1)"},
                    {"property": "y", "from_val": -360.0, "to_val": 120.0, "delay_ms": 0, "duration_ms": 1500, "easing": "cubic-bezier(0.42, 0, 0.58, 1)"},
                ],
                "hold_ms": 0,
                "audio_cues": [],
                "after_window_sec": [0.0, 2.0],
                "compiler_target": "remotion_interpolate",
                "implementation_notes": "Synthetic pan test skill.",
            }
            canonical_path = skills_dir / "pan_big_v1" / "skill.json"
            canonical_text = json.dumps(canonical_skill, indent=2)
            canonical_path.write_text(canonical_text, encoding="utf-8")

            moving_mp4 = tmp_dir / "beat.mp4"
            ref_mp4 = skills_dir / "pan_big_v1" / "reference_after.mp4"
            _make_animated_mp4(moving_mp4, static=False)
            _make_animated_mp4(ref_mp4, static=False)

            timeline_path = tmp_dir / "timeline.json"
            timeline_path.write_text(
                json.dumps(
                    {
                        "beats": [{"id": 3, "start_ms": 0, "end_ms": 2000, "skill_id": "pan_big_v1"}],
                        "skills": {"pan_big_v1": canonical_skill},
                    }
                ),
                encoding="utf-8",
            )

            rerender_calls = {"count": 0}
            audits = audit_and_refine_rendered_skills(
                timeline_path=timeline_path,
                rendered_mp4=moving_mp4,
                skills_dir=skills_dir,
                rerender_fn=lambda: rerender_calls.__setitem__("count", rerender_calls["count"] + 1),
                vlm_caller=lambda _p, _pr: json.dumps(
                    {
                        "motion_snappiness": 4,
                        "framing_balance": 2 if rerender_calls["count"] == 0 else 4,
                        "text_legibility": 4,
                        "passed": rerender_calls["count"] > 0,
                        "critique": "Initial upward pan clipped caption edge.",
                        "suggested_pan_scale": 0.5,
                    }
                ),
                run_vlm=True,
            )

            self.assertEqual(rerender_calls["count"], 1)
            self.assertEqual(len(audits), 1)
            self.assertTrue(audits[0].override_applied)
            self.assertIsNotNone(audits[0].initial_layer_b)
            self.assertEqual(audits[0].initial_layer_b.framing_balance, 2)
            self.assertEqual(audits[0].layer_b.framing_balance, 4)
            self.assertTrue(audits[0].passed)

            # Canonical skill on disk MUST remain completely untouched
            self.assertEqual(canonical_path.read_text(encoding="utf-8"), canonical_text)

            # Scoped timeline.json copy MUST clamp to runtime stage budget [-16, +64] BEFORE *0.5 attenuation -> [-8.0, +32.0]
            updated_tl = json.loads(timeline_path.read_text(encoding="utf-8"))
            y_tr = next(t for t in updated_tl["skills"]["pan_big_v1"]["transforms"] if t["property"] == "y")
            self.assertEqual(y_tr["from_val"], -8.0)
            self.assertEqual(y_tr["to_val"], 32.0)

    def test_layer_2_flicker_gate_rejects_strobe_and_passes_smooth_motion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            strobe_mp4 = tmp_dir / "strobe.mp4"
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=#808080:s=360x480:r=15:d=1.6",
                    "-vf",
                    "geq=lum='if(mod(N,2),220,30)':cb=128:cr=128",
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    str(strobe_mp4),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            beat = {"id": 3, "start_ms": 0, "end_ms": 1500, "skill_id": "flicker_test"}
            skill = {
                "skill_id": "flicker_test",
                "transforms": [{"property": "scale", "from_val": 1.0, "to_val": 1.2, "delay_ms": 0, "duration_ms": 1200, "easing": "linear"}],
            }
            metrics = evaluate_layer_a_trajectory(strobe_mp4, beat, skill)
            self.assertFalse(metrics.passed)
            self.assertGreater(metrics.flicker_score, 6.0)
            self.assertTrue(any("flicker" in r.lower() for r in metrics.reasons))

    def test_layer_2_easing_velocity_curve_distinguishes_ease_in_out_from_ease_out(self) -> None:
        offsets = [0, 150, 300, 450, 600, 750, 900, 1050, 1200]
        ease_in_out = {
            "transforms": [{"property": "x", "from_val": 0.0, "to_val": 100.0, "delay_ms": 0, "duration_ms": 1200, "easing": "cubic-bezier(0.42, 0, 0.58, 1)"}]
        }
        ease_out = {
            "transforms": [{"property": "x", "from_val": 0.0, "to_val": 100.0, "delay_ms": 0, "duration_ms": 1200, "easing": "cubic-bezier(0.16, 1, 0.3, 1)"}]
        }
        vel_sym = _target_velocity_curve(ease_in_out, offsets)
        vel_out = _target_velocity_curve(ease_out, offsets)

        # Ease-in-out must peak in the middle (~interval 3/4), exceeding start interval 0
        self.assertGreater(vel_sym[3], vel_sym[0])
        self.assertGreater(vel_sym[4], vel_sym[7])
        # Fast ease-out must peak at the start (interval 0/1), far exceeding settle tail
        self.assertGreater(vel_out[0], vel_out[6] * 3.0)


if __name__ == "__main__":
    unittest.main()
