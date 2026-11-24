"""Unit tests for v2 Phase 2 audio, alignment, and timeline schema pipeline."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest
import jsonschema

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from v2.pipeline.align_whisperx import WhisperXAligner
from v2.pipeline.script_planner import build_script_plan


class TestPhase2Pipeline(unittest.TestCase):
    def test_script_plan_rclone_has_6_beats_and_valid_highlights(self) -> None:
        plan = build_script_plan("https://github.com/rclone/rclone.git")
        self.assertEqual(len(plan.beats), 6)
        for beat in plan.beats:
            self.assertLessEqual(len(beat.headline), 140)
            self.assertIn(beat.highlight_phrase.lower(), beat.headline.lower())

    def test_reconcile_tokens_guarantees_monotonic_words(self) -> None:
        tokens = ["Rclone", "Crypt", "locks", "every", "file", "with", "AES-256."]
        raw = [
            {"word": "Rclone", "start": 0.1, "end": 0.4},
            {"word": "Crypt", "start": 0.45, "end": 0.8},
            # Intentionally skip middle words to exercise interpolation
            {"word": "AES-256", "start": 2.0, "end": 2.6},
        ]
        words = WhisperXAligner._reconcile_tokens(
            raw_words=raw,
            headline_tokens=tokens,
            beat_start_ms=1000,
            beat_speech_end_ms=4000,
            beat_id=4,
            highlight_phrase="AES-256",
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


if __name__ == "__main__":
    unittest.main()
