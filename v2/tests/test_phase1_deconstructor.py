"""Deterministic Phase 1 tests for Tutorial Deconstructor, schema gate, keyframes, and transients."""

from __future__ import annotations

import json
import math
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import jsonschema
import numpy as np
from pydantic import ValidationError

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from v2.skills_compiler.deconstructor import deconstruct_tutorial
from v2.skills_compiler.ingest import TranscriptSegment, TranscriptWord
from v2.skills_compiler.multimodal_extract import (
    detect_audio_transients,
    extract_ui_keyframes,
    filter_tutorial_windows,
)
from v2.skills_compiler.skill_schema import (
    EditingSkill,
    validate_and_finalize_skill,
)
from v2.skills_compiler.vlm_compiler import check_vram_for_ollama


def _valid_skill_dict() -> dict:
    return {
        "skill_id": "punch_in_emphasis_v1",
        "name": "Punch-in Emphasis Cut",
        "category": "camera_move",
        "source_url": "https://example.com/tutorial",
        "source_nle": "after_effects",
        "narrative_intent": ["pattern_interrupt", "emphasize_key_claim"],
        "trigger_condition": "Speaker delivers a high-impact stat or punchline",
        "anti_patterns": [
            "Do not use twice within 4 seconds",
            "Avoid if text is near frame edges",
        ],
        "transforms": [
            {
                "property": "scale",
                "from_val": 1.0,
                "to_val": 1.18,
                "duration_ms": 180,
                "easing": "cubic-bezier(0.16, 1, 0.3, 1)",
            }
        ],
        "hold_ms": 1200,
        "audio_cues": [{"sfx_type": "whoosh", "offset_ms": 140, "gain_db": -14.0}],
        "before_window_sec": [0.0, 1.5],
        "after_window_sec": [4.0, 6.5],
        "compiler_target": "remotion_interpolate",
        "implementation_notes": "Smooth scale 1.0 -> 1.18 over 180ms with pre-cut subtle whoosh.",
    }


def _create_synthetic_tutorial_video(out_mp4: Path, transient_sec: float = 4.14) -> None:
    """Create a real 6.5s 30fps MP4 (3 distinct UI scenes) + WAV with a sub-bass/air SFX transient."""
    sr = 16000
    dur = 6.5
    n_samples = int(sr * dur)
    t = np.arange(n_samples, dtype=np.float32) / sr

    # Quiet -50dB room hum across whole clip
    rng = np.random.default_rng(42)
    audio = 0.002 * rng.standard_normal(n_samples).astype(np.float32)

    # Non-vocal SFX transient: 140 Hz sub-bass impact + broadband air whoosh
    mask = (t >= transient_sec) & (t <= transient_sec + 0.14)
    local_t = t[mask] - transient_sec
    env = np.exp(-local_t / 0.045) * np.sin(np.pi * np.minimum(1.0, local_t / 0.14))
    burst = 0.65 * env * (
        0.55 * np.sin(2.0 * np.pi * 140.0 * local_t)
        + 0.45 * rng.standard_normal(len(local_t)).astype(np.float32)
    )
    audio[mask] += burst
    pcm16 = np.clip(audio * 32767.0, -32767, 32767).astype(np.int16)

    wav_path = out_mp4.with_suffix(".tmp.wav")
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16.tobytes())

    # Video: 3 distinct high-contrast visual segments (triggers FFmpeg scene diffs at 1.5s and 4.0s)
    filter_complex = (
        "color=c=#1e293b:s=640x360:r=30:d=1.5[v0];"
        "color=c=#0ea5e9:s=640x360:r=30:d=2.5[v1];"
        "color=c=#10b981:s=640x360:r=30:d=2.5[v2];"
        "[v0][v1][v2]concat=n=3:v=1:a=0,format=yuv420p[v]"
    )
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=16000:cl=mono",
            "-i",
            str(wav_path),
            "-filter_complex",
            filter_complex,
            "-map",
            "[v]",
            "-map",
            "1:a",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-c:a",
            "aac",
            "-shortest",
            str(out_mp4),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    wav_path.unlink(missing_ok=True)


class TestPhase1Deconstructor(unittest.TestCase):
    def test_schema_bounds_and_easing_validation(self) -> None:
        valid = _valid_skill_dict()
        skill = EditingSkill.model_validate(valid)
        self.assertEqual(skill.easing if hasattr(skill, "easing") else skill.transforms[0].easing, "cubic-bezier(0.16, 1, 0.3, 1)")

        # Exported JSON schema validates cleanly
        schema = EditingSkill.model_json_schema()
        jsonschema.validate(instance=skill.model_dump(), schema=schema)

        # Reject invalid bezier (x1 > 1.0)
        bad_bezier = _valid_skill_dict()
        bad_bezier["transforms"][0]["easing"] = "cubic-bezier(1.4, 0, 0.5, 1)"
        with self.assertRaises(ValidationError):
            EditingSkill.model_validate(bad_bezier)

        # Reject no-op transform (from_val == to_val)
        noop = _valid_skill_dict()
        noop["transforms"][0]["to_val"] = 1.0
        with self.assertRaises(ValidationError):
            EditingSkill.model_validate(noop)

        # Reject out-of-range after_window_sec (> 15s)
        bad_win = _valid_skill_dict()
        bad_win["after_window_sec"] = [0.0, 18.0]
        with self.assertRaises(ValidationError):
            EditingSkill.model_validate(bad_win)

        # Enforce easing <-> compiler_target consistency
        bad_spring_target = _valid_skill_dict()
        bad_spring_target["transforms"][0]["easing"] = "spring"
        bad_spring_target["compiler_target"] = "remotion_interpolate"
        with self.assertRaises(ValidationError):
            EditingSkill.model_validate(bad_spring_target)

        bad_interp_target = _valid_skill_dict()
        bad_interp_target["compiler_target"] = "remotion_spring"
        with self.assertRaises(ValidationError):
            EditingSkill.model_validate(bad_interp_target)

        # Compound multi-phase transforms via delay_ms (zoom in -> hold -> zoom out)
        compound = _valid_skill_dict()
        compound["transforms"] = [
            {
                "property": "scale",
                "from_val": 1.0,
                "to_val": 2.0,
                "delay_ms": 0,
                "duration_ms": 500,
                "easing": "cubic-bezier(0.16, 1, 0.3, 1)",
            },
            {
                "property": "scale",
                "from_val": 2.0,
                "to_val": 1.0,
                "delay_ms": 1500,
                "duration_ms": 500,
                "easing": "cubic-bezier(0.42, 0, 0.58, 1)",
            },
        ]
        parsed_compound = EditingSkill.model_validate(compound)
        self.assertEqual(parsed_compound.transforms[0].delay_ms, 0)
        self.assertEqual(parsed_compound.transforms[1].delay_ms, 1500)

        compound["transforms"][1]["delay_ms"] = -10
        with self.assertRaises(ValidationError):
            EditingSkill.model_validate(compound)

    def test_vram_preflight_fails_fast_under_threshold(self) -> None:
        fake_proc = subprocess.CompletedProcess(
            args=["nvidia-smi"],
            returncode=0,
            stdout="1250\n",
            stderr="",
        )
        with patch("v2.skills_compiler.vlm_compiler.subprocess.run", return_value=fake_proc):
            with self.assertRaises(RuntimeError) as ctx:
                check_vram_for_ollama(min_free_mib=2200)
            self.assertIn("Insufficient free GPU VRAM", str(ctx.exception))

    def test_fluff_filter_drops_sponsor_and_keeps_editing_windows(self) -> None:
        transcript = [
            TranscriptSegment(start=0.0, end=1.4, text="Hey guys subscribe and check out NordVPN sponsor today."),
            TranscriptSegment(start=1.5, end=2.5, text="First look at our boring before raw clip."),
            TranscriptSegment(start=2.6, end=4.2, text="Open keyframe scale 100 to 118 and set speed graph 80% easy ease."),
            TranscriptSegment(start=4.3, end=6.4, text="Here is the final result preview with the whoosh sound."),
        ]
        win = filter_tutorial_windows(transcript, duration_sec=6.5, use_llm=False)
        self.assertGreaterEqual(win.parameter_setup[0], 2.5)
        self.assertGreaterEqual(win.after_preview[0], 4.0)
        self.assertTrue(0.5 <= win.after_preview[1] - win.after_preview[0] <= 15.0)
        self.assertIsNotNone(win.before_preview)

    def test_window_guard_rejects_outro_and_extends_setup_to_last_keyframe(self) -> None:
        transcript = [
            TranscriptSegment(start=2.0, end=8.0, text="Welcome to Premiere Pro. Let me show you a punch-in zoom."),
            TranscriptSegment(start=28.0, end=45.0, text="Open Effect Controls and click the Position and Scale stopwatches."),
            TranscriptSegment(start=73.0, end=95.0, text="Zoom scale to 390 percent and move position onto her face."),
            TranscriptSegment(start=96.0, end=106.5, text="Let's take a look at the punch-in playback now."),
            TranscriptSegment(start=106.6, end=109.5, text="Thanks for watching! Subscribe and stay tuned."),
        ]
        bad_llm = lambda _s, _u: json.dumps({
            "before_preview": None,
            "parameter_setup": [28.0, 62.0],
            "after_preview": [105.5, 109.5],
            "fps_hint": 30,
        })
        win = filter_tutorial_windows(transcript, duration_sec=109.5, text_llm_fn=bad_llm, use_llm=True)
        self.assertGreaterEqual(win.parameter_setup[1], 95.0)
        self.assertLessEqual(win.after_preview[1], 106.7)
        self.assertGreaterEqual(win.after_preview[0], 94.5)

    def test_end_to_end_synthetic_tutorial_deconstructor_with_retry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tutorial_mp4 = root / "synthetic_tutorial.mp4"
            _create_synthetic_tutorial_video(tutorial_mp4, transient_sec=4.14)

            transcript = [
                TranscriptSegment(start=0.0, end=1.4, text="Before effect raw clip without punch in."),
                TranscriptSegment(start=1.5, end=3.9, text="Set keyframe scale 1.0 to 1.18 over 180ms, speed graph 80%."),
                TranscriptSegment(start=4.0, end=6.5, text="Here is the final result preview with the whoosh."),
            ]

            calls: list[tuple[int, int]] = []

            def fake_vlm(sys_prompt: str, user_prompt: str, images: list[Path]) -> str:
                calls.append((len(calls) + 1, len(images)))
                payload = _valid_skill_dict()
                payload["source_url"] = str(tutorial_mp4)
                # Attempt 1 deliberately returns a no-op transform to prove validation gate + retry repair
                if len(calls) == 1:
                    payload["transforms"][0]["to_val"] = 1.0
                return json.dumps(payload)

            result = deconstruct_tutorial(
                str(tutorial_mp4),
                out_dir=root / "skills",
                work_root=root / "work",
                cache_dir=root / "cache",
                use_cache=False,
                use_llm_window_filter=False,
                vlm_fn=fake_vlm,
                transcript_override=transcript,
            )

            # Retry gate ran twice (rejected no-op attempt 1, passed repaired attempt 2)
            self.assertEqual(len(calls), 2)
            self.assertGreaterEqual(calls[0][1], 2)

            # Real audio transient near 4.14s (+140ms into [4.0, 6.5] window) was detected
            self.assertTrue(
                any(abs(t.timestamp_sec - 4.14) <= 0.08 for t in result.transients),
                f"Expected transient near 4.14s, got {result.transients}",
            )

            # Validated skill.json, schema, report, and sliced reference_after.mp4 exist cleanly
            self.assertTrue(result.skill_json_path.is_file())
            self.assertTrue(result.report_path.is_file())
            self.assertIsNotNone(result.reference_clip_path)
            assert result.reference_clip_path is not None
            self.assertTrue(result.reference_clip_path.is_file())
            self.assertGreater(result.reference_clip_path.stat().st_size, 1000)

            reloaded = validate_and_finalize_skill(
                json.loads(result.skill_json_path.read_text(encoding="utf-8"))
            )
            self.assertEqual(reloaded.skill_id, "punch_in_emphasis_v1")

    def test_extract_ui_keyframes_and_transients_on_mp4(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mp4 = root / "clip.mp4"
            _create_synthetic_tutorial_video(mp4, transient_sec=4.20)
            kfs = extract_ui_keyframes(mp4, 1.4, 4.2, root / "kfs", scene_threshold=0.10, max_frames=5)
            self.assertGreaterEqual(len(kfs), 2)
            for kf in kfs:
                self.assertTrue(kf.path.is_file())
                self.assertGreater(kf.path.stat().st_size, 500)

            wav = root / "clip.wav"
            subprocess.run(
                ["ffmpeg", "-y", "-i", str(mp4), "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1", str(wav)],
                capture_output=True,
                check=True,
            )
            masked = detect_audio_transients(
                wav,
                4.0,
                6.5,
                speech_words=[TranscriptWord(word="watching", start=4.10, end=4.40)],
            )
            self.assertEqual(masked, [])


if __name__ == "__main__":
    unittest.main()
