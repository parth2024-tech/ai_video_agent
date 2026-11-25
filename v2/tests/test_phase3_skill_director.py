import sys
import unittest
from pathlib import Path
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from v2.pipeline.repo_ingestor import RepoFacts  # noqa: E402
from v2.pipeline.run_v2 import build_timeline_dict  # noqa: E402
from v2.pipeline.script_critic import evaluate_script_plan  # noqa: E402
from v2.pipeline.script_planner import (  # noqa: E402
    BeatPlan,
    NotificationSpec,
    ScreenLineSpec,
    ScreenSpec,
    ScriptPlan,
)
from v2.pipeline.sfx_mixer import generate_sfx_events  # noqa: E402
from v2.pipeline.tts_kokoro import SynthesizedBeat  # noqa: E402
from v2.schema.timeline_model import VideoTimelineV2  # noqa: E402
from v2.skills_compiler.skill_retriever import (  # noqa: E402
    build_skill_prompt_cards,
    format_skills_for_director,
    load_compiled_skills,
    skill_duration_ms,
)
from v2.skills_compiler.skill_schema import (  # noqa: E402
    AudioCue,
    EditingSkill,
    KeyframeTransform,
)


def _sample_skill(
    skill_id: str = "punch_in_test",
    duration_ms: int = 1200,
    delay_ms: int = 0,
    audio_cues: list[AudioCue] | None = None,
) -> EditingSkill:
    return EditingSkill(
        skill_id=skill_id,
        name="Punch In Zoom Test",
        category="motion_graphics",
        source_url="local://test",
        source_nle="premiere",
        narrative_intent=["emphasize_metric"],
        trigger_condition="Zoom onto focal panel during stat reveal",
        anti_patterns=["Never overuse on every cut"],
        transforms=[
            KeyframeTransform(
                property="scale",
                from_val=1.0,
                to_val=1.5,
                delay_ms=delay_ms,
                duration_ms=duration_ms,
                easing="cubic-bezier(0.16, 1, 0.3, 1)",
            )
        ],
        hold_ms=0,
        audio_cues=audio_cues or [],
        after_window_sec=(1.0, 4.0),
        compiler_target="remotion_interpolate",
        implementation_notes="Test skill fixture for Phase 3 Director and Critic.",
    )


def _sample_facts() -> RepoFacts:
    return RepoFacts(
        source_url="https://github.com/BurntSushi/ripgrep",
        owner="BurntSushi",
        repo_name="ripgrep",
        tagline="Fast recursive grep tool written in Rust",
        stars=61500,
        stars_display="61.5k",
        license="MIT",
        primary_language="Rust",
        languages=["Rust"],
        binary_names=["rg"],
        cli_commands=["rg TODO src/", "rg --json pattern", "cargo install ripgrep"],
        verified_numbers=["61.5k"],
        benchmarks_and_numbers=[],
        key_features=[
            "Respects gitignore automatically",
            "Streams structured JSON output",
            "Parallel directory workers keep memory steady",
        ],
        readme_excerpt="ripgrep rg TODO src/ rg --json pattern cargo install ripgrep 61.5k stars MIT",
        facts_sha256="phase3testsha",
    )


def _sample_plan(skill_ids: list[str | None]) -> ScriptPlan:
    texts = [
        ("Stop searching codebases slowly with legacy grep tools.", "legacy grep tools", "rg TODO src/", "keyword search"),
        ("It skips ignored directories automatically so recursive searches return useful matches almost immediately.", "ignored directories", "rg TODO src/", "ignored folders"),
        ("You can stream structured output directly cleanly while parsing results inside downstream developer scripts.", "structured output", "rg --json pattern", "json pattern"),
        ("Rust parallel workers traverse huge repositories cleanly while keeping memory usage steady under load.", "parallel workers", "rg TODO src/", "parallel workers"),
        ("Full Unicode matching works reliably everywhere while respecting every rule inside your project gitignore.", "Unicode matching", "rg --json pattern", "gitignore pattern"),
        ("Install the Rust binary today and run faster searches across every project you touch.", "faster searches", "cargo install ripgrep", "cargo ripgrep"),
    ]
    tags = ["alpha", "beta", "gamma", "delta", "epsilon", "zeta"]
    beats: list[BeatPlan] = []
    for idx, (text, hl, cmd, tok) in enumerate(texts, start=1):
        sid = skill_ids[idx - 1] if idx - 1 < len(skill_ids) else None
        tag = tags[idx - 1]
        beats.append(
            BeatPlan(
                id=idx,
                eyebrow=f"0{idx} / FEATURE",
                shot_type="kinetic_hook" if idx == 1 else ("flow_diagram" if idx == 2 else "laptop_3d"),
                display_text=text,
                spoken_text=text,
                highlight_phrase=hl,
                camera_mode="HERO_ISOMETRIC" if idx in (1, 5) else ("SCREEN_FOCUS" if idx in (2, 4) else "KEYBOARD_MACRO"),
                accent_color="#00F0FF",
                notification=NotificationSpec(title=f"Check {tag}", body=f"Live {tok} status"),
                screen=ScreenSpec(
                    window_title="ripgrep — zsh",
                    mode="terminal_remotes",
                    command=cmd,
                    subtitle=f"Verified {tok}",
                    metric_label="LANG",
                    metric_value="Rust SIMD",
                    lines=[
                        ScreenLineSpec(label="MODE", detail=f"Checked {tok} {tag}", tone="cyan"),
                        ScreenLineSpec(label="ENGINE", detail=f"Rust binary rule {tag}", tone="emerald"),
                        ScreenLineSpec(label="STATUS", detail=f"Ready output mode {tag}", tone="amber"),
                    ],
                ),
                skill_id=sid,
            )
        )
    return ScriptPlan(topic="ripgrep (Rust)", product_name="ripgrep", beats=beats)


class TestPhase3SkillDirector(unittest.TestCase):
    def test_skill_retriever_loads_compiled_skills_and_cards(self) -> None:
        skills = load_compiled_skills()
        self.assertIn("punch_in_zoom_v1", skills)
        cards = build_skill_prompt_cards(skills=skills)
        self.assertEqual(len(cards), len(skills))
        first = cards[0]
        self.assertIn("skill_id", first)
        self.assertIn("anti_patterns", first)
        self.assertIn("duration_ms", first)
        catalog = format_skills_for_director(skills=skills)
        self.assertIn("punch_in_zoom_v1", catalog)

    def test_critic_enforces_existence_cooldown_restraint_and_duration_fit(self) -> None:
        facts = _sample_facts()
        s_short = _sample_skill("zoom_short", duration_ms=1000)
        s_long = _sample_skill("zoom_long", duration_ms=2500, delay_ms=1500)  # 4000ms span
        skills = {"zoom_short": s_short, "zoom_long": s_long}

        # Valid: 2/6 beats (<= 50%), gap idx 4 - idx 1 = 3 (> 2), fits beat durations
        ok_plan = _sample_plan([None, "zoom_short", None, None, "zoom_short", None])
        res_ok = evaluate_script_plan(ok_plan, facts, skills=skills)
        self.assertTrue(res_ok.passed, f"Expected valid plan, got violations: {res_ok.violations}")

        # Unknown skill_id rejected
        bad_unknown = _sample_plan([None, "does_not_exist", None, None, None, None])
        res_unknown = evaluate_script_plan(bad_unknown, facts, skills=skills)
        self.assertFalse(res_unknown.passed)
        self.assertTrue(any("unknown skill_id" in v for v in res_unknown.violations))

        # Cooldown rejected (within 2 beats: Beat 2 and Beat 3)
        bad_cooldown = _sample_plan([None, "zoom_short", "zoom_short", None, None, None])
        res_cooldown = evaluate_script_plan(bad_cooldown, facts, skills=skills)
        self.assertFalse(res_cooldown.passed)
        self.assertTrue(any("cooldown" in v for v in res_cooldown.violations))

        # Restraint budget rejected (4/6 > 3)
        bad_budget = _sample_plan(["zoom_short", "zoom_short", "zoom_short", "zoom_short", None, None])
        res_budget = evaluate_script_plan(bad_budget, facts, skills=skills)
        self.assertFalse(res_budget.passed)
        self.assertTrue(any("restraint budget" in v for v in res_budget.violations))

        # Duration fit rejected (4000ms skill > 2200ms Beat 2)
        bad_dur = _sample_plan([None, "zoom_long", None, None, None, None])
        res_dur = evaluate_script_plan(bad_dur, facts, skills=skills, beat_durations_ms={2: 2200})
        self.assertFalse(res_dur.passed)
        self.assertTrue(any("exceeds beat duration" in v for v in res_dur.violations))

    def test_sfx_deduplication_suppresses_whoosh_within_200ms_and_timeline_validates(self) -> None:
        plan = _sample_plan([None, "zoom_sfx", None, None, None, None])
        skill = _sample_skill(
            "zoom_sfx",
            duration_ms=1000,
            audio_cues=[
                AudioCue(sfx_type="whoosh", offset_ms=-60, gain_db=-14.0),  # within 200ms of beat 2 whoosh_in -> suppressed
                AudioCue(sfx_type="pop", offset_ms=500, gain_db=-10.0),     # kept
            ],
        )
        skills = {"zoom_sfx": skill}
        beats_synth = [
            SynthesizedBeat(
                beat=b,
                wav_path=Path("/tmp/fake.wav"),
                audio_24k=np.zeros(2400, dtype=np.float32),
                start_ms=(i * 4000),
                end_ms=((i + 1) * 4000),
                speech_end_ms=((i + 1) * 4000 - 200),
            )
            for i, b in enumerate(plan.beats)
        ]
        events = generate_sfx_events(beats_synth, [], skills_by_id=skills)
        # Beat 2 (idx=1) already emits 1 whoosh_in at 4000ms; the skill's whoosh at 3940ms MUST be suppressed!
        beat2_whooshes = [e for e in events if e["type"] == "whoosh_in" and 3700 <= e["at_ms"] <= 4300]
        self.assertEqual(len(beat2_whooshes), 1)
        # Skill pop cue at 4500ms must be present
        beat2_pops = [e for e in events if e["type"] == "ui_pop" and e["at_ms"] == 4500]
        self.assertEqual(len(beat2_pops), 1)

        tl = build_timeline_dict(
            topic="ripgrep",
            fps=60,
            duration_ms=24000,
            beats_synth=beats_synth,
            words=[],
            sfx_events=events,
            skills_by_id=skills,
        )
        validated = VideoTimelineV2.model_validate(tl)
        self.assertEqual(validated.beats[1].skill_id, "zoom_sfx")
        self.assertIn("zoom_sfx", validated.skills)


if __name__ == "__main__":
    unittest.main()
