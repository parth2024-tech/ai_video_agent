"""End-to-end v2 pipeline orchestrator with SHA-256 stage cache & broadcast audio gates."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any
import jsonschema
import numpy as np
import soundfile as sf

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from v2.pipeline.align_whisperx import WhisperXAligner
from v2.pipeline.cache import StageCache, hash_directory_manifest, sha256_file, sha256_json
from v2.pipeline.cue_binder import bind_micro_cues_to_words
from v2.pipeline.director_agent import generate_grounded_script_plan
from v2.pipeline.repo_ingestor import RepoFacts, ingest_repo
from v2.pipeline.script_planner import ScriptPlan, apply_style_to_script_plan, build_script_plan
from v2.pipeline.sfx_mixer import (
    DEFAULT_SFX_DIR,
    DSP_SPEC_VERSION,
    LoudnessMetrics,
    assert_broadcast_loudness,
    generate_sfx_events,
    mix_master_audio,
)
from v2.pipeline.tts_kokoro import KokoroSynthesizer, SynthesizedBeat
from v2.pipeline.visual_skill_critic import (
    audit_and_refine_rendered_skills,
    audit_dead_frames_across_timeline,
)
from v2.schema.timeline_model import VideoTimelineV2
from v2.skills_compiler.skill_retriever import load_compiled_skills, skill_duration_ms
from v2.skills_compiler.style_retriever import select_style_for_topic


V2_ROOT = REPO_ROOT / "v2"
SCHEMA_PATH = V2_ROOT / "schema" / "timeline.schema.json"
CACHE_DIR = V2_ROOT / ".cache"


def build_timeline_dict(
    topic: str,
    fps: int,
    duration_ms: int,
    beats_synth: list[SynthesizedBeat],
    words: list[dict[str, Any]],
    sfx_events: list[dict[str, Any]],
    skills_by_id: dict[str, Any] | None = None,
    style: Any = None,
) -> dict[str, Any]:
    beats_out: list[dict[str, Any]] = []
    embedded_skills: dict[str, Any] = {}
    for item in beats_synth:
        b = item.beat
        beat_dict: dict[str, Any] = {
            "id": b.id,
            "start_ms": int(item.start_ms),
            "end_ms": int(item.end_ms),
            "eyebrow": b.eyebrow,
            "shot_type": b.shot_type,
            "camera_mode": b.camera_mode,
            "accent_color": b.accent_color,
            "display_text": b.display_text,
            "spoken_text": b.spoken_text,
            "highlight_phrase": b.highlight_phrase,
            "screen": b.screen.model_dump(exclude_none=True),
        }
        if b.notification is not None:
            beat_dict["notification"] = b.notification.model_dump()
        beat_dict["show_callout"] = bool(getattr(b, "show_callout", True))
        beat_dict["surface_mode"] = str(getattr(b, "surface_mode", "default"))
        raw_cues = getattr(b, "micro_cues", None) or []
        beat_dict["micro_cues"] = [
            c.model_dump() if hasattr(c, "model_dump") else dict(c) for c in raw_cues
        ]
        skill_id = getattr(b, "skill_id", None)
        if skill_id and skills_by_id and skill_id in skills_by_id:
            beat_dict["skill_id"] = skill_id
            s_obj = skills_by_id[skill_id]
            embedded_skills[skill_id] = s_obj.model_dump() if hasattr(s_obj, "model_dump") else s_obj
        beats_out.append(beat_dict)

    out_dict: dict[str, Any] = {
        "version": "2.0",
        "topic": topic,
        "fps": fps,
        "width": 1080,
        "height": 1920,
        "duration_ms": int(duration_ms),
        "safe_zone": {
            "top": 140,
            "bottom": 1760,
            "left": 54,
            "right": 1026,
        },
        "beats": beats_out,
        "words": words,
        "sfx_events": sfx_events,
        "skills": embedded_skills,
    }
    if style is not None:
        out_dict["style"] = style.model_dump() if hasattr(style, "model_dump") else style
    return out_dict


def _sfx_pack_fingerprint(sfx_dir: Path) -> str:
    return hash_directory_manifest(sfx_dir, "*.wav")


def run_v2_pipeline(
    topic: str = "rclone",
    out_mp4: Path | None = None,
    repo: str | None = None,
    voice: str = "am_michael",
    speed: float = 1.12,
    pause_ms: int = 140,
    fps: int = 60,
    concurrency: int = 2,
    skip_render: bool = False,
    use_cache: bool = True,
    style: str = "auto",
) -> Path:
    work_dir = V2_ROOT / "out" / "run_artifacts"
    work_dir.mkdir(parents=True, exist_ok=True)
    cache = StageCache(CACHE_DIR, enabled=use_cache)

    repo_source = repo
    if repo_source is None and (
        topic.startswith("http://")
        or topic.startswith("https://")
        or topic.startswith("git@github.com:")
        or ("/" in topic and not Path(topic).is_file())
    ):
        repo_source = topic

    plan: ScriptPlan
    if repo_source:
        print(f"🔎 [0/5] Ingesting repository facts from '{repo_source}'...")
        facts: RepoFacts = ingest_repo(repo_source, cache_dir=CACHE_DIR, use_cache=use_cache)
        (work_dir / "repo_facts.json").write_text(
            facts.model_dump_json(indent=2), encoding="utf-8"
        )
        print(
            f"    -> Grounded {facts.owner}/{facts.repo_name} ({facts.primary_language}, "
            f"{facts.stars_display or 'N/A'} stars, {len(facts.cli_commands)} CLI snippets)"
        )
        selected_style = select_style_for_topic(
            f"{facts.repo_name} {facts.primary_language} {facts.tagline} {' '.join(facts.key_features[:4])}",
            requested_style=style,
        )
        print(f"✍️  [1/5] Generating critic-verified choreography via Director Agent (style={selected_style.style_id})...")
        plan, provider = generate_grounded_script_plan(
            facts, cache_dir=CACHE_DIR, use_cache=use_cache, style=selected_style
        )
        print(f"    -> Passed grounding & retention critic via {provider} ({len(plan.beats)} beats, style={selected_style.style_id}).")
        if out_mp4 is None:
            safe_slug = "".join(c if c.isalnum() or c in "-_" else "_" for c in facts.repo_name.lower())
            out_mp4 = V2_ROOT / "out" / f"{safe_slug}_v2.mp4"
    else:
        selected_style = select_style_for_topic(topic, requested_style=style)
        print(f"✍️  [1/5] Planning choreography for '{topic}' (style={selected_style.style_id})...")
        base_plan = build_script_plan(topic)
        compiled_skill_ids = list(load_compiled_skills().keys())
        plan = (
            base_plan
            if (style == "auto" and selected_style.style_id == "dark_macbook_studio_v1" and not compiled_skill_ids)
            else apply_style_to_script_plan(base_plan, selected_style, available_skill_ids=compiled_skill_ids)
        )
        if out_mp4 is None:
            safe_slug = "".join(c if c.isalnum() or c in "-_" else "_" for c in topic.lower().replace(" ", "_")).strip("_") or "video"
            out_mp4 = V2_ROOT / "out" / f"{safe_slug}_v2.mp4"

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    os.environ["CUDA_VISIBLE_DEVICES"] = ""

    # Stage 2: TTS (content-addressed cache)
    tts_key = sha256_json(
        {
            "beats": [{"id": b.id, "spoken_text": b.spoken_text} for b in plan.beats],
            "voice": voice,
            "speed": speed,
            "pause_ms": pause_ms,
            "model": KokoroSynthesizer.TTS_SPEC_VERSION,
        }
    )
    tts_expected = ["manifest.json", "narration_raw.wav"] + [
        f"beat_{b.id}.wav" for b in plan.beats
    ]
    if cache.has_files("tts", tts_key, tts_expected):
        print(f"🎙️  [2/5] Cache HIT for Kokoro-82M TTS ({tts_key[:10]})...")
        manifest = cache.load_json("tts", tts_key, "manifest.json")
        narration_wav = cache.copy_from_cache(
            "tts", tts_key, "narration_raw.wav", work_dir / "narration_raw.wav"
        )
        duration_ms = int(manifest["duration_ms"])
        beats_synth: list[SynthesizedBeat] = []
        beat_by_id = {b.id: b for b in plan.beats}
        for bm in manifest["beats"]:
            bid = int(bm["id"])
            wav_path = cache.copy_from_cache(
                "tts", tts_key, f"beat_{bid}.wav", work_dir / f"beat_{bid}.wav"
            )
            audio_24k, _ = sf.read(str(wav_path), dtype="float32")
            beats_synth.append(
                SynthesizedBeat(
                    beat=beat_by_id[bid],
                    wav_path=wav_path,
                    audio_24k=np.asarray(audio_24k, dtype=np.float32),
                    start_ms=int(bm["start_ms"]),
                    end_ms=int(bm["end_ms"]),
                    speech_end_ms=int(bm["speech_end_ms"]),
                )
            )
    else:
        print(
            f"🎙️  [2/5] Synthesizing CPU Kokoro-82M speech (voice={voice}, speed={speed}, pause={pause_ms}ms)..."
        )
        tts = KokoroSynthesizer(voice=voice, speed=speed, pause_ms=pause_ms)
        beats_synth, narration_wav, duration_ms, calibrated_wpm = tts.synthesize_calibrated(
            plan.beats, work_dir
        )
        print(
            f"    -> Calibrated TTS: {duration_ms / 1000:.2f}s ({calibrated_wpm:.1f} WPM, speed={tts.speed:.2f})."
        )
        if cache.enabled:
            cache.copy_into_cache("tts", tts_key, narration_wav, "narration_raw.wav")
            for sb in beats_synth:
                cache.copy_into_cache("tts", tts_key, sb.wav_path, f"beat_{sb.beat.id}.wav")
            cache.store_json(
                "tts",
                tts_key,
                "manifest.json",
                {
                    "duration_ms": duration_ms,
                    "beats": [
                        {
                            "id": sb.beat.id,
                            "start_ms": sb.start_ms,
                            "end_ms": sb.end_ms,
                            "speech_end_ms": sb.speech_end_ms,
                        }
                        for sb in beats_synth
                    ],
                },
            )

    # Stage 3: WhisperX Alignment (content-addressed cache)
    narration_sha = sha256_file(narration_wav)
    align_key = sha256_json(
        {
            "narration_sha": narration_sha,
            "texts": [
                {
                    "id": b.id,
                    "display_text": b.display_text,
                    "spoken_text": b.spoken_text,
                    "highlight": b.highlight_phrase,
                }
                for b in plan.beats
            ],
            "aligner": "whisperx-wav2vec2-en-v2",
        }
    )
    if cache.has_files("align", align_key, ["words.json"]):
        print(f"⏱️  [3/5] Cache HIT for WhisperX alignment ({align_key[:10]})...")
        words = cache.load_json("align", align_key, "words.json")
    else:
        print("⏱️  [3/5] Running CPU WhisperX forced word-level alignment...")
        aligner = WhisperXAligner(language_code="en")
        words = aligner.align_beats(beats_synth)
        if cache.enabled:
            cache.store_json("align", align_key, "words.json", words)

    wpm = len(words) / (duration_ms / 60000.0)
    print(f"    -> {len(words)} words across {duration_ms / 1000:.2f}s ({wpm:.1f} WPM).")

    # Step 3: Bind Director micro_cues[] anchor words to WhisperX timestamps (>=550ms spacing)
    bind_micro_cues_to_words(beats_synth, words)

    # Phase 3: Enforce post-alignment beat duration fit cleanly (graceful fallback -> static framing)
    skills_by_id = load_compiled_skills()
    for sb in beats_synth:
        sid = getattr(sb.beat, "skill_id", None)
        if not sid:
            continue
        actual_ms = int(sb.end_ms - sb.start_ms)
        if sid not in skills_by_id:
            print(f"    ⚠️ Skill '{sid}' on Beat {sb.beat.id} not found in library; falling back to static framing.")
            sb.beat.skill_id = None
        elif skill_duration_ms(skills_by_id[sid]) > actual_ms:
            req_ms = skill_duration_ms(skills_by_id[sid])
            print(f"    ⚠️ Skill '{sid}' ({req_ms}ms) exceeds Beat {sb.beat.id} duration ({actual_ms}ms); falling back to static framing.")
            sb.beat.skill_id = None

    # Stage 4: Real Foley SFX + Two-Pass Linear Loudnorm (content-addressed cache)
    sfx_events = generate_sfx_events(beats_synth, words, skills_by_id=skills_by_id)
    mix_key = sha256_json(
        {
            "narration_sha": narration_sha,
            "sfx_events": sfx_events,
            "sfx_pack_sha": _sfx_pack_fingerprint(DEFAULT_SFX_DIR),
            "dsp_spec_version": DSP_SPEC_VERSION,
        }
    )
    if cache.has_files("mix", mix_key, ["master_audio.wav", "ebur128.json"]):
        print(f"🎛️  [4/5] Cache HIT for mastered broadcast audio ({mix_key[:10]})...")
        master_audio_wav = cache.copy_from_cache(
            "mix", mix_key, "master_audio.wav", work_dir / "master_audio.wav"
        )
        raw_metrics = cache.load_json("mix", mix_key, "ebur128.json")
        loudness = LoudnessMetrics(**raw_metrics)
        assert_broadcast_loudness(loudness)
    else:
        print("🎛️  [4/5] Mixing real CC0/MIT foley + two-pass linear loudnorm...")
        master_audio_wav, loudness = mix_master_audio(
            narration_wav, sfx_events, duration_ms, work_dir
        )
        if cache.enabled:
            cache.copy_into_cache("mix", mix_key, master_audio_wav, "master_audio.wav")
            cache.store_json(
                "mix",
                mix_key,
                "ebur128.json",
                {
                    "integrated_lufs": loudness.integrated_lufs,
                    "lra_lu": loudness.lra_lu,
                    "true_peak_dbtp": loudness.true_peak_dbtp,
                    "normalization_type": loudness.normalization_type,
                },
            )

    print(
        f"    -> Broadcast Master OK: I={loudness.integrated_lufs:.2f} LUFS, "
        f"LRA={loudness.lra_lu:.2f} LU, TP={loudness.true_peak_dbtp:.2f} dBTP "
        f"({loudness.normalization_type})"
    )

    timeline = build_timeline_dict(
        topic=plan.topic,
        fps=fps,
        duration_ms=duration_ms,
        beats_synth=beats_synth,
        words=words,
        sfx_events=sfx_events,
        skills_by_id=skills_by_id,
        style=plan.style,
    )
    # Validate via Single Source of Truth Pydantic v2 model + exported JSON Schema
    VideoTimelineV2.model_validate(timeline)
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.validate(instance=timeline, schema=schema)

    timeline_path = work_dir / "timeline.json"
    timeline_path.write_text(json.dumps(timeline, indent=2), encoding="utf-8")
    print(f"    -> Schema-validated timeline written to {timeline_path}")

    if skip_render:
        return timeline_path

    print(f"🎬 [5/5] Running Peak-Envelope ROI Critic + Remotion GPU (fps={fps}, concurrency={concurrency}) + Single-Pass NVENC BT.709...")
    render_env = os.environ.copy()
    render_env.pop("CUDA_VISIBLE_DEVICES", None)

    def _run_remotion_render() -> None:
        subprocess.run(
            [
                "npx",
                "tsx",
                "scripts/render_v2.ts",
                "--timeline",
                str(timeline_path),
                "--audio",
                str(master_audio_wav),
                "--fps",
                str(fps),
                "--concurrency",
                str(concurrency),
                "--out",
                str(out_mp4),
            ],
            cwd=str(V2_ROOT),
            env=render_env,
            check=True,
        )

    _run_remotion_render()
    print("👁️  [6/6] Running Dead-Frame Continuity + Phase 4 Before/After Visual Critic...")
    dead_reports = audit_dead_frames_across_timeline(
        timeline_path=timeline_path,
        rendered_mp4=out_mp4,
        rerender_fn=_run_remotion_render,
    )
    for dr in dead_reports:
        print(
            f"    -> Continuity Beat {dr.beat_id}: frozen={dr.frozen_windows}/{dr.windows_checked} ({dr.frozen_fraction*100:.0f}%), streak={dr.max_consecutive_frozen}, spikes={dr.localized_spikes}, blank={dr.interior_blank_ratio*100:.0f}%, pass={dr.passed}"
        )
    if any(b.get("skill_id") for b in timeline.get("beats", [])):
        audits = audit_and_refine_rendered_skills(
            timeline_path=timeline_path,
            rendered_mp4=out_mp4,
            rerender_fn=_run_remotion_render,
        )
        for au in audits:
            b_summary = (
                f"snap={au.layer_b.motion_snappiness}/frame={au.layer_b.framing_balance}/leg={au.layer_b.text_legibility}"
                if au.layer_b and not au.layer_b.skipped
                else "vlm=skipped"
            )
            p1_prefix = (
                f"p1(frame={au.initial_layer_b.framing_balance})->"
                if au.initial_layer_b and not au.initial_layer_b.skipped
                else ""
            )
            ov = f" [OVERRIDE: {au.override_summary}]" if au.override_applied else ""
            print(
                f"    -> Beat {au.beat_id} ({au.skill_id}): mad={au.layer_a.peak_mad:.2f}, flow={au.layer_a.optical_flow_mean:.2f}, corr={au.layer_a.easing_curve_corr:.2f}, flicker={au.layer_a.flicker_score:.2f}, {p1_prefix}{b_summary}, pass={au.passed}{ov}"
            )
    return out_mp4


def main() -> None:
    parser = argparse.ArgumentParser(description="ai_video_agent v2 Autonomous Pipeline")
    parser.add_argument("--topic", type=str, default="rclone", help="Product/topic name (regression fixture) or URL")
    parser.add_argument("--repo", type=str, default=None, help="GitHub URL, owner/repo, or local repo path")
    parser.add_argument("--out", type=str, default=None, help="Final MP4 output path")
    parser.add_argument("--voice", type=str, default="am_michael", help="Kokoro voice preset")
    parser.add_argument("--speed", type=float, default=1.12, help="Speech rate multiplier")
    parser.add_argument("--pause-ms", type=int, default=140, help="Inter-beat silence pause in ms")
    parser.add_argument("--fps", type=int, default=60, choices=[30, 60], help="Output FPS")
    parser.add_argument("--concurrency", type=int, default=2, help="Chromium render concurrency (2 for 4 GB VRAM)")
    parser.add_argument("--no-cache", action="store_true", help="Bypass SHA-256 stage cache")
    parser.add_argument("--skip-render", action="store_true", help="Stop after generating timeline.json and master_audio.wav")
    parser.add_argument("--style", type=str, default="auto", help="Video style ID or 'auto' to pick a diverse learned style")
    args = parser.parse_args()

    out_path: Path | None = None
    if args.out:
        out_path = Path(args.out)
        if not out_path.is_absolute():
            out_path = REPO_ROOT / out_path

    result = run_v2_pipeline(
        topic=args.topic,
        out_mp4=out_path,
        repo=args.repo,
        voice=args.voice,
        speed=args.speed,
        pause_ms=args.pause_ms,
        fps=args.fps,
        concurrency=args.concurrency,
        skip_render=args.skip_render,
        use_cache=not args.no_cache,
        style=args.style,
    )
    print(f"🎉 [v2 Complete] Output ready: {result}")


if __name__ == "__main__":
    main()
