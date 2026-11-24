"""Unit tests for Phase 4 autonomous repo ingestor, pronunciation normalizer, and deterministic critic."""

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
            "cargo install ripgrep",
        ],
        benchmarks_and_numbers=[
            "Searches huge trees in milliseconds with SIMD acceleration",
            "51.4k GitHub stars",
        ],
        verified_numbers=["51400", "51.4k", "2"],
        key_features=["Respects .gitignore automatically", "SIMD and PCRE2 regex modes"],
        readme_excerpt="ripgrep (rg) uses Rust, SIMD, UTF-8, and --pcre2 for fast code search.",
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
    metric_val: str = "Rust",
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
        notification=NotificationSpec(title="ripgrep Active", body="Respects .gitignore rules automatically"),
        screen=ScreenSpec(
            window_title="rg — Fast Search",
            mode="terminal_remotes",
            command=cmd,
            prompt="~ ❯",
            subtitle="Respects .gitignore rules",
            metric_label="ENGINE",
            metric_value=metric_val,
            progress_pct=100,
            lines=[
                ScreenLineSpec(label="REGEX", detail="Rust regex + SIMD engine", tone="cyan"),
                ScreenLineSpec(label="IGNORE", detail="Skips .gitignore by default", tone="emerald"),
                ScreenLineSpec(label="UNICODE", detail="Full UTF-8 search support", tone="amber"),
            ],
        ),
    )


def _valid_6_beat_plan() -> ScriptPlan:
    # Total words: 9 + 14 + 14 + 14 + 14 + 15 = 80 words (within 75..100 budget)
    beats = [
        _sample_beat(
            1,
            shot_type="kinetic_hook",
            camera_mode="HERO_ISOMETRIC",
            display_text="Stop waiting on slow recursive grep scans across huge trees.",  # 10 words
            highlight="recursive grep",
            cmd="rg fast README.md",
            metric_val="51.4k Stars",
        ),
        _sample_beat(
            2,
            shot_type="flow_diagram",
            camera_mode="SCREEN_FOCUS",
            display_text="Ripgrep skips ignored build folders while scanning your source files with SIMD speed.",  # 13 words
            highlight="SIMD speed",
            cmd="rg --type rust fn",
        ),
        _sample_beat(
            3,
            shot_type="laptop_3d",
            camera_mode="KEYBOARD_MACRO",
            display_text="Filter only Rust files or turn on PCRE2 lookarounds with one clean CLI flag.",  # 14 words
            highlight="PCRE2 lookarounds",
            cmd="rg --pcre2 foo",
        ),
        _sample_beat(
            4,
            shot_type="laptop_3d",
            camera_mode="SCREEN_FOCUS",
            display_text="Full UTF-8 matching handles binary checks and nested gitignore overrides out of the box.",  # 14 words
            highlight="UTF-8 matching",
            cmd="rg fast README.md",
        ),
        _sample_beat(
            5,
            shot_type="laptop_3d",
            camera_mode="HERO_ISOMETRIC",
            display_text="Install it locally via Cargo in seconds under a clean open MIT software license.",  # 14 words
            highlight="MIT software license",
            cmd="cargo install ripgrep",
            metric_val="MIT",
        ),
        _sample_beat(
            6,
            shot_type="laptop_3d",
            camera_mode="WIDE_DESK",
            display_text="Run rg inside your terminal today and keep your entire developer workflow blazing fast.",  # 14 words
            highlight="developer workflow",
            cmd="rg --type rust fn",
        ),
    ]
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
            self.assertIn("12x", [n for n in facts.verified_numbers])

    def test_script_critic_accepts_grounded_plan(self) -> None:
        res = evaluate_script_plan(_valid_6_beat_plan(), _sample_facts())
        self.assertTrue(res.passed, f"Expected pass, got violations: {res.violations}")
        self.assertGreaterEqual(res.total_words, 75)
        self.assertLessEqual(res.total_words, 100)
        self.assertLessEqual(res.beat1_words, 11)

    def test_script_critic_rejects_hallucinated_benchmark_number(self) -> None:
        plan = _valid_6_beat_plan()
        plan.beats[2].screen.metric_value = "99x Faster"
        res = evaluate_script_plan(plan, _sample_facts())
        self.assertFalse(res.passed)
        self.assertTrue(any("99x" in v for v in res.violations))

    def test_script_critic_rejects_invented_cli_flag(self) -> None:
        plan = _valid_6_beat_plan()
        plan.beats[3].screen.command = "rg --quantum-turbo README.md"
        res = evaluate_script_plan(plan, _sample_facts())
        self.assertFalse(res.passed)
        self.assertTrue(any("--quantum-turbo" in v for v in res.violations))

    def test_script_critic_bans_boilerplate_intro_and_long_hook(self) -> None:
        plan = _valid_6_beat_plan()
        plan.beats[0].display_text = "Meet ripgrep an open-source search CLI tool built in Rust for searching big directories quickly."
        plan.beats[0].highlight_phrase = "search CLI"
        res = evaluate_script_plan(plan, _sample_facts())
        self.assertFalse(res.passed)
        self.assertTrue(any("boilerplate" in v for v in res.violations))
        self.assertTrue(any("<= 11 words" in v for v in res.violations))

    def test_pronunciation_catches_unnormalized_acronyms(self) -> None:
        spoken = normalize_for_tts("Use CLI with PCRE2 and UTF-8")
        self.assertEqual(spoken, "Use C-L-I with P-C-R-E 2 and U-T-F 8")
        self.assertEqual(find_unnormalized_acronyms("Use CLI with PCRE2", spoken), [])
        self.assertIn("CLI", find_unnormalized_acronyms("Use CLI with PCRE2", "Use CLI with PCRE2"))


if __name__ == "__main__":
    unittest.main()
