"""Unit tests for v2 Phase 2 audio, alignment, and timeline schema pipeline."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
import jsonschema

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from v2.pipeline.align_whisperx import WhisperXAligner
from v2.pipeline.cache import StageCache, sha256_json
from v2.pipeline.pronunciation import normalize_for_tts
from v2.pipeline.script_planner import build_script_plan
from v2.pipeline.sfx_mixer import (
    DEFAULT_SFX_DIR,
    FOLEY_BANK_FILES,
    LoudnessMetrics,
    assert_broadcast_loudness,
)
from v2.schema.timeline_model import VideoTimelineV2


class TestPhase2Pipeline(unittest.TestCase):
    def test_script_plan_rclone_has_6_beats_and_valid_highlights(self) -> None:
        plan = build_script_plan("https://github.com/rclone/rclone.git")
        self.assertEqual(len(plan.beats), 6)
        for beat in plan.beats:
            self.assertLessEqual(len(beat.display_text), 140)
            self.assertIn(beat.highlight_phrase.lower(), beat.display_text.lower())
        self.assertIn("R-clone", plan.beats[5].spoken_text)
        self.assertIn("RCLONE", plan.beats[5].display_text)
        self.assertIn("NaCl SecretBox", plan.beats[3].display_text)
        self.assertIn("XSalsa20", plan.beats[3].screen.metric_value or "")

    def test_pronunciation_normalizer(self) -> None:
        self.assertEqual(
            normalize_for_tts("Comment RCLONE for NaCl SecretBox"),
            "Comment R-clone for Nackle SecretBox",
        )

    def test_reconcile_tokens_guarantees_monotonic_words(self) -> None:
        tokens = ["Rclone", "Crypt", "locks", "every", "file", "with", "XSalsa20."]
        raw = [
            {"word": "R-clone", "start": 0.1, "end": 0.4},
            {"word": "Crypt", "start": 0.45, "end": 0.8},
            {"word": "X-Salsa", "start": 2.0, "end": 2.3},
            {"word": "20", "start": 2.3, "end": 2.6},
        ]
        words = WhisperXAligner._reconcile_tokens(
            raw_words=raw,
            display_tokens=tokens,
            beat_start_ms=1000,
            beat_speech_end_ms=4000,
            beat_id=4,
            highlight_phrase="XSalsa20",
        )
        self.assertEqual(len(words), len(tokens))
        prev_end = 1000
        for w in words:
            self.assertGreaterEqual(w["start_ms"], prev_end)
            self.assertGreater(w["end_ms"], w["start_ms"])
            self.assertLessEqual(w["end_ms"], 4000)
            prev_end = w["end_ms"]
        self.assertTrue(words[-1]["emphasis"])

    def test_dummy_timeline_validates_against_schema(self) -> None:
        schema = json.loads((REPO_ROOT / "v2/schema/timeline.schema.json").read_text())
        dummy = json.loads((REPO_ROOT / "v2/schema/dummy_timeline.json").read_text())
        jsonschema.validate(instance=dummy, schema=schema)
        VideoTimelineV2.model_validate(dummy)

    def test_pydantic_single_source_matches_exported_json_schema(self) -> None:
        on_disk = json.loads((REPO_ROOT / "v2/schema/timeline.schema.json").read_text())
        generated = VideoTimelineV2.model_json_schema()
        generated["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        generated["$id"] = "https://ai-video-agent.local/schemas/timeline.schema.json"
        self.assertEqual(on_disk, generated)

    def test_stage_cache_hit_and_miss(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = StageCache(Path(tmp), enabled=True)
            key = sha256_json({"k": 1})
            self.assertFalse(cache.has_files("align", key, ["words.json"]))
            cache.store_json("align", key, "words.json", [{"word": "hi"}])
            self.assertTrue(cache.has_files("align", key, ["words.json"]))
            self.assertEqual(cache.load_json("align", key, "words.json"), [{"word": "hi"}])

    def test_broadcast_loudness_assertions(self) -> None:
        assert_broadcast_loudness(LoudnessMetrics(-14.05, 1.7, -1.9, "linear"))
        with self.assertRaises(RuntimeError):
            assert_broadcast_loudness(LoudnessMetrics(-14.6, 0.9, -1.9, "linear"))
        with self.assertRaises(RuntimeError):
            assert_broadcast_loudness(LoudnessMetrics(-14.0, 4.2, -1.2, "linear"))
        with self.assertRaises(RuntimeError):
            assert_broadcast_loudness(LoudnessMetrics(-14.0, 3.5, -1.8, "dynamic"))

    def test_real_foley_assets_present(self) -> None:
        for files in FOLEY_BANK_FILES.values():
            for fname in files:
                self.assertTrue((DEFAULT_SFX_DIR / fname).is_file(), f"Missing {fname}")


if __name__ == "__main__":
    unittest.main()
