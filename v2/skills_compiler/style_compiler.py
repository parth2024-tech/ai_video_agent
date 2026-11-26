"""VLM Style Deconstructor: compiles creator/style tutorials into verified VideoStyleProfile JSON."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Callable, Optional

import httpx
import numpy as np
from PIL import Image
from pydantic import ValidationError

from v2.pipeline.director_agent import _ephemeral_ollama_server, _extract_json_object
from v2.skills_compiler.ingest import TranscriptSegment
from v2.skills_compiler.multimodal_extract import (
    AudioTransient,
    KeyframeSample,
    TutorialWindows,
)
from v2.skills_compiler.style_schema import (
    BANNED_PURPLE_HEX,
    VIDEO_STYLE_SCHEMA_VERSION,
    VideoStyleProfile,
    contrast_ratio,
    relative_luminance,
    validate_and_finalize_style,
)
from v2.skills_compiler.vlm_compiler import (
    VLMCallable,
    _encode_image_b64,
    _pick_ollama_vlm_model,
    call_gemini_vlm,
    check_vram_for_ollama,
)

VLM_STYLE_COMPILER_SYSTEM_PROMPT = """You are a Creative Director analyzing a video editing style tutorial to extract an executable VideoStyleProfile JSON.

RULES:
1. Capture the overall VISUAL AESTHETIC & PACING taught in the tutorial (not one single keyframe).
3. Observe the palette polarity in the demonstrated result keyframes:
   - warm cream/parchment documentary uses surface polarity warm_paper (background lum >= 0.55, dark ink text)
   - bright minimal UI or presentation style uses surface polarity light
   - deep charcoal, dark studio, or high-contrast dark theme uses surface polarity dark
3. Ensure strict readability (WCAG AA >= 4.5:1 between text_primary_hex and both background_hex and surface_card_hex).
4. NEVER pick generic purple AI-slop gradients (#6366F1, #7C3AED, #8B5CF6, #A855F7, #9333EA, #4F46E5).
5. Pick caption_style matching the creator format:
   - marker_highlight (Vox / editorial highlighter swipe)
   - word_pop_block (Hormozi / high-energy bold active word pop)
   - minimal_underline (Apple Keynote / clean studio underline)
   - figma_box (creator technical selection callout)
6. Pick preferred_shot_mix (>=2 items from: laptop_3d, kinetic_hook, flow_diagram, editorial_card, bento_metrics, split_compare).

OUTPUT:
Return ONLY one flat JSON object matching VideoStyleProfile (no markdown fences)."""


def _ollama_style_chat(
    base_url: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    image_paths: list[Path],
) -> str:
    after_imgs = [p for p in image_paths if p.name.startswith("after_")]
    setup_imgs = [p for p in image_paths if p.name.startswith("setup_")]
    chosen: list[Path] = []
    if after_imgs:
        chosen.append(after_imgs[-1])
    if setup_imgs:
        chosen.append(setup_imgs[-1])
    if not chosen and image_paths:
        chosen = image_paths[:2]
    encoded = [_encode_image_b64(p, max_dim=768) for p in chosen[:2]]
    payload = {
        "model": model,
        "stream": False,
        "keep_alive": 0,
        "format": VideoStyleProfile.model_json_schema(),
        "options": {"temperature": 0.15, "num_ctx": 4096, "num_predict": 1600},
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


def _slug_from_title(video_title: str) -> str:
    clean = re.sub(r"[^a-z0-9]+", "_", video_title.lower()).strip("_")
    tokens = [t for t in clean.split("_") if t and t not in {"how", "to", "in", "premiere", "pro", "after", "effects", "tutorial", "quick", "guide", "easy", "steps"}]
    stem = "_".join(tokens[:4]) if tokens else "learned_style"
    if len(stem) < 4:
        stem = f"{stem}_style"
    return f"{stem[:50]}_v1"


def _extract_pixel_palette_hints(keyframes: list[KeyframeSample], video_title: str = "") -> dict[str, Any]:
    """Sample real canvas polarity & vibrant contrasting accent colors from after_ keyframes."""
    after_kfs = [kf.path for kf in keyframes if kf.path.is_file() and kf.source_tag.startswith("after")]
    imgs = after_kfs or [kf.path for kf in keyframes if kf.path.is_file()]
    title_low = video_title.lower()
    warm_hint = any(k in title_low for k in ("vox", "paper", "documentary", "editorial", "vintage", "journal"))
    light_hint = any(k in title_low for k in ("keynote", "apple", "minimal white", "clean white"))

    sampled_accents: list[str] = []
    mean_lum = 0.08
    warm_bias = 0.0
    if imgs:
        try:
            with Image.open(imgs[-1]) as im:
                rgb = np.asarray(im.convert("RGB").resize((160, 90)), dtype=np.float32)
            # Sample median color of inner canvas
            r_med = float(np.median(rgb[:, :, 0]))
            g_med = float(np.median(rgb[:, :, 1]))
            b_med = float(np.median(rgb[:, :, 2]))
            mean_lum = (0.2126 * r_med + 0.7152 * g_med + 0.0722 * b_med) / 255.0
            warm_bias = (r_med - b_med) / 255.0

            # Find vibrant saturated pixels cleanly avoiding purple-slop
            flat = rgb.reshape(-1, 3)
            max_c = flat.max(axis=1)
            min_c = flat.min(axis=1)
            chroma = max_c - min_c
            sat = chroma / np.maximum(1.0, max_c)
            vibrant = flat[(sat > 0.62) & (chroma >= 70) & (max_c > 105)]
            if len(vibrant) > 0:
                quant = ((vibrant // 32) * 32 + 16).clip(0, 255).astype(np.uint8)
                uniq, counts = np.unique(quant, axis=0, return_counts=True)
                order = np.argsort(-counts)
                for idx in order[:12]:
                    r, g, b = [int(x) for x in uniq[idx]]
                    hx = f"#{r:02X}{g:02X}{b:02X}"
                    if hx not in BANNED_PURPLE_HEX and hx not in sampled_accents:
                        sampled_accents.append(hx)
        except Exception:
            pass

    if warm_hint or (mean_lum >= 0.52 and warm_bias >= 0.04):
        polarity = "warm_paper"
        bg, card, border, txt, muted = "#F5EFE4", "#FFFDF8", "#D6CCBC", "#18181B", "#52525B"
        fallback_accents = ["#D97706", "#0F766E", "#E11D48"]
    elif light_hint or mean_lum >= 0.52:
        polarity = "light"
        bg, card, border, txt, muted = "#F8FAFC", "#FFFFFF", "#CBD5E1", "#0F172A", "#475569"
        fallback_accents = ["#0284C7", "#059669", "#EA580C"]
    else:
        polarity = "dark"
        bg, card, border, txt, muted = "#111318", "#181C24", "#272D3A", "#F8FAFC", "#94A3B8"
        fallback_accents = ["#FBBF24", "#00F0FF", "#10B981"]

    good_accents = [
        hx for hx in sampled_accents
        if contrast_ratio(hx, bg) >= 2.3 and contrast_ratio(hx, card) >= 2.2
    ][:3]
    for fb in fallback_accents:
        if len(good_accents) >= 3:
            break
        if fb not in good_accents:
            good_accents.append(fb)

    return {
        "observed_polarity": polarity,
        "recommended_background_hex": bg,
        "recommended_surface_card_hex": card,
        "recommended_surface_border_hex": border,
        "recommended_text_primary_hex": txt,
        "recommended_text_muted_hex": muted,
        "recommended_accent_palette": good_accents,
    }


def _build_style_user_prompt(
    source_url: str,
    video_title: str,
    windows: TutorialWindows,
    filtered_transcript: list[TranscriptSegment],
    keyframes: list[KeyframeSample],
    transients: list[AudioTransient],
    prior_errors: list[str],
) -> str:
    kept_segs = (
        filtered_transcript
        if len(filtered_transcript) <= 28
        else filtered_transcript[:10] + filtered_transcript[-18:]
    )
    palette_hints = _extract_pixel_palette_hints(keyframes, video_title=video_title)
    payload = {
        "source_url": source_url,
        "video_title": video_title,
        "suggested_style_id": _slug_from_title(video_title),
        "measured_pixel_palette": palette_hints,
        "windows": windows.model_dump(),
        "transcript_slice": [
            {"start": s.start, "end": s.end, "text": s.text[:180]} for s in kept_segs
        ],
        "keyframes": [
            {"file": kf.path.name, "timestamp_sec": kf.timestamp_sec, "tag": kf.source_tag}
            for kf in keyframes
        ],
        "audio_transient_count": len(transients),
    }
    instructions = (
        "INSTRUCTIONS:\n"
        "- Use suggested_style_id (or refine it in lowercase snake_case ending in _v1); NEVER output literal 'video_title'.\n"
        "- Use the measured_pixel_palette colors matching observed_polarity so text contrast passes WCAG AA (>= 4.5:1 primary, >= 3.0:1 muted) and accent_palette has >= 2.1:1 visibility.\n"
        "- best_for MUST list 2-4 topic/domain nouns (e.g. 'explainer', 'saas', 'metrics', 'short hooks', 'history') — NEVER shot names.\n"
        "- preferred_shot_mix MUST pick 2-4 from editorial_card | bento_metrics | split_compare | flow_diagram | kinetic_hook | laptop_3d appropriate to the tutorial style.\n"
        "- Keep after_window_sec equal to windows.after_preview unless a cleaner non-outro result preview exists.\n"
        "- default_easing MUST be 'linear', 'spring', or a numeric curve like 'cubic-bezier(0.16, 1, 0.3, 1)'.\n"
        "- Keep implementation_notes, best_for items, and anti_patterns concise (1 crisp sentence each)."
    )
    msg = f"STYLE_TUTORIAL_EVIDENCE:{json.dumps(payload, separators=(',', ':'))}\n{instructions}"
    if prior_errors:
        msg += "\nFIX_VALIDATION_ERRORS:\n- " + "\n- ".join(prior_errors[:5])
    return msg


def _normalize_style_dict(
    obj: dict[str, Any],
    source_url: str,
    windows: TutorialWindows,
    video_title: str = "",
) -> dict[str, Any]:
    normalized = dict(obj)
    for wrapper_key in ("style", "profile", "video_style", "data"):
        inner = normalized.get(wrapper_key)
        if isinstance(inner, dict) and "style_id" in inner and "style_id" not in normalized:
            normalized = dict(inner)
            break
    normalized["schema_version"] = VIDEO_STYLE_SCHEMA_VERSION
    normalized.setdefault("source_url", source_url)
    sid = str(normalized.get("style_id") or "").strip()
    if not sid or sid.startswith(("video_title", "creator_style", "example_")):
        if video_title:
            normalized["style_id"] = _slug_from_title(video_title)
    raw_after = normalized.get("after_window_sec")
    keep_vlm_after = (
        isinstance(raw_after, list)
        and len(raw_after) == 2
        and all(isinstance(x, (int, float)) for x in raw_after)
        and 0.5 <= (float(raw_after[1]) - float(raw_after[0])) <= 15.0
        and float(raw_after[0]) >= 0.0
    )
    if not keep_vlm_after:
        normalized["after_window_sec"] = windows.after_preview
    return normalized


def compile_style_with_vlm(
    *,
    source_url: str,
    video_title: str = "",
    windows: TutorialWindows,
    filtered_transcript: list[TranscriptSegment],
    keyframes: list[KeyframeSample],
    transients: list[AudioTransient],
    video_path: Optional[Path] = None,
    reference_out_dir: Optional[Path] = None,
    max_video_sec: Optional[float] = None,
    vlm_fn: Optional[VLMCallable] = None,
    max_retries: int = 2,
    warnings_out: Optional[list[str]] = None,
) -> tuple[VideoStyleProfile, str, Optional[Path]]:
    """Compile tutorial evidence via VLM into a validated VideoStyleProfile + reference clip."""
    image_paths = [kf.path for kf in keyframes if kf.path.is_file()]
    errors: list[str] = []

    def _run_loop(
        invoke: Callable[[str, str, list[Path]], tuple[str, str]],
    ) -> tuple[VideoStyleProfile, str, Optional[Path]]:
        nonlocal errors
        for attempt in range(1, max_retries + 2):
            user_prompt = _build_style_user_prompt(
                source_url=source_url,
                video_title=video_title,
                windows=windows,
                filtered_transcript=filtered_transcript,
                keyframes=keyframes,
                transients=transients,
                prior_errors=errors,
            )
            raw_text, provider_name = invoke(
                VLM_STYLE_COMPILER_SYSTEM_PROMPT, user_prompt, image_paths
            )
            try:
                obj = _normalize_style_dict(
                    _extract_json_object(raw_text),
                    source_url,
                    windows,
                    video_title=video_title,
                )
                validated_no_clip = validate_and_finalize_style(
                    obj,
                    video_path=None,
                    reference_out_path=None,
                    max_video_sec=max_video_sec,
                )
                clip_path: Optional[Path] = None
                if video_path is not None and reference_out_dir is not None:
                    clip_path = (
                        reference_out_dir / validated_no_clip.style_id / "reference_after.mp4"
                    )
                    validated = validate_and_finalize_style(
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
                print(f"⚠️  [VLM Style Compiler] {err_msg}", flush=True)

        raise RuntimeError(
            f"VLM Style Compiler failed deterministic gate after {max_retries + 1} attempts: {errors}"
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
            lambda s, u, imgs: (_ollama_style_chat(base_url, model, s, u, imgs), provider_label)
        )
