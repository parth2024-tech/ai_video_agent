"""Unit tests for Phase 4/4.5 repo ingestor, pronunciation normalizer, and anti-slop critics."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from v2.pipeline.pronunciation import find_unnormalized_acronyms, normalize_for_tts
from v2.pipeline.repo_ingestor import RepoFacts, ingest_repo
from v2.pipeline.script_critic import evaluate_script_plan
from v2.pipeline.script_planner import (
    BeatPlan,
    NotificationSpec,
    ScreenLineSpec,
    ScreenSpec,
    ScriptPlan,
)


def _sample_facts() -> RepoFacts:
    return RepoFacts(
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
        benchmarks_and_numbers=[
            "Searches huge trees in 0.082s with SIMD acceleration",
            "51.4k GitHub stars",
        ],
        verified_numbers=["51400", "51.4k", "0.082s", "0.082", "2"],
        key_features=["Respects .gitignore automatically", "SIMD and PCRE2 regex modes"],
        readme_excerpt="ripgrep (rg) uses Rust, SIMD, UTF-8, --json, and --pcre2 for fast code search.",
        facts_sha256="abc123",
    )


def _sample_beat(
    bid: int,
    *,
    shot_type: str = "laptop_3d",
    camera_mode: str = "HERO_ISOMETRIC",
    display_text: str = "Search millions of lines using SIMD Rust filters cleanly.",
    highlight: str = "SIMD Rust",
    cmd: str = "rg --type rust fn",
    metric_val: str = "Rust CLI",
    unique_tag: str = "default",
) -> BeatPlan:
    return BeatPlan(
        id=bid,
        eyebrow=f"0{bid} / SEARCH",
        shot_type=shot_type,  # type: ignore[arg-type]
        display_text=display_text,
        spoken_text=normalize_for_tts(display_text),
        highlight_phrase=highlight,
        camera_mode=camera_mode,  # type: ignore[arg-type]
        accent_color="#00F0FF",
        notification=NotificationSpec(
            title=f"rg Mode {unique_tag}",
            body=f"Respects ignore rules for {unique_tag}",
        ),
        screen=ScreenSpec(
            window_title=f"rg — {unique_tag}",
            mode="terminal_remotes",
            command=cmd,
            prompt="~ ❯",
            subtitle=f"{unique_tag} active",
            metric_label="ENGINE",
            metric_value=metric_val,
            progress_pct=100,
            lines=[
                ScreenLineSpec(label="REGEX", detail=f"Rust regex pass ({unique_tag})", tone="cyan"),
                ScreenLineSpec(label="IGNORE", detail=f"Skips ignored dirs ({unique_tag})", tone="emerald"),
                ScreenLineSpec(label="OUT", detail=f"Streams matches ({unique_tag})", tone="amber"),
            ],
        ),
    )


def _valid_6_beat_plan() -> ScriptPlan:
    beats = [
        _sample_beat(
            1,
            shot_type="kinetic_hook",
            camera_mode="HERO_ISOMETRIC",
            display_text="Stop waiting on slow recursive grep scans across huge trees.",  # 10 words
            highlight="recursive grep",
            cmd="rg fast README.md",
            metric_val="51.4k Stars",
            unique_tag="hook grep scans",
        ),
        _sample_beat(
            2,
            shot_type="flow_diagram",
            camera_mode="SCREEN_FOCUS",
            display_text="Ripgrep skips ignored build folders while scanning source files with SIMD speed.",  # 13 words
            highlight="SIMD speed",
            cmd="rg --type rust fn",
            unique_tag="ignored folders SIMD",
        ),
        _sample_beat(
            3,
            shot_type="laptop_3d",
            camera_mode="KEYBOARD_MACRO",
            display_text="Filter Rust files or turn on --pcre2 lookarounds with one clean CLI flag.",  # 13 words
            highlight="PCRE2 lookarounds",
            cmd="rg --pcre2 foo",
            unique_tag="pcre2 lookarounds",
        ),
        _sample_beat(
            4,
            shot_type="laptop_3d",
            camera_mode="SCREEN_FOCUS",
            display_text="Full UTF-8 matching handles binary checks and nested .gitignore overrides automatically.",  # 12 words
            highlight="UTF-8 matching",
            cmd="rg fast README.md",
            unique_tag="UTF-8 binary matching",
        ),
        _sample_beat(
            5,
            shot_type="laptop_3d",
            camera_mode="HERO_ISOMETRIC",
            display_text="Emit structured output cleanly using --json across any large repository search.",  # 12 words
            highlight="--json",
            cmd="rg --json foo",
            metric_val="0.082s",
            unique_tag="json repository search",
        ),
        _sample_beat(
            6,
            shot_type="laptop_3d",
            camera_mode="WIDE_DESK",
            display_text="Install ripgrep via Cargo today and keep your terminal searches blazing fast.",  # 13 words
            highlight="Install ripgrep",
            cmd="cargo install ripgrep",
            metric_val="MIT License",
            unique_tag="cargo install terminal",
        ),
    ]
    # Expand Beats 2 & 4 cleanly to hit ~78 words inside [75..100]
    beats[1].display_text = "Ripgrep skips ignored build folders automatically while scanning your source trees with SIMD speed."
    beats[1].spoken_text = normalize_for_tts(beats[1].display_text)
    beats[3].display_text = "Full UTF-8 matching handles binary file checks and nested .gitignore override rules cleanly."
    beats[3].spoken_text = normalize_for_tts(beats[3].display_text)
    beats[4].display_text = "Emit clean structured matches in 0.082s using --json across any large codebase today."
    beats[4].spoken_text = normalize_for_tts(beats[4].display_text)
    return ScriptPlan(topic="ripgrep", product_name="ripgrep", beats=beats)


class TestPhase4Pipeline(unittest.TestCase):
    def test_local_repo_ingestion_extracts_cargo_and_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "mytool"
            root.mkdir()
            (root / "Cargo.toml").write_text(
                '[package]\nname = "mytool"\nlicense = "MIT"\ndescription = "Fast tool"\n\n[[bin]]\nname = "mt"\n',
                encoding="utf-8",
            )
            (root / "README.md").write_text(
                "# mytool\n\nFast CLI scanner that runs 12x faster than legacy tools.\n\n```bash\n$ mt scan --fast src/\n```\n",
                encoding="utf-8",
            )
            facts = ingest_repo(str(root), cache_dir=Path(tmp) / "cache", use_cache=False)
            self.assertEqual(facts.repo_name, "mytool")
            self.assertIn("mt", facts.binary_names)
            self.assertIn("mt scan --fast src/", facts.cli_commands)
            self.assertEqual(facts.license, "MIT")
            self.assertEqual(facts.primary_language, "Rust")
            self.assertIn("12x", facts.verified_numbers)

    def test_pronunciation_units_flags_and_dotfiles(self) -> None:
        self.assertEqual(normalize_for_tts("0.082s"), "0.082 seconds")
        self.assertEqual(normalize_for_tts("48.2 GB"), "48.2 gigabytes")
        self.assertEqual(normalize_for_tts("70.3k"), "70.3 thousand")
        self.assertEqual(normalize_for_tts("-n -w"), "dash N and dash W")
        self.assertEqual(normalize_for_tts("--json"), "dash dash JSON")
        self.assertEqual(normalize_for_tts(".gitignore"), "dot git ignore")
        self.assertEqual(normalize_for_tts(".env"), "dot E N V")

    def test_pronunciation_catches_unnormalized_acronyms(self) -> None:
        spoken = normalize_for_tts("Use CLI with PCRE2 and UTF-8")
        self.assertEqual(spoken, "Use C-L-I with P-C-R-E 2 and U-T-F 8")
        self.assertEqual(find_unnormalized_acronyms("Use CLI with PCRE2", spoken), [])
        self.assertIn("CLI", find_unnormalized_acronyms("Use CLI with PCRE2", "Use CLI with PCRE2"))

    def test_script_critic_accepts_grounded_plan(self) -> None:
        res = evaluate_script_plan(_valid_6_beat_plan(), _sample_facts())
        self.assertTrue(res.passed, f"Expected pass, got violations: {res.violations}")
        self.assertGreaterEqual(res.total_words, 75)
        self.assertLessEqual(res.total_words, 100)
        self.assertLessEqual(res.beat1_words, 11)

    def test_script_critic_rejects_hallucinated_benchmark_number(self) -> None:
        facts_with_ghz = _sample_facts()
        facts_with_ghz.verified_numbers.append("5.2")
        facts_with_ghz.benchmarks_and_numbers.append("i9-12900K 5.2 GHz")
        plan_bad = _valid_6_beat_plan()
        plan_bad.beats[2].display_text = "Filter Rust files 5.2x faster using --pcre2 lookarounds on every repository."
        plan_bad.beats[2].spoken_text = normalize_for_tts(plan_bad.beats[2].display_text)
        res_unit = evaluate_script_plan(plan_bad, facts_with_ghz)
        self.assertFalse(res_unit.passed)
        self.assertTrue(any("5.2x" in v for v in res_unit.violations))

        plan = _valid_6_beat_plan()
        plan.beats[2].screen.metric_value = "99x Faster"
        res = evaluate_script_plan(plan, _sample_facts())
        self.assertFalse(res.passed)
        self.assertTrue(any("99x" in v for v in res.violations))

    def test_script_critic_rejects_invented_cli_flag(self) -> None:
        facts_with_ghz = _sample_facts()
        facts_with_ghz.verified_numbers.append("5.2")
        facts_with_ghz.benchmarks_and_numbers.append("i9-12900K 5.2 GHz")
        plan_bad = _valid_6_beat_plan()
        plan_bad.beats[2].display_text = "Filter Rust files 5.2x faster using --pcre2 lookarounds on every repository."
        plan_bad.beats[2].spoken_text = normalize_for_tts(plan_bad.beats[2].display_text)
        res_unit = evaluate_script_plan(plan_bad, facts_with_ghz)
        self.assertFalse(res_unit.passed)
        self.assertTrue(any("5.2x" in v for v in res_unit.violations))

        plan = _valid_6_beat_plan()
        plan.beats[3].screen.command = "rg --quantum-turbo README.md"
        res = evaluate_script_plan(plan, _sample_facts())
        self.assertFalse(res.passed)
        self.assertTrue(any("--quantum-turbo" in v for v in res.violations))

    def test_script_critic_bans_boilerplate_intro_and_long_hook(self) -> None:
        facts_with_ghz = _sample_facts()
        facts_with_ghz.verified_numbers.append("5.2")
        facts_with_ghz.benchmarks_and_numbers.append("i9-12900K 5.2 GHz")
        plan_bad = _valid_6_beat_plan()
        plan_bad.beats[2].display_text = "Filter Rust files 5.2x faster using --pcre2 lookarounds on every repository."
        plan_bad.beats[2].spoken_text = normalize_for_tts(plan_bad.beats[2].display_text)
        res_unit = evaluate_script_plan(plan_bad, facts_with_ghz)
        self.assertFalse(res_unit.passed)
        self.assertTrue(any("5.2x" in v for v in res_unit.violations))

        plan = _valid_6_beat_plan()
        plan.beats[0].display_text = (
            "Meet ripgrep an open-source search CLI tool built in Rust for searching big directories quickly."
        )
        plan.beats[0].highlight_phrase = "search CLI"
        res = evaluate_script_plan(plan, _sample_facts())
        self.assertFalse(res.passed)
        self.assertTrue(any("boilerplate" in v for v in res.violations))
        self.assertTrue(any("<= 11 words" in v for v in res.violations))

    def test_script_critic_catches_recycled_rows_placeholders_and_slop(self) -> None:
        facts_with_ghz = _sample_facts()
        facts_with_ghz.verified_numbers.append("5.2")
        facts_with_ghz.benchmarks_and_numbers.append("i9-12900K 5.2 GHz")
        plan_bad = _valid_6_beat_plan()
        plan_bad.beats[2].display_text = "Filter Rust files 5.2x faster using --pcre2 lookarounds on every repository."
        plan_bad.beats[2].spoken_text = normalize_for_tts(plan_bad.beats[2].display_text)
        res_unit = evaluate_script_plan(plan_bad, facts_with_ghz)
        self.assertFalse(res_unit.passed)
        self.assertTrue(any("5.2x" in v for v in res_unit.violations))

        plan = _valid_6_beat_plan()
        # Recycle same row across 3 beats (> 2 max)
        for idx in (0, 1, 2):
            plan.beats[idx].screen.lines[0].detail = "Repeated metric detail"
        # Leak placeholders & bare badges
        plan.beats[1].notification.title = "Flow Diagram"  # type: ignore[union-attr]
        plan.beats[2].screen.metric_value = "8"
        plan.beats[3].display_text = "Ripgrep demonstrates superior performance across large source repositories cleanly."
        plan.beats[3].highlight_phrase = "superior performance"
        plan.beats[3].spoken_text = normalize_for_tts(plan.beats[3].display_text)
        # Strip CTA on Beat 6
        plan.beats[5].display_text = "Ripgrep parses source files quietly in Rust under MIT license rules."
        plan.beats[5].highlight_phrase = "source files"
        plan.beats[5].spoken_text = normalize_for_tts(plan.beats[5].display_text)
        plan.beats[5].notification.title = "MIT Engine"  # type: ignore[union-attr]
        plan.beats[5].notification.body = "Quiet MIT parser"  # type: ignore[union-attr]
        plan.beats[5].screen.command = "rg fast README.md"
        plan.beats[5].screen.subtitle = "MIT Parser"

        res = evaluate_script_plan(plan, _sample_facts())
        self.assertFalse(res.passed)
        joined = "\n".join(res.violations)
        self.assertIn("Recycled terminal row detail", joined)
        self.assertIn("Flow Diagram", joined)
        self.assertIn("bare numeric badge", joined)
        self.assertIn("academic/AI-slop", joined)
        self.assertIn("closing CTA", joined)


if __name__ == "__main__":
    unittest.main()
