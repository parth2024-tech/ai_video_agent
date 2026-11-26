"""Stage 4 & Stage 5: Provider-agnostic VLM Skill Compiler (Gemini / Ephemeral Ollama VLM / Mock) with retry gate."""

from __future__ import annotations

import base64
import json
import os
import subprocess
from pathlib import Path
from typing import Any, Callable, Optional

import httpx
from pydantic import ValidationError

from v2.pipeline.director_agent import _ephemeral_ollama_server, _extract_json_object
from v2.skills_compiler.ingest import TranscriptSegment
from v2.skills_compiler.multimodal_extract import (
    AudioTransient,
    KeyframeSample,
    TutorialWindows,
)
from v2.skills_compiler.skill_schema import (
    EDITING_SKILL_SCHEMA_VERSION,
    EditingSkill,
    validate_and_finalize_skill,
)

VLMCallable = Callable[[str, str, list[Path]], str]

VLM_SKILL_COMPILER_SYSTEM_PROMPT = """You are a Senior Motion Graphics Engineer compiling a video-editing tutorial into a software-agnostic, executable JSON specification.

RULES:
1. IGNORE all YouTube fluff, intros, sponsorships, and NLE-specific menu clicks (e.g., "click File > New").
2. EXTRACT exact numerical parameters from both the spoken transcript AND the visible UI panels in the keyframes (scale %, duration in frames/ms, opacity, blur radius, easing/speed graph shape).
3. CONVERT frame counts to milliseconds using fps_assumed (default 30fps unless the tutorial specifies 60fps or 24fps).
4. TRANSLATE proprietary NLE easing into standard CSS cubic-bezier curves:
   - "Easy Ease" -> cubic-bezier(0.42, 0, 0.58, 1)
   - "Snappy / Fast Out, Slow In (80% speed graph)" -> cubic-bezier(0.16, 1, 0.3, 1)
   - "Anticipation / Overshoot" -> spring
5. AUDIO ALIGNMENT: Note any sound effects (whooshes, risers, hits, pops) and estimate their offset_ms relative to the visual cut (e.g., a riser peaking at the cut has a negative offset_ms).
6. ANTI-PATTERNS: Infer >= 2 strict restraint rules so an autonomous editor won't overuse this technique.
7. NON-NOOP & REFERENCE CLIP: At least one transform MUST have from_val != to_val, and after_window_sec MUST be a valid [start, end] window where 0.5 <= (end - start) <= 15.0.

ALLOWED ENUMS:
- category: transition | motion_graphics | kinetic_typography | camera_move | pacing_cut | color_grade
- source_nle: premiere | after_effects | davinci | capcut | final_cut | other
- transform_property: scale | x | y | rotation | opacity | blur_px | crop_y
- audio_cues[].sfx_type: whoosh | riser | hit | pop | click | glitch | none
- compiler_target: remotion_spring | remotion_interpolate | ffmpeg_filter | shader_glsl

OUTPUT:
Return ONLY one flat JSON object matching EditingSkill (never wrap in {"enums":...} or markdown fences). narrative_intent and anti_patterns MUST be arrays of plain strings."""


def _encode_image_b64(path: Path, max_dim: Optional[int] = None) -> str:
    if max_dim is None:
        return base64.b64encode(path.read_bytes()).decode("ascii")
    try:
        import io
        from PIL import Image

        with Image.open(path) as img:
            img_rgb = img.convert("RGB")
            img_rgb.thumbnail((max_dim, max_dim))
            buf = io.BytesIO()
            img_rgb.save(buf, format="JPEG", quality=85)
            return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return base64.b64encode(path.read_bytes()).decode("ascii")


def _pick_ollama_vlm_model(base_url: str) -> str:
    override = os.environ.get("OLLAMA_VLM_MODEL")
    resp = httpx.get(f"{base_url}/api/tags", timeout=5.0)
    resp.raise_for_status()
    models = [m.get("name", "") for m in resp.json().get("models", []) if m.get("name")]
    if override:
        if override in models:
            return override
        raise RuntimeError(
            f"Requested OLLAMA_VLM_MODEL='{override}' is not installed in Ollama (installed={models}). "
            f"Run `ollama pull {override}` or set GEMINI_API_KEY."
        )
    vision_markers = ("vl", "vision", "llava", "minicpm-v", "moondream", "gemma3")
    for marker in vision_markers:
        for name in models:
            if marker in name.lower():
                return name
    raise RuntimeError(
        f"No local Ollama Vision-Language model installed (found={models}). "
        "Pull a compact VLM such as `ollama pull qwen2.5vl:3b` or export GEMINI_API_KEY."
    )


def call_gemini_vlm(
    api_key: str,
    system_prompt: str,
    user_prompt: str,
    image_paths: list[Path],
) -> str:
    model = os.environ.get("GEMINI_VLM_MODEL") or os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    parts: list[dict[str, Any]] = [{"text": user_prompt}]
    for img in image_paths[:8]:
        parts.append(
            {
                "inline_data": {
                    "mime_type": "image/jpeg",
                    "data": _encode_image_b64(img),
                }
            }
        )
    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "temperature": 0.15,
            "responseMimeType": "application/json",
        },
    }
    resp = httpx.post(url, json=payload, timeout=90.0)
    resp.raise_for_status()
    return resp.json()["candidates"][0]["content"]["parts"][0]["text"]


def _infer_source_nle(
    source_url: str,
    video_title: str,
    transcript: list[TranscriptSegment],
) -> Optional[str]:
    blob = " ".join([source_url, video_title] + [s.text for s in transcript[:15]]).lower()
    mapping = [
        ("premiere", ("premiere pro", "premiere")),
        ("after_effects", ("after effects",)),
        ("davinci", ("davinci resolve", "davinci")),
        ("capcut", ("capcut",)),
        ("final_cut", ("final cut pro", "final cut")),
    ]
    for canonical, needles in mapping:
        if any(n in blob for n in needles):
            return canonical
    return None


def check_vram_for_ollama(min_free_mib: int = 2200) -> Optional[int]:
    """Fail fast before spawning local Ollama VLM when GPU free VRAM is below threshold."""
    explicit_host = os.environ.get("OLLAMA_HOST", "")
    if explicit_host and not explicit_host.startswith(("127.0.0.1", "localhost")):
        return None
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode != 0:
            return None
        free_vals = [int(line.strip()) for line in proc.stdout.splitlines() if line.strip().isdigit()]
        if not free_vals:
            return None
        max_free = max(free_vals)
        if max_free < min_free_mib:
            raise RuntimeError(
                f"Insufficient free GPU VRAM for local Ollama VLM ({max_free} MiB free < {min_free_mib} MiB required). "
                "Wait for or stop competing GPU processes, or export GEMINI_API_KEY."
            )
        return max_free
    except FileNotFoundError:
        return None


def _ollama_vlm_chat(
    base_url: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    image_paths: list[Path],
) -> str:
    if len(image_paths) <= 2:
        chosen = image_paths
    else:
        setup_imgs = [p for p in image_paths if p.name.startswith("setup_")]
        after_imgs = [p for p in image_paths if p.name.startswith("after_")]
        if setup_imgs and after_imgs:
            chosen = [setup_imgs[-1], after_imgs[-1]]
        else:
            chosen = [image_paths[0], image_paths[-1]]
    encoded = [_encode_image_b64(p, max_dim=768) for p in chosen]
    payload = {
        "model": model,
        "stream": False,
        "keep_alive": 0,
        "format": EditingSkill.model_json_schema(),
        "options": {"temperature": 0.1, "num_ctx": 4096, "num_predict": 1600},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt, "images": encoded},
        ],
    }
    resp = httpx.post(f"{base_url}/api/chat", json=payload, timeout=420.0)
    if resp.status_code >= 400:
        raise RuntimeError(f"Ollama VLM HTTP {resp.status_code}: {resp.text[:300]}")
    msg = resp.json().get("message", {})
    return str(msg.get("content") or msg.get("thinking") or "")


def call_ollama_vlm(
    system_prompt: str,
    user_prompt: str,
    image_paths: list[Path],
    explicit_url: Optional[str] = None,
) -> tuple[str, str]:
    check_vram_for_ollama()
    with _ephemeral_ollama_server(explicit_url) as base_url:
        model = _pick_ollama_vlm_model(base_url)
        return _ollama_vlm_chat(base_url, model, system_prompt, user_prompt, image_paths), f"ollama:{model}"


def _build_compiler_user_prompt(
    source_url: str,
    video_title: str,
    expected_nle: Optional[str],
    windows: TutorialWindows,
    filtered_transcript: list[TranscriptSegment],
    keyframes: list[KeyframeSample],
    transients: list[AudioTransient],
    fps_assumed: float,
    prior_errors: list[str],
) -> str:
    kept_segs = (
        filtered_transcript
        if len(filtered_transcript) <= 28
        else filtered_transcript[:10] + filtered_transcript[-18:]
    )
    payload = {
        "source_url": source_url,
        "video_title": video_title,
        "expected_source_nle": expected_nle,
        "fps_assumed": fps_assumed,
        "windows": windows.model_dump(),
        "transcript_slice": [
            {"start": s.start, "end": s.end, "text": s.text[:180]}
            for s in kept_segs
        ],
        "keyframes": [
            {"file": kf.path.name, "timestamp_sec": kf.timestamp_sec, "tag": kf.source_tag}
            for kf in keyframes
        ],
        "audio_transients": [t.model_dump() for t in transients],
    }
    instructions = (
        "INSTRUCTIONS:\n"
        "- skill_id MUST be lowercase snake_case ending in _v1 (e.g. smooth_zoom_in_v1).\n"
        "- Read Scale, Position, Rotation, Opacity, and easing/velocity graph shape from Effect Controls (divide Premiere Scale % by 100 so 100.0 becomes 1.0).\n"
        "- Use delay_ms >= 0 on transforms[] to represent multi-phase sequences (e.g. zoom in delay_ms=0 duration_ms=500, then zoom out delay_ms=1500 duration_ms=500).\n"
        "- Keep after_window_sec equal to windows.after_preview from TUTORIAL_EVIDENCE unless a clearly better non-outro playback window is observed.\n"
        "- transforms[].easing MUST ONLY be 'linear', 'spring', or 'cubic-bezier(x1, y1, x2, y2)' (NEVER 'remotion_spring' or 'remotion_interpolate').\n"
        "- compiler_target MUST be 'remotion_spring' if any transform uses easing='spring', or 'remotion_interpolate' for 'linear' / 'cubic-bezier(...)'.\n"
        "- If audio_transients is empty and no sound effect is spoken, set audio_cues to [].\n"
        "- anti_patterns, narrative_intent items, and implementation_notes MUST be concise (1 crisp sentence each; never exceed 25 words per string)."
    )
    if expected_nle:
        instructions += f"\n- source_nle MUST be '{expected_nle}'."
    msg = f"TUTORIAL_EVIDENCE:{json.dumps(payload, separators=(',', ':'))}\n{instructions}"
    if prior_errors:
        msg += "\nFIX_VALIDATION_ERRORS:\n- " + "\n- ".join(prior_errors[:5])
    return msg


def _normalize_compiled_dict(
    obj: dict[str, Any],
    source_url: str,
    windows: TutorialWindows,
) -> dict[str, Any]:
    normalized = dict(obj)
    for wrapper_key in ("shape", "skill", "editing_skill", "data"):
        inner = normalized.get(wrapper_key)
        if isinstance(inner, dict) and "skill_id" in inner and "skill_id" not in normalized:
            normalized = dict(inner)
            break
    normalized["schema_version"] = EDITING_SKILL_SCHEMA_VERSION
    normalized.setdefault("source_url", source_url)
    raw_after = normalized.get("after_window_sec")
    keep_vlm_after = (
        isinstance(raw_after, list)
        and len(raw_after) == 2
        and all(isinstance(x, (int, float)) for x in raw_after)
        and (float(raw_after[1]) - float(raw_after[0])) >= 1.5
        and float(raw_after[0]) >= float(windows.after_preview[0]) - 2.0
        and float(raw_after[1]) <= float(windows.after_preview[1]) + 0.5
    )
    if not keep_vlm_after:
        normalized["after_window_sec"] = windows.after_preview
    if normalized.get("before_window_sec") is None and windows.before_preview is not None:
        normalized["before_window_sec"] = windows.before_preview

    raw_cues = normalized.get("audio_cues")
    if isinstance(raw_cues, list):
        normalized["audio_cues"] = [
            c for c in raw_cues if not (isinstance(c, dict) and c.get("sfx_type") == "none")
        ]

    raw_transforms = normalized.get("transforms")
    if isinstance(raw_transforms, list) and raw_transforms:
        has_spring = any(
            isinstance(t, dict) and str(t.get("easing") or "").strip().lower() == "spring"
            for t in raw_transforms
        )
        ct = str(normalized.get("compiler_target") or "").strip()
        if ct in ("", "remotion_spring", "remotion_interpolate"):
            normalized["compiler_target"] = "remotion_spring" if has_spring else "remotion_interpolate"

    for list_field in ("narrative_intent", "anti_patterns"):
        raw_list = normalized.get(list_field)
        if isinstance(raw_list, list):
            clean_items: list[str] = []
            for item in raw_list:
                if isinstance(item, str):
                    clean_items.append(item)
                elif isinstance(item, dict) and item:
                    first_val = next((v for v in item.values() if isinstance(v, str) and v.strip()), None)
                    if first_val:
                        clean_items.append(first_val)
            normalized[list_field] = clean_items
    return normalized


def _validate_semantic_grounding(
    skill: EditingSkill,
    expected_nle: Optional[str],
    transients: list[AudioTransient],
    transcript: list[TranscriptSegment],
) -> None:
    notes_low = skill.implementation_notes.lower()
    trig_low = skill.trigger_condition.lower()
    if any(tok in notes_low or tok in trig_low for tok in ("example format", "replace every", "format only")):
        raise ValueError("Boilerplate prompt instructions leaked into implementation_notes/trigger_condition.")
    if expected_nle and skill.source_nle != expected_nle:
        raise ValueError(
            f"source_nle='{skill.source_nle}' contradicts detected NLE '{expected_nle}' in title/transcript."
        )
    transcript_blob = " ".join(s.text.lower() for s in transcript)
    sfx_mentioned = any(k in transcript_blob for k in ("whoosh", "riser", "sound effect", "sfx", "swish", "boom", "pop sound"))
    if not transients and not sfx_mentioned and skill.audio_cues:
        raise ValueError(
            "Hallucinated audio_cues rejected: zero non-speech audio_transients detected and no SFX mentioned in transcript; return audio_cues: []."
        )


def compile_skill_with_vlm(
    *,
    source_url: str,
    video_title: str = "",
    windows: TutorialWindows,
    filtered_transcript: list[TranscriptSegment],
    keyframes: list[KeyframeSample],
    transients: list[AudioTransient],
    fps_assumed: float,
    video_path: Optional[Path] = None,
    reference_out_dir: Optional[Path] = None,
    max_video_sec: Optional[float] = None,
    vlm_fn: Optional[VLMCallable] = None,
    max_retries: int = 2,
    warnings_out: Optional[list[str]] = None,
) -> tuple[EditingSkill, str, Optional[Path]]:
    """Compile evidence via VLM into a deterministically validated EditingSkill + reference clip."""
    image_paths = [kf.path for kf in keyframes if kf.path.is_file()]
    errors: list[str] = []
    expected_nle = _infer_source_nle(source_url, video_title, filtered_transcript)

    def _run_loop(invoke: Callable[[str, str, list[Path]], tuple[str, str]]) -> tuple[EditingSkill, str, Optional[Path]]:
        nonlocal errors
        for attempt in range(1, max_retries + 2):
            user_prompt = _build_compiler_user_prompt(
                source_url=source_url,
                video_title=video_title,
                expected_nle=expected_nle,
                windows=windows,
                filtered_transcript=filtered_transcript,
                keyframes=keyframes,
                transients=transients,
                fps_assumed=fps_assumed,
                prior_errors=errors,
            )
            raw_text, provider_name = invoke(VLM_SKILL_COMPILER_SYSTEM_PROMPT, user_prompt, image_paths)
            try:
                obj = _normalize_compiled_dict(_extract_json_object(raw_text), source_url, windows)
                validated_no_clip = validate_and_finalize_skill(
                    obj,
                    video_path=None,
                    reference_out_path=None,
                    max_video_sec=max_video_sec,
                )
                _validate_semantic_grounding(
                    validated_no_clip,
                    expected_nle=expected_nle,
                    transients=transients,
                    transcript=filtered_transcript,
                )
                clip_path: Optional[Path] = None
                if video_path is not None and reference_out_dir is not None:
                    clip_path = reference_out_dir / validated_no_clip.skill_id / "reference_after.mp4"
                    validated = validate_and_finalize_skill(
                        obj,
                        video_path=video_path,
                        reference_out_path=clip_path,
                        max_video_sec=max_video_sec,
                    )
                else:
                    validated = validated_no_clip
                return validated, provider_name, clip_path
            except (ValueError, ValidationError, httpx.HTTPError) as exc:
                err_msg = f"Attempt {attempt} validation error: {exc}"
                errors = [err_msg]
                if warnings_out is not None:
                    warnings_out.append(err_msg)
                print(f"⚠️  [VLM Compiler] {err_msg}", flush=True)

        raise RuntimeError(
            f"VLM Skill Compiler failed deterministic gate after {max_retries + 1} attempts: {errors}"
        )

    if vlm_fn is not None:
        return _run_loop(lambda s, u, imgs: (vlm_fn(s, u, imgs), "custom_vlm"))

    gemini_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if gemini_key:
        model_label = f"gemini:{os.environ.get('GEMINI_VLM_MODEL') or os.environ.get('GEMINI_MODEL', 'gemini-2.5-flash')}"
        return _run_loop(lambda s, u, imgs: (call_gemini_vlm(gemini_key, s, u, imgs), model_label))

    check_vram_for_ollama()
    with _ephemeral_ollama_server(os.environ.get("OLLAMA_HOST")) as base_url:
        model = _pick_ollama_vlm_model(base_url)
        provider_label = f"ollama:{model}"
        return _run_loop(
            lambda s, u, imgs: (_ollama_vlm_chat(base_url, model, s, u, imgs), provider_label)
        )
