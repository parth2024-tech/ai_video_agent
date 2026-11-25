"""Stage 4 & Stage 5: Provider-agnostic VLM Skill Compiler (Gemini / Ephemeral Ollama VLM / Mock) with retry gate."""

from __future__ import annotations

import base64
import json
import os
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

OUTPUT:
Return ONLY valid JSON matching the EditingSkill schema. Do not wrap in markdown fences."""


def _encode_image_b64(path: Path) -> str:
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


def call_ollama_vlm(
    system_prompt: str,
    user_prompt: str,
    image_paths: list[Path],
    explicit_url: Optional[str] = None,
) -> tuple[str, str]:
    with _ephemeral_ollama_server(explicit_url) as base_url:
        model = _pick_ollama_vlm_model(base_url)
        encoded = [_encode_image_b64(p) for p in image_paths[:6]]
        payload = {
            "model": model,
            "stream": False,
            "options": {"temperature": 0.15, "num_ctx": 4096, "num_predict": 1400},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt, "images": encoded},
            ],
        }
        resp = httpx.post(f"{base_url}/api/chat", json=payload, timeout=180.0)
        resp.raise_for_status()
        msg = resp.json().get("message", {})
        return str(msg.get("content") or msg.get("thinking") or ""), f"ollama:{model}"


def _build_compiler_user_prompt(
    source_url: str,
    windows: TutorialWindows,
    filtered_transcript: list[TranscriptSegment],
    keyframes: list[KeyframeSample],
    transients: list[AudioTransient],
    fps_assumed: float,
    prior_errors: list[str],
) -> str:
    payload = {
        "source_url": source_url,
        "fps_assumed": fps_assumed,
        "windows": windows.model_dump(),
        "transcript_slice": [
            {"start": s.start, "end": s.end, "text": s.text}
            for s in filtered_transcript
        ],
        "keyframes": [
            {"file": kf.path.name, "timestamp_sec": kf.timestamp_sec, "tag": kf.source_tag}
            for kf in keyframes
        ],
        "audio_transients": [t.model_dump() for t in transients],
        "required_schema_keys": list(EditingSkill.model_fields.keys()),
    }
    msg = (
        f"TUTORIAL_EVIDENCE:{json.dumps(payload, separators=(',', ':'))}\n"
        f"EDITING_SKILL_JSON_SCHEMA:{json.dumps(EditingSkill.model_json_schema(), separators=(',', ':'))}"
    )
    if prior_errors:
        msg += "\nFIX_VALIDATION_ERRORS:\n- " + "\n- ".join(prior_errors[:5])
    return msg


def compile_skill_with_vlm(
    *,
    source_url: str,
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
) -> tuple[EditingSkill, str, Optional[Path]]:
    """Compile evidence via VLM into a deterministically validated EditingSkill + reference clip."""
    image_paths = [kf.path for kf in keyframes if kf.path.is_file()]
    errors: list[str] = []
    provider = "custom_vlm"

    for attempt in range(1, max_retries + 2):
        user_prompt = _build_compiler_user_prompt(
            source_url=source_url,
            windows=windows,
            filtered_transcript=filtered_transcript,
            keyframes=keyframes,
            transients=transients,
            fps_assumed=fps_assumed,
            prior_errors=errors,
        )

        if vlm_fn is not None:
            raw_text = vlm_fn(VLM_SKILL_COMPILER_SYSTEM_PROMPT, user_prompt, image_paths)
        else:
            gemini_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
            if gemini_key:
                provider = f"gemini:{os.environ.get('GEMINI_VLM_MODEL') or os.environ.get('GEMINI_MODEL', 'gemini-2.5-flash')}"
                raw_text = call_gemini_vlm(
                    gemini_key,
                    VLM_SKILL_COMPILER_SYSTEM_PROMPT,
                    user_prompt,
                    image_paths,
                )
            else:
                raw_text, provider = call_ollama_vlm(
                    VLM_SKILL_COMPILER_SYSTEM_PROMPT,
                    user_prompt,
                    image_paths,
                    explicit_url=os.environ.get("OLLAMA_HOST"),
                )

        try:
            obj = _extract_json_object(raw_text)
            obj.setdefault("source_url", source_url)
            if obj.get("after_window_sec") is None:
                obj["after_window_sec"] = windows.after_preview
            if obj.get("before_window_sec") is None and windows.before_preview is not None:
                obj["before_window_sec"] = windows.before_preview

            validated_no_clip = validate_and_finalize_skill(
                obj,
                video_path=None,
                reference_out_path=None,
                max_video_sec=max_video_sec,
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
            return validated, provider, clip_path
        except (ValueError, ValidationError, httpx.HTTPError) as exc:
            errors = [f"Attempt {attempt} validation error: {exc}"]

    raise RuntimeError(
        f"VLM Skill Compiler failed deterministic gate after {max_retries + 1} attempts: {errors}"
    )
