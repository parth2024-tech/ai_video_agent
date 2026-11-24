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
from typing import Any, Callable, Iterator, Optional

import httpx
from pydantic import ValidationError

from v2.pipeline.cache import StageCache, sha256_json
from v2.pipeline.pronunciation import normalize_for_tts
from v2.pipeline.repo_ingestor import RepoFacts
from v2.pipeline.script_critic import evaluate_script_plan
from v2.pipeline.script_planner import (
    BeatPlan,
    NotificationSpec,
    ScreenLineSpec,
    ScreenSpec,
    ScriptPlan,
)

DIRECTOR_SPEC_VERSION = "director-agent-v6"

DEFAULT_ACCENTS = ["#00F0FF", "#10B981", "#38BDF8", "#FB7185", "#FBBF24", "#00F0FF"]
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
VALID_SHOTS = {"laptop_3d", "kinetic_hook", "flow_diagram"}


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
    preferred = ["qwen2.5", "qwen3:4b-fast", "llama3.2", "llama3.1:8b", "qwen3"]
    resp = httpx.get(f"{base_url}/api/tags", timeout=5.0)
    resp.raise_for_status()
    models = [m.get("name", "") for m in resp.json().get("models", []) if m.get("name")]
    if not models:
        raise RuntimeError("No local Ollama models installed.")
    override = os.environ.get("OLLAMA_MODEL")
    if override and override in models:
        return override
    for pref in preferred:
        for name in models:
            if pref in name:
                return name
    return models[0]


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


def _call_ollama(base_url: str, model: str, system_prompt: str, user_prompt: str) -> str:
    url = f"{base_url}/api/chat"
    prefix = "{"
    payload = {
        "model": model,
        "stream": False,
        "think": False,
        "options": {"temperature": 0.22, "num_ctx": 2560, "num_predict": 1100},
        "messages": [
            {"role": "system", "content": f"/no_think\n{system_prompt}"},
            {"role": "user", "content": user_prompt},
            {"role": "assistant", "content": prefix},
        ],
    }
    resp = httpx.post(url, json=payload, timeout=120.0)
    if resp.status_code == 400 and "think" in resp.text.lower():
        payload.pop("think", None)
        resp = httpx.post(url, json=payload, timeout=120.0)
    resp.raise_for_status()
    msg = resp.json().get("message", {})
    body = str(msg.get("content") or msg.get("thinking") or "")
    return body if body.lstrip().startswith("{") else (prefix + body)


def _clip_words(text: str, max_len: int = 58) -> str:
    clean = " ".join(text.split())
    if len(clean) <= max_len:
        return clean
    cut = clean[: max_len - 1].rsplit(" ", 1)[0]
    return (cut or clean[: max_len - 1]).rstrip(",;:")


def _prioritized_numbers(facts: RepoFacts) -> list[str]:
    bench_nums = re.findall(r"\b\d[\d,]*(?:\.\d+)?[kKmMxXs%]*\b", " ".join(facts.benchmarks_and_numbers))
    out: list[str] = []
    for tok in ([facts.stars_display] if facts.stars_display else []) + bench_nums + facts.verified_numbers:
        if tok and len(tok) <= 10 and tok not in out:
            out.append(tok)
    return out[:20]


def _build_storyboard_prompts(facts: RepoFacts, prior_violations: list[str]) -> tuple[str, str]:
    sys_prompt = """Generate a 6-beat developer video storyboard (JSON only).
RULES:
1) 6 or 7 beats (id 1..N). Total display_text words across ALL beats MUST be 78..92:
   - Beat 1: crisp 7-10 word hook (NEVER "Meet", "Introducing", "Discover", or "open-source").
   - Beats 2..N: 13-16 words EACH (write complete 2-clause developer sentences, never 8-word fragments!).
2) Shot mix: Beat 1 shot_type="kinetic_hook"/camera_mode="HERO_ISOMETRIC"; Beat 2 shot_type="flow_diagram"/camera_mode="SCREEN_FOCUS"; Beats 3..6 shot_type="laptop_3d" varying KEYBOARD_MACRO, SCREEN_FOCUS, HERO_ISOMETRIC, WIDE_DESK.
3) GROUNDING: Every command MUST be copied verbatim from cli_commands. Every number MUST appear verbatim in verified_numbers (never round "0.082s" -> "0.08s"). Otherwise avoid numbers and use text labels ("Rust SIMD", "Git Aware").
4) highlight_phrase MUST be an exact 1-3 word substring inside that beat's display_text."""

    compact_facts = {
        "repo": facts.repo_name,
        "tagline": facts.tagline[:140],
        "stars": facts.stars_display,
        "license": facts.license,
        "lang": facts.primary_language,
        "cli_commands": facts.cli_commands[:10],
        "benchmarks": [b[:100] for b in facts.benchmarks_and_numbers[:4]],
        "verified_numbers": _prioritized_numbers(facts),
        "features": [f[:90] for f in facts.key_features[:5]],
    }
    schema = (
        '{"beats":['
        '{"id":1,"eyebrow":"01 / HOOK","shot_type":"kinetic_hook","camera_mode":"HERO_ISOMETRIC","accent_color":"#00F0FF",'
        '"display_text":"Stop wasting time waiting on slow recursive searches.","highlight_phrase":"recursive searches",'
        f'"command":"{facts.cli_commands[0] if facts.cli_commands else facts.binary_names[0]}","metric_label":"STARS","metric_value":"{facts.stars_display or facts.primary_language}","subtitle":"Fast CLI"}},'
        '{"id":2,"eyebrow":"02 / FLOW","shot_type":"flow_diagram","camera_mode":"SCREEN_FOCUS","accent_color":"#10B981",'
        '"display_text":"It scans huge codebases in parallel while automatically skipping every file matched by your ignore rules.",'
        f'"highlight_phrase":"skipping every file","command":"{facts.cli_commands[1] if len(facts.cli_commands) > 1 else facts.binary_names[0]}","metric_label":"ENGINE","metric_value":"{facts.primary_language}","subtitle":"Feature active"}}'
        ']}'
    )
    feedback = ""
    if prior_violations:
        feedback = "\nFIX THESE EXACT ERRORS:\n- " + "\n- ".join(prior_violations[:6])

    usr_prompt = f"FACTS:{json.dumps(compact_facts, separators=(',', ':'))}\nSCHEMA (output 6-7 full beats totaling 78-92 words):{schema}{feedback}"
    return sys_prompt, usr_prompt


def _build_screen_prompts(
    facts: RepoFacts,
    storyboard_beats: list[dict[str, Any]],
    prior_violations: list[str],
) -> tuple[str, str]:
    sys_prompt = """Populate terminal screen lines and bottom notifications for each beat (JSON only).
RULES:
1) Keep id 1..6 matching the storyboard.
2) Per beat provide: notification {title (<=32 chars), body (<=64 chars)}, and lines (array of 3-4 objects {label, detail, tone in [cyan,emerald,amber,rose,slate]}).
3) For Beat 2 (flow_diagram), set lines[0] label="INPUT", lines[1] label="PIPE", lines[2] label="OUTPUT", lines[3] label="STREAM".
4) ZERO INVENTIONS: Every number in detail or notification.body MUST exist verbatim in verified_numbers — NEVER write '100', '100%', or unverified counts unless exact token is in verified_numbers! Use text labels otherwise."""

    slim_beats = [
        {
            "id": b.get("id"),
            "shot_type": b.get("shot_type"),
            "command": b.get("command"),
            "topic": b.get("eyebrow"),
            "summary": b.get("display_text"),
        }
        for b in storyboard_beats
    ]
    compact_facts = {
        "repo": facts.repo_name,
        "lang": facts.primary_language,
        "license": facts.license,
        "verified_numbers": _prioritized_numbers(facts),
        "features": [f[:85] for f in facts.key_features[:5]],
    }
    schema = (
        '{"screens":[{"id":1,"mode":"terminal_remotes","notification":{"title":"...","body":"..."},'
        '"lines":[{"label":"MODE","detail":"<=48 chars","tone":"cyan"},'
        '{"label":"CORE","detail":"<=48 chars","tone":"emerald"},'
        '{"label":"OUT","detail":"<=48 chars","tone":"amber"}]}]}'
    )
    feedback = ""
    if prior_violations:
        feedback = "\nFIX ERRORS:\n- " + "\n- ".join(prior_violations[:5])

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

        shot_type = str(rb.get("shot_type") or "laptop_3d")
        if shot_type not in VALID_SHOTS:
            shot_type = "laptop_3d"

        camera_mode = str(rb.get("camera_mode") or "HERO_ISOMETRIC")
        if camera_mode not in VALID_CAMERAS:
            camera_mode = "HERO_ISOMETRIC"

        accent = str(rb.get("accent_color") or DEFAULT_ACCENTS[(idx - 1) % len(DEFAULT_ACCENTS)])
        if not re.match(r"^#[0-9a-fA-F]{6}$", accent) or (
            idx > 1 and accent.upper() == beats[-1].accent_color.upper()
        ):
            accent = DEFAULT_ACCENTS[(idx - 1) % len(DEFAULT_ACCENTS)]

        scr_mode = str(scr_extra.get("mode") or rb.get("mode") or "terminal_remotes")
        if shot_type == "flow_diagram":
            scr_mode = "cloud_transfer"
        elif scr_mode not in VALID_SCREEN_MODES:
            scr_mode = "terminal_remotes"

        raw_lines = scr_extra.get("lines") if isinstance(scr_extra.get("lines"), list) else []
        lines: list[ScreenLineSpec] = []
        for l_idx, rl in enumerate(raw_lines[:4]):
            if isinstance(rl, dict):
                tone = str(rl.get("tone") or "cyan")
                if tone not in VALID_TONES:
                    tone = "cyan"
                lines.append(
                    ScreenLineSpec(
                        label=str(rl.get("label") or f"KEY{l_idx+1}")[:48],
                        detail=_clip_words(str(rl.get("detail") or facts.tagline), 64),
                        tone=tone,  # type: ignore[arg-type]
                    )
                )
        fallback_details = [
            *(facts.key_features or []),
            f"{facts.primary_language} binary • {facts.license}",
            facts.tagline,
        ]
        fallback_tones = ["emerald", "amber", "slate"]
        while len(lines) < 3:
            fb_idx = len(lines)
            fb_text = fallback_details[fb_idx % len(fallback_details)]
            lines.append(
                ScreenLineSpec(
                    label=f"FEAT {fb_idx + 1}",
                    detail=_clip_words(fb_text, 64),
                    tone=fallback_tones[fb_idx % len(fallback_tones)],  # type: ignore[arg-type]
                )
            )

        raw_notif = scr_extra.get("notification")
        notif = NotificationSpec(
            title=str(raw_notif.get("title") if isinstance(raw_notif, dict) else facts.repo_name)[:48],
            body=str(raw_notif.get("body") if isinstance(raw_notif, dict) else facts.tagline)[:72],
        )

        screen = ScreenSpec(
            window_title=f"{facts.repo_name} — zsh"[:64],
            mode=scr_mode,  # type: ignore[arg-type]
            command=str(rb.get("command") or fallback_cmd)[:96],
            prompt="~ ❯",
            subtitle=str(rb.get("subtitle") or facts.tagline)[:96],
            metric_label=str(rb.get("metric_label") or facts.primary_language.upper())[:48],
            metric_value=str(rb.get("metric_value") or facts.stars_display or facts.license)[:48],
            progress_pct=94.0 if shot_type == "flow_diagram" else 100.0,
            lines=lines,
        )

        beats.append(
            BeatPlan(
                id=idx,
                eyebrow=str(rb.get("eyebrow") or f"0{idx} / FEATURE")[:40],
                shot_type=shot_type,  # type: ignore[arg-type]
                display_text=display_text,
                spoken_text=normalize_for_tts(display_text),
                highlight_phrase=highlight or facts.repo_name,
                camera_mode=camera_mode,  # type: ignore[arg-type]
                accent_color=accent,
                notification=notif,
                screen=screen,
            )
        )

    return ScriptPlan(
        topic=f"{facts.repo_name} ({facts.primary_language})",
        product_name=facts.repo_name,
        beats=beats,
    )


def generate_grounded_script_plan(
    facts: RepoFacts,
    cache_dir: Optional[Path] = None,
    use_cache: bool = True,
    max_retries: int = 3,
) -> tuple[ScriptPlan, str]:
    """Generate a critic-verified ScriptPlan from RepoFacts via Gemini, Groq, or Ollama."""
    default_cache = Path(__file__).resolve().parents[1] / ".cache"
    cache = StageCache(cache_dir or default_cache, enabled=use_cache)
    cache_key = sha256_json(
        {
            "facts_sha256": facts.facts_sha256,
            "spec": DIRECTOR_SPEC_VERSION,
        }
    )
    if cache.has_files("script", cache_key, ["script_plan.json", "meta.json"]):
        cached_plan = ScriptPlan.model_validate(cache.load_json("script", cache_key, "script_plan.json"))
        critic = evaluate_script_plan(cached_plan, facts)
        if critic.passed:
            meta = cache.load_json("script", cache_key, "meta.json")
            return cached_plan, str(meta.get("provider", "cached"))

    gemini_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    groq_key = os.environ.get("GROQ_API_KEY")
    explicit_ollama = os.environ.get("OLLAMA_HOST")

    def _run_attempts(
        invoke_fn: Callable[[str, str], str],
        provider_label: str,
    ) -> ScriptPlan:
        violations: list[str] = []
        storyboard: Optional[dict[str, Any]] = None

        for attempt in range(1, max_retries + 2):
            t0 = time.time()
            print(f"    -> [{provider_label}] Director attempt {attempt}/{max_retries + 1}...", flush=True)
            try:
                # Re-run storyboard if none exists yet or previous failure had Beat-level / word / command issues
                need_storyboard = storyboard is None or any(
                    k in v
                    for v in violations
                    for k in (
                        "Total display_text word budget",
                        "Beat 1",
                        "highlight_phrase",
                        "unknown binary",
                        "ungrounded CLI flag",
                        "shot_type",
                        "camera_mode",
                        "command",
                        "metric_value",
                        "subtitle",
                        "display_text",
                    )
                )
                if need_storyboard:
                    sb_sys, sb_usr = _build_storyboard_prompts(facts, violations)
                    storyboard = _extract_json_object(invoke_fn(sb_sys, sb_usr))
                    raw_beats = storyboard.get("beats", []) if isinstance(storyboard, dict) else []
                    sb_counts = [
                        len(str(rb.get("display_text") or "").split())
                        for rb in raw_beats[:7]
                        if isinstance(rb, dict)
                    ]
                    sb_total = sum(sb_counts)
                    if not (5 <= len(sb_counts) <= 7) or not (75 <= sb_total <= 100):
                        per_b = ", ".join(f"Beat {i+1}={w}w" for i, w in enumerate(sb_counts))
                        violations = [
                            f"Storyboard display_text word budget must be 75..100 words, got {sb_total}w ([{per_b}]). Expand Beats 2..{len(sb_counts)} to 14-16 words each!"
                        ]
                        storyboard = None
                        print(
                            f"⚠️  [Director Critic] Attempt {attempt}/{max_retries + 1} fast-rejected storyboard in {time.time() - t0:.1f}s: {violations[0]}",
                            flush=True,
                        )
                        continue

                raw_beats = storyboard.get("beats", []) if isinstance(storyboard, dict) else []
                sc_sys, sc_usr = _build_screen_prompts(facts, raw_beats, violations)
                screens_obj = _extract_json_object(invoke_fn(sc_sys, sc_usr))

                plan = _assemble_script_plan(facts, storyboard, screens_obj)
            except (json.JSONDecodeError, ValueError, ValidationError, httpx.HTTPError) as exc:
                violations = [f"Attempt {attempt} produced invalid JSON/schema ({time.time() - t0:.1f}s): {exc}"]
                storyboard = None
                print(f"⚠️  [Director] {violations[0]}", flush=True)
                continue

            critic = evaluate_script_plan(plan, facts)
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
        return _run_attempts(lambda s, u: _call_gemini(gemini_key, s, u), provider), provider

    if groq_key:
        provider = f"groq:{os.environ.get('GROQ_MODEL', 'llama-3.3-70b-versatile')}"
        return _run_attempts(lambda s, u: _call_groq(groq_key, s, u), provider), provider

    with _ephemeral_ollama_server(explicit_ollama) as active_ollama_url:
        model_name = _pick_ollama_model(active_ollama_url)
        provider = f"ollama:{model_name}"
        return (
            _run_attempts(lambda s, u: _call_ollama(active_ollama_url, model_name, s, u), provider),
            provider,
        )
