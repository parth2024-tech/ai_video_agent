"""End-to-end Phase 1 Tutorial Deconstructor orchestrator & CLI."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from v2.pipeline.cache import StageCache, sha256_json
from v2.skills_compiler.ingest import TranscriptSegment, ingest_tutorial
from v2.skills_compiler.multimodal_extract import (
    AudioTransient,
    KeyframeSample,
    TextLLMCallable,
    TutorialWindows,
    detect_audio_transients,
    extract_ui_keyframes,
    filter_tutorial_windows,
)
from v2.skills_compiler.skill_schema import EditingSkill, export_skill_json_schema
from v2.skills_compiler.style_compiler import compile_style_with_vlm
from v2.skills_compiler.style_schema import VideoStyleProfile, export_style_json_schema
from v2.skills_compiler.vlm_compiler import VLMCallable, compile_skill_with_vlm

DECONSTRUCTOR_SPEC_VERSION = "tutorial-deconstructor-v1"
DEFAULT_SKILLS_DIR = Path(__file__).resolve().parents[1] / "skills"
DEFAULT_STYLES_DIR = Path(__file__).resolve().parents[1] / "styles"
DEFAULT_WORK_ROOT = Path(__file__).resolve().parents[1] / "out" / "deconstructor_work"


class DeconstructResult(BaseModel):
    skill: EditingSkill
    skill_json_path: Path
    reference_clip_path: Optional[Path]
    report_path: Path
    provider: str
    windows: TutorialWindows
    keyframes: list[KeyframeSample]
    transients: list[AudioTransient]


class DeconstructStyleResult(BaseModel):
    style: VideoStyleProfile
    style_json_path: Path
    reference_clip_path: Optional[Path]
    report_path: Path
    provider: str
    windows: TutorialWindows
    keyframes: list[KeyframeSample]
    transients: list[AudioTransient]


def _slice_transcript_to_windows(
    transcript: list[TranscriptSegment],
    windows: TutorialWindows,
) -> list[TranscriptSegment]:
    ranges: list[list[float]] = [windows.parameter_setup, windows.after_preview]
    if windows.before_preview is not None:
        ranges.append(windows.before_preview)
    selected: list[TranscriptSegment] = []
    for seg in transcript:
        if any(seg.end >= r[0] - 0.5 and seg.start <= r[1] + 0.5 for r in ranges):
            selected.append(seg)
    return selected or transcript


def _prepare_tutorial_evidence(
    source_url: str,
    *,
    work_root: Path = DEFAULT_WORK_ROOT,
    cache_dir: Optional[Path] = None,
    whisper_model: str = "small",
    device: str = "auto",
    fps_override: Optional[float] = None,
    use_cache: bool = True,
    use_llm_window_filter: bool = True,
    text_llm_fn: Optional[TextLLMCallable] = None,
    transcript_override: Optional[list[TranscriptSegment | dict[str, Any]]] = None,
):
    run_id = sha256_json({"source": source_url, "spec": DECONSTRUCTOR_SPEC_VERSION})[:12]
    work_dir = work_root / run_id
    cache_root = cache_dir or (Path(__file__).resolve().parents[1] / ".cache")
    cache = StageCache(cache_root, enabled=use_cache)

    print(f"🔎 [1/5] Ingesting tutorial '{source_url}'...", flush=True)
    ingest = ingest_tutorial(
        source=source_url,
        work_dir=work_dir,
        whisper_model=whisper_model,
        device=device,
        cache=cache,
        transcript_override=transcript_override,
    )
    print(
        f"    -> {ingest.duration_sec:.2f}s @ {ingest.source_fps}fps, {len(ingest.transcript)} transcript segments.",
        flush=True,
    )

    print("✂️  [2/5] Filtering fluff and isolating Before / Setup / After windows...", flush=True)
    windows = filter_tutorial_windows(
        ingest.transcript,
        ingest.duration_sec,
        text_llm_fn=text_llm_fn,
        use_llm=use_llm_window_filter,
    )
    fps_assumed = fps_override or windows.fps_hint or ingest.source_fps

    print("🎞️  [3/5] Extracting UI keyframes & audio SFX transients...", flush=True)
    kf_dir = work_dir / "keyframes"
    if kf_dir.is_dir():
        for old_jpg in kf_dir.glob("*.jpg"):
            old_jpg.unlink()
    setup_kfs = extract_ui_keyframes(
        ingest.video_path,
        windows.parameter_setup[0],
        windows.parameter_setup[1],
        kf_dir,
        scene_threshold=0.04,
        max_frames=6,
        tag_prefix="setup",
    )
    after_kfs = extract_ui_keyframes(
        ingest.video_path,
        windows.after_preview[0],
        windows.after_preview[1],
        kf_dir,
        scene_threshold=0.04,
        max_frames=3,
        tag_prefix="after",
    )
    keyframes = setup_kfs + after_kfs
    speech_words = [w for seg in ingest.transcript for w in seg.words]
    transients = detect_audio_transients(
        ingest.audio_path,
        windows.after_preview[0],
        windows.after_preview[1],
        speech_words=speech_words,
    )
    filtered_transcript = _slice_transcript_to_windows(ingest.transcript, windows)
    print(
        f"    -> windows(setup={windows.parameter_setup}, after={windows.after_preview}) | {len(keyframes)} keyframes, {len(transients)} non-speech transients.",
        flush=True,
    )
    return ingest, windows, fps_assumed, keyframes, transients, filtered_transcript


def deconstruct_tutorial(
    source_url: str,
    *,
    out_dir: Path = DEFAULT_SKILLS_DIR,
    work_root: Path = DEFAULT_WORK_ROOT,
    cache_dir: Optional[Path] = None,
    whisper_model: str = "small",
    device: str = "auto",
    fps_override: Optional[float] = None,
    use_cache: bool = True,
    use_llm_window_filter: bool = True,
    text_llm_fn: Optional[TextLLMCallable] = None,
    vlm_fn: Optional[VLMCallable] = None,
    transcript_override: Optional[list[TranscriptSegment | dict[str, Any]]] = None,
) -> DeconstructResult:
    """Compile a tutorial URL or local MP4 into a validated EditingSkill + reference_after.mp4."""
    ingest, windows, fps_assumed, keyframes, transients, filtered_transcript = _prepare_tutorial_evidence(
        source_url,
        work_root=work_root,
        cache_dir=cache_dir,
        whisper_model=whisper_model,
        device=device,
        fps_override=fps_override,
        use_cache=use_cache,
        use_llm_window_filter=use_llm_window_filter,
        text_llm_fn=text_llm_fn,
        transcript_override=transcript_override,
    )

    print("🧠 [4/5] Compiling EditingSkill via VLM + validating deterministic gate...", flush=True)
    compile_warnings: list[str] = []
    skill, provider, clip_path = compile_skill_with_vlm(
        source_url=source_url,
        video_title=ingest.video_title,
        windows=windows,
        filtered_transcript=filtered_transcript,
        keyframes=keyframes,
        transients=transients,
        fps_assumed=fps_assumed,
        video_path=ingest.video_path,
        reference_out_dir=out_dir,
        max_video_sec=ingest.duration_sec,
        vlm_fn=vlm_fn,
        warnings_out=compile_warnings,
    )

    print(f"💾 [5/5] Writing verified skill '{skill.skill_id}'...", flush=True)
    skill_dir = out_dir / skill.skill_id
    skill_dir.mkdir(parents=True, exist_ok=True)
    export_skill_json_schema(out_dir / "editing_skill.schema.json")
    skill_json_path = skill_dir / "skill.json"
    skill_json_path.write_text(
        json.dumps(skill.model_dump(), indent=2) + "\n",
        encoding="utf-8",
    )
    report_path = skill_dir / "compile_report.json"
    report_path.write_text(
        json.dumps(
            {
                "spec_version": DECONSTRUCTOR_SPEC_VERSION,
                "provider": provider,
                "source_url": source_url,
                "fps_assumed": fps_assumed,
                "warnings": compile_warnings,
                "windows": windows.model_dump(),
                "keyframes": [
                    {"path": str(k.path), "timestamp_sec": k.timestamp_sec, "tag": k.source_tag}
                    for k in keyframes
                ],
                "transients": [t.model_dump() for t in transients],
                "reference_clip": str(clip_path) if clip_path else None,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    return DeconstructResult(
        skill=skill,
        skill_json_path=skill_json_path,
        reference_clip_path=clip_path,
        report_path=report_path,
        provider=provider,
        windows=windows,
        keyframes=keyframes,
        transients=transients,
    )


def deconstruct_style_tutorial(
    source_url: str,
    *,
    out_dir: Path = DEFAULT_STYLES_DIR,
    work_root: Path = DEFAULT_WORK_ROOT,
    cache_dir: Optional[Path] = None,
    whisper_model: str = "small",
    device: str = "auto",
    fps_override: Optional[float] = None,
    use_cache: bool = True,
    use_llm_window_filter: bool = True,
    text_llm_fn: Optional[TextLLMCallable] = None,
    vlm_fn: Optional[VLMCallable] = None,
    transcript_override: Optional[list[TranscriptSegment | dict[str, Any]]] = None,
) -> DeconstructStyleResult:
    """Compile a style breakdown tutorial into a validated VideoStyleProfile + reference_after.mp4."""
    ingest, windows, fps_assumed, keyframes, transients, filtered_transcript = _prepare_tutorial_evidence(
        source_url,
        work_root=work_root,
        cache_dir=cache_dir,
        whisper_model=whisper_model,
        device=device,
        fps_override=fps_override,
        use_cache=use_cache,
        use_llm_window_filter=use_llm_window_filter,
        text_llm_fn=text_llm_fn,
        transcript_override=transcript_override,
    )

    print("🎨 [4/5] Compiling VideoStyleProfile via VLM + validating WCAG contrast gate...", flush=True)
    compile_warnings: list[str] = []
    style, provider, clip_path = compile_style_with_vlm(
        source_url=source_url,
        video_title=ingest.video_title,
        windows=windows,
        filtered_transcript=filtered_transcript,
        keyframes=keyframes,
        transients=transients,
        video_path=ingest.video_path,
        reference_out_dir=out_dir,
        max_video_sec=ingest.duration_sec,
        vlm_fn=vlm_fn,
        warnings_out=compile_warnings,
    )

    print(f"💾 [5/5] Writing verified style '{style.style_id}'...", flush=True)
    style_dir = out_dir / style.style_id
    style_dir.mkdir(parents=True, exist_ok=True)
    export_style_json_schema(out_dir / "video_style.schema.json")
    style_json_path = style_dir / "style.json"
    style_json_path.write_text(
        json.dumps(style.model_dump(), indent=2) + "\n",
        encoding="utf-8",
    )
    report_path = style_dir / "compile_report.json"
    report_path.write_text(
        json.dumps(
            {
                "spec_version": DECONSTRUCTOR_SPEC_VERSION,
                "mode": "style",
                "provider": provider,
                "source_url": source_url,
                "fps_assumed": fps_assumed,
                "warnings": compile_warnings,
                "windows": windows.model_dump(),
                "keyframes": [
                    {"path": str(k.path), "timestamp_sec": k.timestamp_sec, "tag": k.source_tag}
                    for k in keyframes
                ],
                "transients": [t.model_dump() for t in transients],
                "reference_clip": str(clip_path) if clip_path else None,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    return DeconstructStyleResult(
        style=style,
        style_json_path=style_json_path,
        reference_clip_path=clip_path,
        report_path=report_path,
        provider=provider,
        windows=windows,
        keyframes=keyframes,
        transients=transients,
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Phase 1 Tutorial Deconstructor -> Verified EditingSkill or VideoStyleProfile"
    )
    parser.add_argument("--url", required=True, help="YouTube URL or local tutorial .mp4 path")
    parser.add_argument("--mode", default="skill", choices=["skill", "style"])
    parser.add_argument("--out-dir", type=Path, default=None)
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_ROOT)
    parser.add_argument("--whisper-model", default="small")
    parser.add_argument("--device", default="auto", choices=["auto", "cuda", "cpu"])
    parser.add_argument("--fps-override", type=float, default=None)
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--no-llm-filter", action="store_true")
    args = parser.parse_args()

    if args.mode == "style":
        res_style = deconstruct_style_tutorial(
            args.url,
            out_dir=args.out_dir or DEFAULT_STYLES_DIR,
            work_root=args.work_dir,
            whisper_model=args.whisper_model,
            device=args.device,
            fps_override=args.fps_override,
            use_cache=not args.no_cache,
            use_llm_window_filter=not args.no_llm_filter,
        )
        print(f"✅ Compiled style {res_style.style.style_id} -> {res_style.style_json_path} (clip={res_style.reference_clip_path})")
        return

    res = deconstruct_tutorial(
        args.url,
        out_dir=args.out_dir or DEFAULT_SKILLS_DIR,
        work_root=args.work_dir,
        whisper_model=args.whisper_model,
        device=args.device,
        fps_override=args.fps_override,
        use_cache=not args.no_cache,
        use_llm_window_filter=not args.no_llm_filter,
    )
    print(f"✅ Compiled {res.skill.skill_id} -> {res.skill_json_path} (clip={res.reference_clip_path})")


if __name__ == "__main__":
    main()
