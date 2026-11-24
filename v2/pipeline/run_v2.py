"""End-to-end v2 pipeline orchestrator: Script -> Kokoro-82M -> WhisperX -> SFX Mix -> Remotion + NVENC."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any
import jsonschema

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from v2.pipeline.align_whisperx import WhisperXAligner
from v2.pipeline.script_planner import build_script_plan
from v2.pipeline.sfx_mixer import generate_sfx_events, mix_master_audio
from v2.pipeline.tts_kokoro import KokoroSynthesizer


V2_ROOT = REPO_ROOT / "v2"
SCHEMA_PATH = V2_ROOT / "schema" / "timeline.schema.json"


def build_timeline_dict(
    topic: str,
    fps: int,
    duration_ms: int,
    beats_synth: list[Any],
    words: list[dict[str, Any]],
    sfx_events: list[dict[str, Any]],
) -> dict[str, Any]:
    beats_out: list[dict[str, Any]] = []
    for item in beats_synth:
        b = item.beat
        beat_dict: dict[str, Any] = {
            "id": b.id,
            "start_ms": int(item.start_ms),
            "end_ms": int(item.end_ms),
            "camera_mode": b.camera_mode,
            "accent_color": b.accent_color,
            "headline": b.headline,
            "highlight_phrase": b.highlight_phrase,
            "screen": b.screen.model_dump(exclude_none=True),
        }
        if b.notification is not None:
            beat_dict["notification"] = b.notification.model_dump()
        beats_out.append(beat_dict)

    return {
        "version": "2.0",
        "topic": topic,
        "fps": fps,
        "width": 1080,
        "height": 1920,
        "duration_ms": int(duration_ms),
        "safe_zone": {
            "top": 180,
            "bottom": 1480,
            "left": 48,
            "right": 920,
        },
        "beats": beats_out,
        "words": words,
        "sfx_events": sfx_events,
    }


def run_v2_pipeline(
    topic: str,
    out_mp4: Path,
    voice: str = "am_michael",
    speed: float = 1.08,
    fps: int = 60,
    skip_render: bool = False,
) -> Path:
    os.environ["CUDA_VISIBLE_DEVICES"] = ""

    work_dir = V2_ROOT / "out" / "run_artifacts"
    work_dir.mkdir(parents=True, exist_ok=True)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    print(f"✍️  [1/5] Planning 6-beat choreography for '{topic}'...")
    plan = build_script_plan(topic)

    print(f"🎙️  [2/5] Synthesizing CPU Kokoro-82M speech (voice={voice}, speed={speed})...")
    tts = KokoroSynthesizer(voice=voice, speed=speed)
    beats_synth, narration_wav, duration_ms = tts.synthesize_beats(plan.beats, work_dir)
    print(f"    -> {len(beats_synth)} beat stems synthesized ({duration_ms / 1000:.2f}s total).")

    print("⏱️  [3/5] Running CPU WhisperX forced word-level alignment...")
    aligner = WhisperXAligner(language_code="en")
    words = aligner.align_beats(beats_synth)
    print(f"    -> Aligned {len(words)} words with millisecond precision.")

    print("🎛️  [4/5] Mixing SFX + sidechain-compressed ambient bed (-14 LUFS)...")
    sfx_events = generate_sfx_events(beats_synth, words)
    master_audio_wav = mix_master_audio(narration_wav, sfx_events, duration_ms, work_dir)

    timeline = build_timeline_dict(
        topic=plan.topic,
        fps=fps,
        duration_ms=duration_ms,
        beats_synth=beats_synth,
        words=words,
        sfx_events=sfx_events,
    )
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.validate(instance=timeline, schema=schema)

    timeline_path = work_dir / "timeline.json"
    timeline_path.write_text(json.dumps(timeline, indent=2), encoding="utf-8")
    print(f"    -> Schema-validated timeline written to {timeline_path}")

    if skip_render:
        return timeline_path

    print("🎬 [5/5] Running Safe-Zone Critic + Remotion GPU (ANGLE Vulkan) + NVENC BT.709 mux...")
    render_env = os.environ.copy()
    render_env.pop("CUDA_VISIBLE_DEVICES", None)
    subprocess.run(
        [
            "npx",
            "tsx",
            "scripts/render_v2.ts",
            "--timeline",
            str(timeline_path),
            "--audio",
            str(master_audio_wav),
            "--out",
            str(out_mp4),
        ],
        cwd=str(V2_ROOT),
        env=render_env,
        check=True,
    )
    return out_mp4


def main() -> None:
    parser = argparse.ArgumentParser(description="ai_video_agent v2 Autonomous Pipeline")
    parser.add_argument("--topic", type=str, default="rclone", help="Product/topic name or URL")
    parser.add_argument("--out", type=str, default="v2/out/rclone_v2.mp4", help="Final MP4 output path")
    parser.add_argument("--voice", type=str, default="am_michael", help="Kokoro voice preset")
    parser.add_argument("--speed", type=float, default=1.08, help="Speech rate multiplier")
    parser.add_argument("--fps", type=int, default=60, choices=[30, 60], help="Output FPS")
    parser.add_argument("--skip-render", action="store_true", help="Stop after generating timeline.json and master_audio.wav")
    args = parser.parse_args()

    out_path = Path(args.out)
    if not out_path.is_absolute():
        out_path = REPO_ROOT / out_path

    result = run_v2_pipeline(
        topic=args.topic,
        out_mp4=out_path,
        voice=args.voice,
        speed=args.speed,
        fps=args.fps,
        skip_render=args.skip_render,
    )
    print(f"🎉 [v2 Complete] Output ready: {result}")


if __name__ == "__main__":
    main()
