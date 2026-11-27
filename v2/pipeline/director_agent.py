"""Autonomous Director & Script Agent ($0 cost: Gemini / Groq / local Ollama + critic retry loop)."""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import socket
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Iterator, Literal, Optional

import httpx
from pydantic import ValidationError

from v2.pipeline.cache import StageCache, sha256_json
from v2.pipeline.cue_binder import default_cues_for_beat
from v2.pipeline.pronunciation import normalize_for_tts, normalize_identifier_for_speech
from v2.pipeline.repo_ingestor import RepoFacts
from v2.schema.timeline_model import MicroCue
from v2.pipeline.script_critic import (
    ACADEMIC_SLOP_RE,
    BOILERPLATE_INTRO_RE,
    CTA_RE,
    NUMERIC_CLAIM_RE,
    _content_tokens,
    _extract_feature_tokens,
    _number_is_grounded,
    _text_matches_feature_tokens,
    evaluate_script_plan,
    prioritize_feature_tokens,
)
from v2.pipeline.script_planner import (
    BeatPlan,
    NotificationSpec,
    ScreenLineSpec,
    ScreenSpec,
    ScriptPlan,
    style_profile_to_spec,
)
from v2.skills_compiler.skill_retriever import (
    format_skills_for_director,
    load_compiled_skills,
)
from v2.skills_compiler.style_retriever import select_style_for_topic
from v2.skills_compiler.style_schema import VideoStyleProfile

DIRECTOR_SPEC_VERSION = "director-agent-v25"

DEFAULT_ACCENTS = ["#00F0FF", "#10B981", "#38BDF8", "#FB7185", "#FBBF24", "#22D3EE"]
BANNED_PURPLE_HEX = {"#6366F1", "#7C3AED", "#8B5CF6", "#A855F7", "#9333EA", "#4F46E5"}
VALID_SCREEN_MODES = {
    "terminal_remotes",
    "cloud_transfer",
    "finder_mount",
    "crypt_vault",
    "backup_check",
    "cta_dm",
}
VALID_TONES = {"cyan", "emerald", "amber", "rose", "slate"}
VALID_CAMERAS = {"HERO_ISOMETRIC", "SCREEN_FOCUS", "KEYBOARD_MACRO", "WIDE_DESK"}
VALID_SHOTS = {
    "laptop_3d",
    "mobile_device",
    "kinetic_hook",
    "flow_diagram",
    "editorial_card",
    "bento_metrics",
    "split_compare",
    "card_stack",
    "hero_metric",
    "kinetic_statement",
}


def _extract_json_object(raw: str) -> dict[str, Any]:
    text = raw.strip()
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    if start < 0:
        raise ValueError(f"LLM did not return a JSON object: {text[:240]}")
    candidate = text[start:]
    candidate = re.sub(r",\s*([}\]])", r"\1", candidate)
    decoder = json.JSONDecoder()
    obj, _ = decoder.raw_decode(candidate)
    if not isinstance(obj, dict):
        raise ValueError("Decoded JSON root is not an object.")
    return obj


def _free_local_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@contextlib.contextmanager
def _ephemeral_ollama_server(explicit_url: Optional[str] = None) -> Iterator[str]:
    """Connect to an explicit Ollama server or spawn a private on-demand one and terminate on exit."""
    proc: Optional[subprocess.Popen[bytes]] = None
    try:
        if explicit_url:
            yield explicit_url.rstrip("/")
            return

        if not shutil.which("ollama"):
            raise RuntimeError("Ollama binary not found and no cloud LLM API key configured.")
        port = _free_local_port()
        private_url = f"http://127.0.0.1:{port}"
        ollama_env = os.environ.copy()
        ollama_env.pop("CUDA_VISIBLE_DEVICES", None)
        ollama_env["OLLAMA_HOST"] = f"127.0.0.1:{port}"
        ollama_env.setdefault("OLLAMA_KEEP_ALIVE", "0")
        proc = subprocess.Popen(
            ["ollama", "serve"],
            env=ollama_env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        deadline = time.time() + 12.0
        while time.time() < deadline:
            try:
                if httpx.get(f"{private_url}/api/tags", timeout=1.0).status_code == 200:
                    break
            except Exception:
                time.sleep(0.25)
        else:
            raise RuntimeError("Timed out waiting for ephemeral `ollama serve` startup.")
        yield private_url
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=2.0)


def _pick_ollama_model(base_url: str) -> str:
    preferred = ["qwen2.5:", "qwen2.5-coder", "qwen3:4b-fast", "llama3.2", "llama3.1:8b", "qwen3"]
    resp = httpx.get(f"{base_url}/api/tags", timeout=5.0)
    resp.raise_for_status()
    models = [m.get("name", "") for m in resp.json().get("models", []) if m.get("name")]
    if not models:
        raise RuntimeError("No local Ollama models installed.")
    override = os.environ.get("OLLAMA_MODEL")
    if override and override in models:
        return override
    # Skip vision-only (vl) and embedding models for structured text/JSON planning when text models exist
    text_models = [m for m in models if "vl" not in m.lower() and "embed" not in m.lower()] or models
    for pref in preferred:
        for name in text_models:
            if pref in name:
                return name
    return text_models[0]


def _call_gemini(api_key: str, system_prompt: str, user_prompt: str) -> str:
    model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {
            "temperature": 0.25,
            "responseMimeType": "application/json",
        },
    }
    resp = httpx.post(url, json=payload, timeout=45.0)
    resp.raise_for_status()
    data = resp.json()
    return data["candidates"][0]["content"]["parts"][0]["text"]


def _call_groq(api_key: str, system_prompt: str, user_prompt: str) -> str:
    model = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}"}
    payload = {
        "model": model,
        "temperature": 0.25,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    resp = httpx.post(url, headers=headers, json=payload, timeout=45.0)
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def _call_ollama(
    base_url: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.25,
    assistant_prefix: str = "{",
) -> str:
    url = f"{base_url}/api/chat"
    payload = {
        "model": model,
        "stream": False,
        "think": False,
        "options": {"temperature": temperature, "num_ctx": 2560, "num_predict": 1400},
        "messages": [
            {"role": "system", "content": f"/no_think\n{system_prompt}"},
            {"role": "user", "content": user_prompt},
            {"role": "assistant", "content": assistant_prefix},
        ],
    }
    resp = httpx.post(url, json=payload, timeout=120.0)
    if resp.status_code == 400 and "think" in resp.text.lower():
        payload.pop("think", None)
        resp = httpx.post(url, json=payload, timeout=120.0)
    resp.raise_for_status()
    msg = resp.json().get("message", {})
    body = str(msg.get("content") or msg.get("thinking") or "")
    stripped = body.lstrip()
    if assistant_prefix == "{":
        return body if stripped.startswith("{") else (assistant_prefix + body)
    if assistant_prefix.endswith("[") and stripped.startswith("["):
        return assistant_prefix[:-1] + stripped
    if stripped.startswith(assistant_prefix):
        return body
    return assistant_prefix + body


def _clip_words(text: str, max_len: int = 58) -> str:
    clean = " ".join(text.split())
    if len(clean) <= max_len:
        return clean
    cut = clean[: max_len - 1].rsplit(" ", 1)[0]
    return (cut or clean[: max_len - 1]).rstrip(",;:")


def _clean_non_dev_text(text: str, is_non_dev: bool) -> str:
    """Normalize quotes for JSON-safe prompting and strip stack names for non-dev themes."""
    clean = " ".join(str(text or "").replace('"', "'").split())
    if not is_non_dev:
        return clean
    clean = re.sub(
        r"\b(?:built\s+with|using|in|powered\s+by)?\s*(?:typescript|javascript|react|next\.?js|python|node(?:\.js)?)"
        r"(?:\s*(?:app\s+router|tailwind(?:\s+css)?|mdx|and|,|\+))*\b",
        "",
        clean,
        flags=re.IGNORECASE,
    )
    return " ".join(clean.split()).strip(" ,.-")


def _prioritized_numbers(facts: RepoFacts) -> list[str]:
    unit_re = r"\b\d[\d,]*(?:\.\d+)?\s*(?:ms|s|x|%|k|K|M|GB|MB|KB|TB|GHz|MHz|MB/s|GB/s)\b"
    bench_nums = re.findall(unit_re, " ".join(facts.benchmarks_and_numbers))
    extra_nums = [v for v in facts.verified_numbers if re.match(rf"^{unit_re}$", v.strip())]
    stars_tok = [facts.stars_display] if facts.stars > 0 and facts.stars_display and facts.stars_display != "0" else []
    out: list[str] = []
    for tok in stars_tok + bench_nums + extra_nums:
        clean = " ".join(tok.split())
        if clean and len(clean) <= 12 and clean not in out:
            out.append(clean)
    return out[:16]


def _build_storyboard_patch_prompts(
    facts: RepoFacts,
    draft_beats: list[dict[str, Any]],
    prior_violations: list[str],
    style: Optional[VideoStyleProfile] = None,
) -> tuple[str, str]:
    is_non_dev = style is not None and style.style_id not in ("dark_macbook_studio_v1", "dev_macbook_3d")
    lang_badge = "Zero Guesswork" if is_non_dev else f"{facts.primary_language} App"
    brand_display = normalize_identifier_for_speech(facts.repo_name).title() if is_non_dev else facts.repo_name
    extra_non_dev = (
        "\n- NEVER mention programming languages/frameworks (TypeScript, React, Python, Next.js) more than ONCE total across all 6 beats!"
        "\n- If 'Sentence opener repetition' appears in ERRORS, output patches for ALL beats sharing that opener so EVERY beat starts with a different word (e.g. 'Stop...', 'Hidden...', 'Smart...', 'Spot...', 'Compare...', 'Try...')."
        "\n- If a beat has shot_type='hero_metric', set its metric_value to a comparison or grounded stat ('Old vs New', 'Zero Fees', '750+')."
        if is_non_dev
        else ""
    )
    sys_prompt = f"""Patch ONLY the failing beats in the existing 6-beat storyboard (JSON only).
RULES:
- Beat 1 MUST be 6-10 words (strictly <= 11 words).
- Beats 2..6 MUST be 14-16 everyday spoken words EACH so ALL 6 beats total 80..92 words.
- Plain spoken English ONLY in display_text: NEVER paste literal shell commands, quotes around CLI pipes, '[', ']', '\\', or '|' in display_text (keep CLI commands solely in "command").
- Beat 6 MUST end with a closing CTA (Install/Run/Try/Star...) with NO fake durations like '30 seconds'.
- NEVER invent ANY numbers ('30 seconds', '40', '100', '4.2s', '0')! Use non-numeric comparisons like "Old vs New", "Zero Fees", or "{facts.license}" unless the exact number is in VERIFIED_NUMBERS.
- highlight_phrase MUST be an exact 1-3 word substring inside your edited display_text.{extra_non_dev}"""
    compact_beats = [
        {
            "id": int(b.get("id") or i + 1),
            "shot_type": b.get("shot_type"),
            "opener": (str(b.get("display_text") or "").split()[:1] or [""])[0],
            "words": len(str(b.get("display_text") or "").split()),
            "display_text": b.get("display_text"),
            "highlight_phrase": b.get("highlight_phrase"),
            "metric_value": b.get("metric_value"),
            "skill_id": b.get("skill_id"),
        }
        for i, b in enumerate(draft_beats)
    ]
    total_w = sum(int(x["words"]) for x in compact_beats)
    patch_ex = (
        "Hidden money traps disappear while everyday choices follow clear step-by-step checks instead of guesswork."
        if is_non_dev
        else f"{brand_display} organizes complex workflows into clear steps while keeping everything easy to use daily."
    )
    usr_prompt = (
        f"CURRENT_BEATS (total={total_w}w, need 80..92w):{json.dumps(compact_beats, separators=(',', ':'))}\n"
        f"VERIFIED_NUMBERS:{json.dumps(_prioritized_numbers(facts))}\n"
        f"CLI:{json.dumps(facts.cli_commands[:6])}\n"
        f"ERRORS:\n- " + "\n- ".join(prior_violations[:6]) + "\n"
        'OUTPUT JSON ONLY (rewrite EVERY beat that has errors or <14 words on Beats 2..6 as a 14-16 word two-clause sentence joined by while/so/and): '
        f'{{"patches":[{{"id":3,"display_text":"{patch_ex}","highlight_phrase":"clear step-by-step","metric_value":"{lang_badge}"}}]}}'
    )
    return sys_prompt, usr_prompt


def _build_storyboard_prompts(
    facts: RepoFacts,
    prior_violations: list[str],
    prior_beats: Optional[list[dict[str, Any]]] = None,
    style: Optional[VideoStyleProfile] = None,
) -> tuple[str, str]:
    is_non_dev = style is not None and style.style_id not in ("dark_macbook_studio_v1", "dev_macbook_3d")
    shot_mix_hint = (
        f"Beat 1 shot_type='{style.preferred_shot_mix[0]}', then rotate creatively across {list(style.preferred_shot_mix)} (never stick to one shot type or repeat >2 in a row)."
        if is_non_dev and style is not None
        else 'Beat 1 shot_type="kinetic_hook"/HERO_ISOMETRIC; Beat 2 shot_type="flow_diagram"/SCREEN_FOCUS; Beat 3 KEYBOARD_MACRO, Beat 4 SCREEN_FOCUS, Beat 5 HERO_ISOMETRIC, Beat 6 WIDE_DESK (all laptop_3d).'
    )
    accents_hint = list(style.accent_palette) if style else DEFAULT_ACCENTS
    non_dev_rule = (
        "\n7) CONSUMER/EXPLAINER NARRATIVE ARC & LABELS:\n"
        "   - Structure beats as: Beat 1 Pattern-Interrupt Hook -> Beat 2 Problem/Tension -> Beats 3..5 Concrete Proof -> Beat 6 CTA.\n"
        "   - NEVER start >2 beats with the same opening word (do NOT repeat the brand name at the start of every beat — vary subjects, questions, and verbs!).\n"
        "   - On hero_metric beats, metric_value MUST be a numeric stat or comparison ('750+', 'Old vs New', 'Zero Fees'), NEVER a bare generic word.\n"
        "   - Mention tech stack terms (TypeScript, React, Next.js, Python, Node) AT MOST ONCE total across ALL 6 beats.\n"
        "   - Output 2-3 micro_cues per beat: [{\"anchor_word\":\"...\",\"action\":\"tap_ripple|card_deal|tile_spotlight|gauge_sweep|scroll_to_item|badge_pop|highlight_sweep\",\"target_index\":0..2,\"sfx_hint\":\"soft_tap|ui_pop|tick|none\"}]."
        if is_non_dev
        else ""
    )
    sys_prompt = f"""Generate a crisp 6-beat vertical short-form video storyboard (JSON only).
RULES:
1) Exactly 6 beats (id 1..6). Total display_text words across ALL 6 beats MUST be 78..92:
   - Beat 1: crisp 7-10 word hook (NEVER "Meet", "Introducing", "Discover", or "open-source").
   - Beats 2..6: write 14-16 everyday words EACH using a TWO-CLAUSE sentence (e.g. "... while ... so ...")! Plain spoken English ONLY: NEVER paste '[', ']', '\\', '|', or backticks in display_text (keep flags/pipes solely in "command").
   - Beat 6: MUST be a closing CTA ("Install...", "Run...", "Try...", or "Star...") with ZERO fake durations (NEVER say "30 seconds").
2) Shot mix: {shot_mix_hint}
   - Valid shot_type values: laptop_3d | mobile_device | kinetic_hook | flow_diagram | editorial_card | bento_metrics | split_compare | card_stack | hero_metric | kinetic_statement.
3) SEMANTIC + COMMAND GROUNDING:
   - Every command MUST come verbatim from cli_commands (or documented binary+flags) AND match what that beat's display_text talks about (e.g. if narration says "--json", command MUST have "--json").
   - Every number MUST appear verbatim in verified_numbers with units (otherwise use comparisons like "Old vs New", "Zero Fees", "Real Savings" — NEVER invent numbers like "30 seconds", "40%", "100", or "4.2s").
4) highlight_phrase MUST be an exact 1-3 word substring inside display_text. Cycle accent_color from {accents_hint}. Never use purple hex colors.
5) SKILL RESTRAINT: Optional "skill_id" (null or a skill_id from AVAILABLE_SKILLS) on AT MOST 2-3 hero beats where trigger_condition fits and duration_ms fits beat duration; NEVER reuse the same skill_id within 2 consecutive beats.
6) FEATURE GROUNDING: Every middle beat (2..5) MUST describe real domain features/tracks from 'features' — NEVER generic boilerplate like "compiles TypeScript" or "runs smoothly without restarting the server".{non_dev_rule}"""

    skills_catalog = format_skills_for_director(load_compiled_skills())
    pri_nums = _prioritized_numbers(facts)
    brand_display = (
        normalize_identifier_for_speech(facts.repo_name).title()
        if is_non_dev
        else facts.repo_name
    )
    badge_1 = pri_nums[0] if pri_nums else ("Daily Habits" if is_non_dev else f"{facts.primary_language} App")
    domain_kws = prioritize_feature_tokens(_extract_feature_tokens(facts), 12)
    sample_kw = domain_kws[0] if domain_kws else facts.primary_language.lower()
    clean_tagline = _clean_non_dev_text(facts.tagline, is_non_dev=is_non_dev)

    compact_facts = {
        "repo": brand_display,
        "tagline": (clean_tagline or brand_display)[:140],
        "stars": facts.stars_display if facts.stars > 0 else "New Repo",
        "license": facts.license,
        "cli_commands": facts.cli_commands[:10],
        "benchmarks": [_clean_non_dev_text(b[:100], is_non_dev=is_non_dev) for b in facts.benchmarks_and_numbers[:4]],
        "verified_numbers": pri_nums,
        "feature_keywords": domain_kws,
        "features": [_clean_non_dev_text(f[:95], is_non_dev=is_non_dev) for f in facts.key_features[:8]],
    }
    if not is_non_dev:
        compact_facts["lang"] = facts.primary_language
    shot_example_1 = style.preferred_shot_mix[0] if style and style.preferred_shot_mix else "kinetic_hook"
    shot_example_2 = style.preferred_shot_mix[1] if style and len(style.preferred_shot_mix) > 1 else "flow_diagram"
    accent_1 = style.accent_palette[0] if style and style.accent_palette else "#00F0FF"
    accent_2 = style.accent_palette[1] if style and len(style.accent_palette) > 1 else "#10B981"
    metric_label_ex = "COSTLY TRAP" if is_non_dev else "STACK"
    metric_val_2 = "Old vs New" if is_non_dev else facts.primary_language
    eyebrow_1 = "HIDDEN TRAP" if is_non_dev else "01 / HOOK"
    eyebrow_2 = sample_kw.upper()[:14] if is_non_dev else f"02 / {sample_kw.upper()[:12]}"
    schema = (
        '{"beats":['
        f'{{"id":1,"eyebrow":"{eyebrow_1}","shot_type":"{shot_example_1}","camera_mode":"HERO_ISOMETRIC","accent_color":"{accent_1}","skill_id":null,'
        f'"display_text":"Stop guessing how {brand_display} simplifies confusing workflows daily.","highlight_phrase":"simplifies confusing",'
        f'"command":"{facts.cli_commands[0] if facts.cli_commands else facts.binary_names[0]}","metric_label":"{metric_label_ex}","metric_value":"{badge_1}","subtitle":"Core Focus"}},'
        f'{{"id":2,"eyebrow":"{eyebrow_2}","shot_type":"{shot_example_2}","camera_mode":"SCREEN_FOCUS","accent_color":"{accent_2}","skill_id":null,'
        f'"display_text":"Hidden rules turn {sample_kw} into guesswork while clear interactive steps protect daily budgets.","highlight_phrase":"{sample_kw}",'
        f'"command":"{facts.cli_commands[1] if len(facts.cli_commands) > 1 else facts.binary_names[0]}","metric_label":"CHECK","metric_value":"{metric_val_2}","subtitle":"Real {sample_kw}"}}'
        ']}'
    )
    feedback = ""
    if prior_violations:
        feedback = "\nFIX THESE EXACT ERRORS:\n- " + "\n- ".join(prior_violations[:6])
    if prior_beats:
        short_ids = [
            f"Beat {b.get('id')} ({len(str(b.get('display_text') or '').split())}w)"
            for b in prior_beats
            if isinstance(b, dict) and int(b.get("id") or 0) > 1 and len(str(b.get("display_text") or "").split()) < 14
        ]
        if short_ids:
            feedback += f"\nREWRITE {', '.join(short_ids)} AS FULL 15-WORD TWO-CLAUSE SENTENCES SO TOTAL REACHES 82..92 WORDS!"

    style_summary = (
        {"style_id": style.style_id, "name": style.name, "pacing": style.pacing_profile, "preferred_shots": style.preferred_shot_mix, "accents": style.accent_palette, "preferred_skill_categories": style.preferred_skill_categories}
        if style
        else None
    )
    usr_prompt = (
        f"FACTS:{json.dumps(compact_facts, separators=(',', ':'))}\n"
        + (f"ACTIVE_STYLE:{json.dumps(style_summary, separators=(',', ':'))}\n" if style_summary else "")
        + f"AVAILABLE_SKILLS:{skills_catalog}\n"
        f"SCHEMA (output 6-7 full beats totaling 78-92 words):{schema}{feedback}"
    )
    return sys_prompt, usr_prompt


def _build_screen_prompts(
    facts: RepoFacts,
    storyboard_beats: list[dict[str, Any]],
    prior_violations: list[str],
    used_details: Optional[list[str]] = None,
    style: Optional[VideoStyleProfile] = None,
) -> tuple[str, str]:
    is_non_dev = style is not None and style.style_id not in ("dark_macbook_studio_v1", "dev_macbook_3d")
    label_rule = (
        "\n6) NON-DEV VISUAL CARD RULE: NEVER use template/meta labels ('MODE', 'CORE', 'OUT', 'ACTION', 'CMD', 'TRACK', 'BENEFIT', 'PROOF'), shell commands ('npm run dev'), or tech stack words ('TypeScript', 'React', 'Next.js', 'Python')! Write unique 1-2 word domain labels per beat and fresh beat-specific facts WITHOUT copying 3-word phrases from beat summary or DO_NOT_REUSE_ROWS."
        if is_non_dev
        else ""
    )
    sys_prompt = f"""Populate visual stage cards/rows and callout badges for EACH beat in BEATS (JSON only, one entry per id).
RULES:
1) Output an entry in "screens" for EVERY id in BEATS (preserve exact id integers!).
2) Each beat needs: notification {{title (<=30 chars), body (<=44 chars)}}, and 3 unique lines [{{label, detail (<=44 chars), tone in [cyan,emerald,amber,rose,slate]}}].
3) UNIQUE PER-BEAT ROWS & COMPLEMENTARY VISUALS: Every beat MUST have 3 fresh rows tailored to THAT beat (NEVER copy DO_NOT_REUSE_ROWS or repeat across beats), include ONE topical word from must_echo_one_keyword, and show COMPLEMENTARY concrete facts rather than parroting the caption sentence!
4) NO PLACEHOLDERS OR BARE NUMBERS: NEVER output shot/camera names ("Flow Diagram", "Keyboard Macro", "Screen Focus", "Hero Shot", "Wide Desk", "INPUT -> PIPE"), single digits ("8"), or raw floats ("5.2") without units!
5) ZERO INVENTIONS OR FAKE NUMBERS: Write ZERO digits (0-9) inside detail or notification.body UNLESS that exact number appears verbatim in benchmark_numbers! NEVER write '100', '90%', '100k', '70', or '2s'—use pure words ("Zero fees", "Clear guide", "Fast check") instead.{label_rule}"""

    def _pick_echo_words(beat: dict[str, Any]) -> list[str]:
        toks = sorted(
            _content_tokens(str(beat.get("display_text") or ""), facts.repo_name),
            key=lambda t: (t not in {"gitignore", "unicode", "json", "parallel", "syntax", "theme", "git", "diff", "binary", "filter", "install"}, -len(t), t),
        )
        return toks[:3]

    slim_beats = [
        {
            "id": b.get("id"),
            "command": b.get("command"),
            "topic": (
                lambda t: "CORE"
                if any(ph in t.lower() for ph in ("flow", "diagram", "keyboard", "macro", "screen", "focus", "hero", "wide"))
                else t
            )(re.sub(r"^\d+\s*/\s*", "", str(b.get("eyebrow") or "CORE"))),
            "summary": b.get("display_text"),
            "must_echo_word": (_pick_echo_words(b) or ["core"])[0],
            "must_echo_one_keyword": _pick_echo_words(b),
        }
        for b in storyboard_beats
    ]
    bench_only = [n for n in _prioritized_numbers(facts) if n != facts.stars_display]
    brand_display = normalize_identifier_for_speech(facts.repo_name).title() if is_non_dev else facts.repo_name
    clean_feats = [
        _clean_non_dev_text(f[:85], is_non_dev=is_non_dev)
        for f in facts.key_features[:5]
    ]
    compact_facts: dict[str, Any] = {
        "repo": brand_display,
        "license": facts.license,
        "github_stars": facts.stars_display if facts.stars > 0 else "Open Source",
        "benchmark_numbers": bench_only,
        "features": clean_feats,
    }
    if not is_non_dev:
        compact_facts["lang"] = facts.primary_language
    schema = (
        '{"screens":[{"id":1,"notification":{"title":"<=28 char badge","body":"<=42 char unique beat summary"},'
        '"lines":[{"label":"<1-2w topic tag>","detail":"<=42 chars unique beat-specific fact","tone":"cyan"},'
        '{"label":"<1-2w angle tag>","detail":"<=42 chars distinct user step","tone":"emerald"},'
        '{"label":"<1-2w outcome tag>","detail":"<=42 chars concrete safeguard","tone":"amber"}]}]}'
        if is_non_dev
        else '{"screens":[{"id":1,"mode":"terminal_remotes","notification":{"title":"...","body":"..."},'
        '"lines":[{"label":"MODE","detail":"<=44 chars","tone":"cyan"},'
        '{"label":"CORE","detail":"<=44 chars","tone":"emerald"},'
        '{"label":"OUT","detail":"<=44 chars","tone":"amber"}]}]}'
    )
    feedback = ""
    if used_details:
        feedback += f"\nDO_NOT_REUSE_ROWS:{json.dumps(used_details[-10:], separators=(',', ':'))}"
    if prior_violations:
        feedback += "\nFIX ERRORS:\n- " + "\n- ".join(prior_violations[:5])

    usr_prompt = (
        f"FACTS:{json.dumps(compact_facts, separators=(',', ':'))}\n"
        f"BEATS:{json.dumps(slim_beats, separators=(',', ':'))}\n"
        f"SCHEMA:{schema}{feedback}"
    )
    return sys_prompt, usr_prompt


def _assemble_script_plan(
    facts: RepoFacts,
    storyboard: dict[str, Any],
    screens_obj: dict[str, Any],
    style: Optional[VideoStyleProfile] = None,
) -> ScriptPlan:
    raw_beats = storyboard.get("beats")
    if not isinstance(raw_beats, list) or not raw_beats:
        raise ValueError("Storyboard missing 'beats' list.")
    raw_screens = screens_obj.get("screens") if isinstance(screens_obj.get("screens"), list) else []
    screen_by_id: dict[int, dict[str, Any]] = {}
    for rs in raw_screens:
        if isinstance(rs, dict) and rs.get("id") is not None:
            try:
                screen_by_id[int(rs["id"])] = rs
            except Exception:
                pass

    fallback_cmd = facts.cli_commands[0] if facts.cli_commands else f"{facts.binary_names[0]} --help"
    beats: list[BeatPlan] = []
    for idx, rb in enumerate(raw_beats[:7], start=1):
        if not isinstance(rb, dict):
            raise ValueError(f"Beat {idx} is not an object.")
        bid = int(rb.get("id") or idx)
        scr_extra = screen_by_id.get(bid, {})

        display_text = str(rb.get("display_text") or "").strip()[:140]
        highlight = str(rb.get("highlight_phrase") or "").strip()
        if highlight.lower() not in display_text.lower() and display_text:
            words = display_text.split()
            highlight = " ".join(words[: min(2, len(words))])

        default_non_dev_shot = (
            style.preferred_shot_mix[(idx - 1) % len(style.preferred_shot_mix)]
            if style is not None and style.preferred_shot_mix
            else "editorial_card"
        )
        forbids_laptop = (
            style is not None
            and style.style_id not in ("dark_macbook_studio_v1", "dev_macbook_3d")
            and "laptop_3d" not in style.preferred_shot_mix
        )
        shot_type = str(rb.get("shot_type") or (default_non_dev_shot if forbids_laptop else "laptop_3d"))
        if shot_type not in VALID_SHOTS or (forbids_laptop and shot_type == "laptop_3d"):
            shot_type = default_non_dev_shot if forbids_laptop else "laptop_3d"
        if (
            idx == 1
            and style is not None
            and style.preferred_shot_mix
            and style.preferred_shot_mix[0] == "kinetic_statement"
        ):
            shot_type = "kinetic_statement"
        elif (
            forbids_laptop
            and style is not None
            and style.preferred_shot_mix
            and beats
        ):
            cycle = [s for s in style.preferred_shot_mix if s != "laptop_3d"]
            used_shots = {b.shot_type for b in beats}
            if len(cycle) >= 3 and shot_type in used_shots:
                unseen = [s for s in cycle if s not in used_shots]
                if unseen:
                    shot_type = unseen[0]
            if len(cycle) >= 2 and shot_type == beats[-1].shot_type:
                shot_type = cycle[(idx - 1) % len(cycle)]
                if shot_type == beats[-1].shot_type:
                    shot_type = cycle[idx % len(cycle)]

        camera_mode = str(rb.get("camera_mode") or "HERO_ISOMETRIC")
        if camera_mode not in VALID_CAMERAS:
            camera_mode = "HERO_ISOMETRIC"
        if shot_type == "laptop_3d":
            laptop_idx = sum(1 for prev in beats if prev.shot_type == "laptop_3d")
            laptop_cycle = ["KEYBOARD_MACRO", "SCREEN_FOCUS", "HERO_ISOMETRIC", "WIDE_DESK"]
            # If the LLM duplicated the previous laptop_3d beat's camera_mode, cycle cleanly across hero/closeup angles
            prev_laptop_cam = next(
                (prev.camera_mode for prev in reversed(beats) if prev.shot_type == "laptop_3d"),
                None,
            )
            if prev_laptop_cam is not None and camera_mode == prev_laptop_cam:
                camera_mode = laptop_cycle[laptop_idx % len(laptop_cycle)]

        palette = list(style.accent_palette) if style and style.accent_palette else DEFAULT_ACCENTS
        accent = str(rb.get("accent_color") or palette[(idx - 1) % len(palette)]).upper()
        if (
            not re.match(r"^#[0-9A-F]{6}$", accent)
            or accent in BANNED_PURPLE_HEX
            or (style is not None and accent not in palette)
            or (idx > 1 and accent == beats[-1].accent_color.upper())
        ):
            accent = palette[(idx - 1) % len(palette)]

        scr_mode = str(scr_extra.get("mode") or rb.get("mode") or "terminal_remotes")
        if shot_type == "flow_diagram":
            scr_mode = "cloud_transfer"
        elif scr_mode not in VALID_SCREEN_MODES:
            scr_mode = "terminal_remotes"

        raw_lines = scr_extra.get("lines") if isinstance(scr_extra.get("lines"), list) else []
        lines: list[ScreenLineSpec] = []
        for l_idx, rl in enumerate(raw_lines[:4]):
            if isinstance(rl, dict) and str(rl.get("detail") or "").strip():
                tone = str(rl.get("tone") or "cyan")
                if tone not in VALID_TONES:
                    tone = "cyan"
                lines.append(
                    ScreenLineSpec(
                        label=str(rl.get("label") or f"KEY{l_idx+1}")[:48],
                        detail=_clip_words(str(rl.get("detail") or ""), 64),
                        tone=tone,  # type: ignore[arg-type]
                    )
                )
        if len(lines) < 2:
            raise ValueError(f"Beat {bid} returned only {len(lines)} Step 1B screen lines (expected >= 2).")
        is_dev_shot = shot_type == "laptop_3d" or (style is None or style.style_id in ("dark_macbook_studio_v1", "dev_macbook_3d"))
        raw_eyebrow = str(rb.get("eyebrow") or f"0{idx} / ENGINE")[:40]
        if not is_dev_shot:
            raw_eyebrow = re.sub(r"^\d+\s*/\s*", "", raw_eyebrow).strip()
            if not raw_eyebrow or raw_eyebrow.upper() in {"FEATURE", "HOOK", "CORE", "TRACK", "ENGINE", "GUIDE"}:
                fallback_tag = lines[0].label if lines else (rb.get("subtitle") or facts.repo_name)
                raw_eyebrow = str(fallback_tag).upper()[:28]
        if any(
            ph in raw_eyebrow.lower()
            for ph in ("flow diagram", "keyboard macro", "screen focus", "hero shot", "hero isometric", "wide desk")
        ):
            raw_eyebrow = (str(lines[0].label).upper()[:28] if lines else "KEY INSIGHT") if not is_dev_shot else f"0{idx} / ENGINE"
        if len(lines) == 2:
            raw_fb = facts.key_features[(idx - 1) % max(1, len(facts.key_features))] if facts.key_features else str(rb.get("subtitle") or facts.primary_language)
            feat_fb = _clean_non_dev_text(raw_fb, is_non_dev=not is_dev_shot) or "Verified Steps"
            fallback_lbl = "CORE" if shot_type == "laptop_3d" else "Key Check"
            lines.append(
                ScreenLineSpec(
                    label=fallback_lbl,
                    detail=_clip_words(feat_fb, 56),
                    tone="slate",
                )
            )

        raw_notif = scr_extra.get("notification")
        if not isinstance(raw_notif, dict) or not str(raw_notif.get("title") or "").strip() or not str(raw_notif.get("body") or "").strip():
            raise ValueError(f"Beat {bid} missing Step 1B notification title/body.")
        notif = NotificationSpec(
            title=_clip_words(str(raw_notif["title"]), 32),
            body=_clip_words(str(raw_notif["body"]), 46),
        )

        clean_brand_title = normalize_identifier_for_speech(facts.repo_name).title()
        safe_subtitle = _clean_non_dev_text(
            str(rb.get("subtitle") or facts.tagline),
            is_non_dev=not is_dev_shot,
        ) or clean_brand_title
        win_title = (
            f"{facts.repo_name} — zsh"[:64]
            if is_dev_shot
            else f"{clean_brand_title} · {_clean_non_dev_text(str(rb.get('subtitle') or 'Live Guide'), is_non_dev=True)[:32]}"[:64]
        )

        screen = ScreenSpec(
            window_title=win_title,
            mode=scr_mode,  # type: ignore[arg-type]
            command=str(rb.get("command") or fallback_cmd)[:96],
            prompt="~ ❯",
            subtitle=safe_subtitle[:96],
            metric_label=str(rb.get("metric_label") or ("FOCUS" if not is_dev_shot else facts.primary_language.upper()))[:48],
            metric_value=str(rb.get("metric_value") or facts.stars_display or facts.license)[:48],
            progress_pct=94.0 if shot_type == "flow_diagram" else 100.0,
            lines=lines,
        )

        raw_cues = rb.get("micro_cues")
        parsed_cues: list[MicroCue] = []
        if isinstance(raw_cues, list):
            for rc in raw_cues[:4]:
                if isinstance(rc, dict) and str(rc.get("anchor_word") or "").strip():
                    try:
                        parsed_cues.append(MicroCue.model_validate(rc))
                    except Exception:
                        pass
        if len(parsed_cues) < 2:
            parsed_cues = default_cues_for_beat(shot_type, display_text)

        full_bleed_shots = {"mobile_device", "card_stack", "hero_metric", "kinetic_statement", "bento_metrics"}
        callout_skin = style.callout_skin if style else "notification_pill"
        show_callout = (
            callout_skin != "none"
            and (is_dev_shot or shot_type not in full_bleed_shots or idx == len(raw_beats))
        )
        surface_mode: Literal["default", "inverted"] = (
            "inverted"
            if (not is_dev_shot and style is not None and style.surface_polarity in ("light", "warm_paper") and idx in (3, 5))
            else "default"
        )

        raw_skill_id = rb.get("skill_id")
        clean_skill_id = (
            str(raw_skill_id).strip()
            if isinstance(raw_skill_id, str) and raw_skill_id.strip().lower() not in ("", "null", "none")
            else None
        )

        beats.append(
            BeatPlan(
                id=idx,
                eyebrow=raw_eyebrow,
                shot_type=shot_type,  # type: ignore[arg-type]
                display_text=display_text,
                spoken_text=normalize_for_tts(display_text),
                highlight_phrase=highlight or facts.repo_name,
                camera_mode=camera_mode,  # type: ignore[arg-type]
                accent_color=accent,
                notification=notif,
                screen=screen,
                skill_id=clean_skill_id,
                micro_cues=parsed_cues,
                show_callout=show_callout,
                surface_mode=surface_mode,
            )
        )

    return ScriptPlan(
        topic=f"{facts.repo_name} ({facts.primary_language})",
        product_name=facts.repo_name,
        beats=beats,
        style=style_profile_to_spec(style) if style else None,
    )


def _precheck_storyboard_beats(
    raw_beats: list[Any],
    facts: RepoFacts,
    style: Optional[VideoStyleProfile] = None,
) -> list[str]:
    issues: list[str] = []
    valid_beats = [rb for rb in raw_beats[:7] if isinstance(rb, dict)]
    sb_counts = [len(str(rb.get("display_text") or "").split()) for rb in valid_beats]
    sb_total = sum(sb_counts)
    if not (5 <= len(sb_counts) <= 7) or not (75 <= sb_total <= 100):
        per_b = ", ".join(f"Beat {i+1}={w}w" for i, w in enumerate(sb_counts))
        issues.append(
            f"Storyboard display_text word budget must be 75..100 words, got {sb_total}w ([{per_b}]). Expand short Beats 2..6 to 14-16 words while keeping Beat 1 <= 10 words!"
        )
    if valid_beats:
        b1_text = str(valid_beats[0].get("display_text") or "")
        if len(b1_text.split()) > 11:
            issues.append(f"Beat 1 hook must be <= 11 words, got {len(b1_text.split())} words ('{b1_text}').")
        if BOILERPLATE_INTRO_RE.search(b1_text):
            issues.append(f"Beat 1 uses banned boilerplate intro phrasing: '{b1_text}'.")
        last_b = valid_beats[-1]
        if not CTA_RE.search(f"{last_b.get('display_text', '')} {last_b.get('command', '')}"):
            issues.append(f"Final Beat {last_b.get('id', len(valid_beats))} must include a closing CTA (star/try/install/comment/run).")

    if len(valid_beats) >= 5:
        opener_ids: dict[str, list[int]] = {}
        for i_o, rb in enumerate(valid_beats, start=1):
            m_open = re.match(r"^\s*([A-Za-z0-9']+)", str(rb.get("display_text") or ""))
            if m_open:
                w = m_open.group(1).lower()
                opener_ids.setdefault(w, []).append(int(rb.get("id") or i_o))
        for w, ids_o in opener_ids.items():
            if len(ids_o) > 2:
                issues.append(
                    f"Sentence opener repetition: '{w}' starts Beats {ids_o} (max 2 allowed; rewrite Beats {ids_o[1:]} starting with varied words like 'Avoid', 'Master', 'Check', 'Compare')."
                )
    is_non_dev = style is not None and style.style_id not in ("dark_macbook_studio_v1", "dev_macbook_3d")
    for i, rb in enumerate(valid_beats, start=1):
        bid = int(rb.get("id") or i)
        if is_non_dev and str(rb.get("shot_type") or "") == "hero_metric":
            mv_h = str(rb.get("metric_value") or "").strip()
            if not mv_h or not re.search(r"(?:\d|vs\b|/|%|\+|zero\b|free\b|instant\b)", mv_h, re.IGNORECASE):
                issues.append(
                    f"Beat {bid} (hero_metric): metric_value '{mv_h}' must show a real figure or comparison ('750+', 'Old vs New', 'Zero Fees')."
                )
    feature_tokens = _extract_feature_tokens(facts)
    for i, rb in enumerate(valid_beats, start=1):
        bid = int(rb.get("id") or i)
        dt = str(rb.get("display_text") or "")
        cmd = str(rb.get("command") or "")
        if 1 < i < len(valid_beats) and len(feature_tokens) >= 2 and not _text_matches_feature_tokens(dt, feature_tokens):
            issues.append(
                f"Beat {bid} (feature_grounding): replace generic dev cliché with a real product feature from {prioritize_feature_tokens(feature_tokens, 8)}."
            )
        if ACADEMIC_SLOP_RE.search(dt):
            issues.append(f"Beat {bid}: contains stiff academic/AI-slop phrasing.")
        if re.search(r"[\[\]\\|`]", dt):
            issues.append(
                f"Beat {bid}: display_text must be plain spoken English with NO '[', ']', '\\', '|', or backticks ('{dt}'). Remove the CLI pipe/regex characters!"
            )
        for sf in re.findall(r"(?<!\w)(--[A-Za-z][A-Za-z0-9-]+|-[A-Za-z])\b", dt):
            if sf.lower() not in cmd.lower():
                issues.append(f"Beat {bid}: display_text cites flag '{sf}', so command ('{cmd}') must include '{sf}'.")
        mv = str(rb.get("metric_value") or "").strip()
        if mv and (re.fullmatch(r"\d", mv) or re.fullmatch(r"\d+\.\d+", mv)):
            issues.append(f"Beat {bid} (metric_value): bare numeric badge '{mv}' lacks unit/context label; use words like '{facts.primary_language}'.")
        for fname, val in (("display_text", dt), ("metric_value", mv)):
            for m in NUMERIC_CLAIM_RE.finditer(val):
                if not _number_is_grounded(m.group(1), m.group(2) or "", facts):
                    issues.append(f"Beat {bid} ({fname}): ungrounded number/claim '{m.group(0)}' not found in repo_facts.json.")
    return issues


def generate_grounded_script_plan(
    facts: RepoFacts,
    cache_dir: Optional[Path] = None,
    use_cache: bool = True,
    max_retries: int = 6,
    requested_style: str = "auto",
    style: Optional[VideoStyleProfile] = None,
) -> tuple[ScriptPlan, str]:
    """Generate a critic-verified ScriptPlan from RepoFacts via Gemini, Groq, or Ollama."""
    active_style = style or select_style_for_topic(
        f"{facts.repo_name} {facts.primary_language} {facts.tagline} {' '.join(facts.key_features[:4])}",
        requested_style=requested_style,
    )
    default_cache = Path(__file__).resolve().parents[1] / ".cache"
    cache = StageCache(cache_dir or default_cache, enabled=use_cache)
    cache_key = sha256_json(
        {
            "facts_sha256": facts.facts_sha256,
            "style_id": active_style.style_id,
            "spec": DIRECTOR_SPEC_VERSION,
        }
    )
    if cache.has_files("script", cache_key, ["script_plan.json", "meta.json"]):
        cached_plan = ScriptPlan.model_validate(cache.load_json("script", cache_key, "script_plan.json"))
        critic = evaluate_script_plan(cached_plan, facts, style=active_style)
        if critic.passed:
            meta = cache.load_json("script", cache_key, "meta.json")
            return cached_plan, str(meta.get("provider", "cached"))

    gemini_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    groq_key = os.environ.get("GROQ_API_KEY")
    explicit_ollama = os.environ.get("OLLAMA_HOST")

    def _run_attempts(
        invoke_fn: Callable[[str, str, int, str], str],
        provider_label: str,
    ) -> ScriptPlan:
        violations: list[str] = []
        storyboard: Optional[dict[str, Any]] = None
        last_failed_beats: Optional[list[dict[str, Any]]] = None
        screens_by_id: dict[int, dict[str, Any]] = {}
        patch_failures = 0

        for attempt in range(1, max_retries + 2):
            t0 = time.time()
            print(f"    -> [{provider_label}] Director attempt {attempt}/{max_retries + 1}...", flush=True)
            try:
                # Only regenerate storyboard when storyboard fields failed (preserve valid storyboard if only Step 1B screen lines failed)
                need_storyboard = storyboard is None or any(
                    k in v
                    for v in violations
                    for k in (
                        "Total display_text word budget",
                        "Storyboard display_text",
                        "Beat 1 hook",
                        "Beat 1 uses banned",
                        "closing CTA",
                        "academic/AI-slop",
                        "raw regex",
                        "highlight_phrase",
                        "unknown binary",
                        "ungrounded CLI flag",
                        "shot_type",
                        "camera_mode",
                        "(metric_value)",
                        "(subtitle)",
                        "display_text must be natural",
                        "display_text):",
                        "display_text cites flag",
                        "skill_id",
                        "cooldown",
                        "restraint",
                        "exceeds beat duration",
                        "(feature_grounding)",
                        "Stack-word spam",
                        "Anti-monotony",
                        "Sentence opener repetition",
                        "(hero_metric)",
                        "open on a full-bleed",
                    )
                )
                if need_storyboard:
                    screens_by_id.clear()
                    use_patch = (
                        last_failed_beats is not None
                        and 5 <= len(last_failed_beats) <= 7
                        and patch_failures < 2
                    )
                    if use_patch and last_failed_beats is not None:
                        sb_sys, sb_usr = _build_storyboard_patch_prompts(facts, last_failed_beats, violations, style=active_style)
                        sb_prefix = '{"patches":['
                    else:
                        sb_sys, sb_usr = _build_storyboard_prompts(facts, violations, last_failed_beats, style=active_style)
                        sb_prefix = '{"beats":['
                    try:
                        sb_resp = _extract_json_object(invoke_fn(sb_sys, sb_usr, attempt, sb_prefix))
                        if use_patch and isinstance(sb_resp.get("patches"), list) and last_failed_beats is not None:
                            by_id = {
                                int(b.get("id") or i + 1): dict(b)
                                for i, b in enumerate(last_failed_beats)
                            }
                            for patch in sb_resp["patches"]:
                                if isinstance(patch, dict) and patch.get("id") is not None:
                                    pid = int(patch["id"])
                                    if pid in by_id:
                                        for k in ("display_text", "highlight_phrase", "command", "metric_value", "subtitle", "eyebrow", "skill_id"):
                                            if k in patch and (k == "skill_id" or patch.get(k)):
                                                by_id[pid][k] = patch[k]
                            storyboard = {"beats": [by_id[k] for k in sorted(by_id)]}
                        else:
                            storyboard = sb_resp
                    except (json.JSONDecodeError, ValueError, httpx.HTTPError) as exc:
                        storyboard = None
                        if use_patch:
                            patch_failures += 1
                            if patch_failures >= 2:
                                last_failed_beats = None
                        violations = [f"Storyboard attempt {attempt} invalid JSON ({time.time() - t0:.1f}s): {exc}"]
                        print(f"⚠️  [Director] {violations[0]}", flush=True)
                        continue
                    raw_beats = storyboard.get("beats", []) if isinstance(storyboard, dict) else []
                    pre_issues = _precheck_storyboard_beats(raw_beats, facts, style=active_style)
                    if pre_issues:
                        violations = pre_issues
                        last_failed_beats = [b for b in raw_beats[:7] if isinstance(b, dict)]
                        if use_patch:
                            patch_failures += 1
                            if patch_failures >= 2:
                                last_failed_beats = None
                        storyboard = None
                        print(
                            f"⚠️  [Director Critic] Attempt {attempt}/{max_retries + 1} fast-rejected storyboard in {time.time() - t0:.1f}s: {violations[:2]}",
                            flush=True,
                        )
                        continue
                    last_failed_beats = [b for b in raw_beats[:7] if isinstance(b, dict)]
                    patch_failures = 0

                raw_beats = storyboard.get("beats", []) if isinstance(storyboard, dict) else []
                all_beats = [b for b in raw_beats if isinstance(b, dict)]
                expected_ids = [int(b.get("id") or i + 1) for i, b in enumerate(all_beats)]
                bad_ids: set[int] = set(id_val for id_val in expected_ids if id_val not in screens_by_id)
                if not need_storyboard and screens_by_id:
                    for v in violations:
                        m_b = re.match(r"Beat (\d+)\b", v)
                        if m_b:
                            bad_ids.add(int(m_b.group(1)))
                        elif any(
                            tag in v
                            for tag in (
                                "Recycled terminal row detail",
                                "Recycled notification.body",
                                "banned developer/slide tag",
                                "raw CLI install/run text",
                                "anti_duplication",
                            )
                        ):
                            bad_ids.update(expected_ids)
                if not bad_ids:
                    bad_ids.update(expected_ids)

                target_beats = [
                    b for i, b in enumerate(all_beats) if int(b.get("id") or i + 1) in bad_ids
                ]
                for chunk_start in range(0, len(target_beats), 2):
                    chunk = target_beats[chunk_start : chunk_start + 2]
                    used_rows = [
                        str(ln.get("detail") or "")
                        for sid in sorted(screens_by_id)
                        if sid not in {int(cb.get("id") or 0) for cb in chunk}
                        for ln in (screens_by_id[sid].get("lines") or [])
                        if isinstance(ln, dict) and ln.get("detail")
                    ]
                    sc_sys, sc_usr = _build_screen_prompts(facts, chunk, violations, used_rows, style=active_style)
                    sc_resp = _extract_json_object(invoke_fn(sc_sys, sc_usr, attempt, '{"screens":['))
                    raw_sc_list: list[dict[str, Any]] = []
                    for alt_key in ("screens", "beats", "items"):
                        if isinstance(sc_resp.get(alt_key), list):
                            raw_sc_list = [x for x in sc_resp[alt_key] if isinstance(x, dict)]
                            break
                    if not raw_sc_list and all(isinstance(v, dict) for v in sc_resp.values()):
                        for k, v in sc_resp.items():
                            if k.isdigit():
                                raw_sc_list.append({"id": int(k), **v})
                    for s_idx, rs in enumerate(raw_sc_list):
                        sid = rs.get("id")
                        if sid is None and s_idx < len(chunk):
                            sid = chunk[s_idx].get("id")
                        if sid is not None:
                            screens_by_id[int(sid)] = rs

                missing_ids = [eid for eid in expected_ids if eid not in screens_by_id]
                if missing_ids:
                    raise ValueError(
                        f"Step 1B populated {len(screens_by_id)}/{len(expected_ids)} screens (missing={missing_ids})."
                    )
                screens_obj = {"screens": [screens_by_id[k] for k in sorted(screens_by_id)]}

                plan = _assemble_script_plan(facts, storyboard, screens_obj, style=active_style)
            except (json.JSONDecodeError, ValueError, ValidationError, httpx.HTTPError) as exc:
                violations = [f"Screen-lines attempt {attempt} produced invalid JSON/schema ({time.time() - t0:.1f}s): {exc}"]
                print(f"⚠️  [Director] {violations[0]}", flush=True)
                continue

            critic = evaluate_script_plan(plan, facts, style=active_style)
            if critic.passed:
                print(
                    f"    -> Attempt {attempt} passed critic ({time.time() - t0:.1f}s, {critic.total_words} words, beat1={critic.beat1_words}w).",
                    flush=True,
                )
                if cache.enabled:
                    cache.store_json("script", cache_key, "script_plan.json", plan.model_dump())
                    cache.store_json(
                        "script",
                        cache_key,
                        "meta.json",
                        {
                            "provider": provider_label,
                            "attempts": attempt,
                            "total_words": critic.total_words,
                            "beat1_words": critic.beat1_words,
                        },
                    )
                return plan

            per_beat_counts = ", ".join(f"Beat {b.id}={len(b.display_text.split())}w" for b in plan.beats)
            violations = list(critic.violations) + [
                f"Per-beat word counts: [{per_beat_counts}]; target 80..95 total words (14-17w each on Beats 2..6)."
            ]
            print(
                f"⚠️  [Director Critic] Attempt {attempt}/{max_retries + 1} rejected in {time.time() - t0:.1f}s ({len(critic.violations)} issues): {critic.violations[:3]}",
                flush=True,
            )

        raise RuntimeError(
            f"Director Agent failed grounding/retention critic after {max_retries + 1} attempts:\n- "
            + "\n- ".join(violations)
        )

    if gemini_key:
        provider = f"gemini:{os.environ.get('GEMINI_MODEL', 'gemini-2.5-flash')}"
        return _run_attempts(lambda s, u, _a, _p: _call_gemini(gemini_key, s, u), provider), provider

    if groq_key:
        provider = f"groq:{os.environ.get('GROQ_MODEL', 'llama-3.3-70b-versatile')}"
        return _run_attempts(lambda s, u, _a, _p: _call_groq(groq_key, s, u), provider), provider

    with _ephemeral_ollama_server(explicit_ollama) as active_ollama_url:
        model_name = _pick_ollama_model(active_ollama_url)
        provider = f"ollama:{model_name}"
        return (
            _run_attempts(
                lambda s, u, a, p: _call_ollama(
                    active_ollama_url,
                    model_name,
                    s,
                    u,
                    temperature=min(0.60, 0.25 + 0.14 * (a - 1)),
                    assistant_prefix=p,
                ),
                provider,
            ),
            provider,
        )
