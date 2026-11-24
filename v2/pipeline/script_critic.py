"""Deterministic Fact, Grounding & Retention Critic for generated VideoTimelineV2 scripts."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from pydantic import ValidationError

from v2.pipeline.pronunciation import find_unnormalized_acronyms
from v2.pipeline.repo_ingestor import RepoFacts
from v2.pipeline.script_planner import ScriptPlan

BOILERPLATE_INTRO_RE = re.compile(
    r"(?i)(?:^\s*(?:meet|introducing|welcome\s+to|discover)\b|\bis\s+an\s+open[- ]source\b)"
)
COMMAND_FLAG_RE = re.compile(r"(?<!\w)(--?[A-Za-z][A-Za-z0-9-]*)")
NUMERIC_CLAIM_RE = re.compile(
    r"\b(\d[\d,]*(?:\.\d+)?)\s*(ms|s|sec|seconds|MB/s|GB/s|KB/s|MB|GB|KB|TB|x|%|k|K|\+|files|lines|themes|languages|stars)?\b"
)


@dataclass
class CriticResult:
    passed: bool
    total_words: int
    beat1_words: int
    violations: list[str] = field(default_factory=list)


def _extract_flags(command: str) -> list[str]:
    return COMMAND_FLAG_RE.findall(command)


def _command_corpus(facts: RepoFacts) -> str:
    return "\n".join(facts.cli_commands + [facts.readme_excerpt]).lower()


def _number_is_grounded(raw_num: str, unit: str, facts: RepoFacts) -> bool:
    num_clean = raw_num.replace(",", "")
    # Small structural integers without units (0, 1) are allowed in prose ("1 command", "exit 0")
    if not unit and num_clean in {"0", "1"}:
        return True

    verified = {v.lower().replace(",", "") for v in facts.verified_numbers}
    token_full = f"{num_clean}{unit}".lower()
    if token_full in verified or num_clean in verified:
        return True
    if f"{raw_num}{unit}".lower() in facts.readme_excerpt.lower():
        return True
    if unit and f"{num_clean} {unit}".lower() in facts.readme_excerpt.lower():
        return True
    return False


def evaluate_script_plan(plan: ScriptPlan, facts: RepoFacts) -> CriticResult:
    """Validate schema, strict repo grounding, WPM word budget, hook discipline, and pronunciation."""
    violations: list[str] = []

    try:
        ScriptPlan.model_validate(plan.model_dump())
    except ValidationError as exc:
        violations.append(f"Schema validation failed: {exc}")
        return CriticResult(passed=False, total_words=0, beat1_words=0, violations=violations)

    beats = plan.beats
    if not (5 <= len(beats) <= 7):
        violations.append(f"Beat count must be 5..7, got {len(beats)}.")

    expected_ids = list(range(1, len(beats) + 1))
    if [b.id for b in beats] != expected_ids:
        violations.append(f"Beat IDs must be sequential {expected_ids}, got {[b.id for b in beats]}.")

    total_words = sum(len(b.display_text.split()) for b in beats)
    if not (75 <= total_words <= 100):
        violations.append(
            f"Total display_text word budget must be 75..100 words (~165-185 WPM), got {total_words} words."
        )

    beat1_words = len(beats[0].display_text.split()) if beats else 0
    if beats:
        if beat1_words > 11:
            violations.append(
                f"Beat 1 hook must be <= 11 words, got {beat1_words} words ('{beats[0].display_text}')."
            )
        if BOILERPLATE_INTRO_RE.search(beats[0].display_text):
            violations.append(
                f"Beat 1 uses banned boilerplate intro phrasing: '{beats[0].display_text}'."
            )

    shot_types = {b.shot_type for b in beats}
    if len(shot_types) < 2:
        violations.append(
            f"Need >= 2 distinct shot_types across beats to avoid slide monotony, got {sorted(shot_types)}."
        )
    if "laptop_3d" not in shot_types:
        violations.append("At least 1 beat must use 'laptop_3d'.")

    cam_modes_3d = {b.camera_mode for b in beats if b.shot_type == "laptop_3d"}
    if sum(1 for b in beats if b.shot_type == "laptop_3d") >= 2 and len(cam_modes_3d) < 2:
        violations.append(
            f"laptop_3d beats must vary camera_mode (>= 2 distinct modes), got {sorted(cam_modes_3d)}."
        )

    cmd_corpus = _command_corpus(facts)
    allowed_bins = {b.lower() for b in facts.binary_names}
    installer_bins = {"cargo", "brew", "apt", "pip", "npm", "npx", "curl", "git", "go"}

    for b in beats:
        if b.highlight_phrase.lower() not in b.display_text.lower():
            violations.append(
                f"Beat {b.id}: highlight_phrase '{b.highlight_phrase}' is not a substring of display_text."
            )

        # CLI grounding
        cmd = b.screen.command.strip()
        if not cmd:
            violations.append(f"Beat {b.id}: screen.command cannot be empty.")
        else:
            first_tok = cmd.split()[0].lower()
            cmd_norm = re.sub(r"\s+", " ", cmd).lower()
            verbatim_cmd = any(
                cmd_norm == re.sub(r"\s+", " ", c).lower() or cmd_norm in re.sub(r"\s+", " ", c).lower()
                for c in facts.cli_commands
            )
            if not verbatim_cmd:
                if first_tok not in allowed_bins:
                    if first_tok in installer_bins:
                        if first_tok not in cmd_corpus and not any(bn in cmd.lower() for bn in allowed_bins):
                            violations.append(
                                f"Beat {b.id}: command '{cmd}' references binary/tool outside repo_facts binary_names {facts.binary_names}."
                            )
                    else:
                        violations.append(
                            f"Beat {b.id}: unknown binary '{first_tok}' in command '{cmd}' (expected {facts.binary_names})."
                        )
                for flag in _extract_flags(cmd):
                    if flag.lower() not in cmd_corpus:
                        violations.append(
                            f"Beat {b.id}: ungrounded CLI flag '{flag}' in '{cmd}' not present in README/cli_commands."
                        )

        # Numeric benchmark & spec grounding across copy + screen UI + notification
        texts_to_check = [
            ("display_text", b.display_text),
            ("metric_value", b.screen.metric_value or ""),
            ("subtitle", b.screen.subtitle or ""),
            ("notification.title", b.notification.title if b.notification else ""),
            ("notification.body", b.notification.body if b.notification else ""),
        ]
        for idx, line in enumerate(b.screen.lines):
            texts_to_check.append((f"screen.lines[{idx}].detail", line.detail))

        for field_name, text in texts_to_check:
            if not text:
                continue
            for m in NUMERIC_CLAIM_RE.finditer(text):
                raw_num = m.group(1)
                unit = m.group(2) or ""
                if not _number_is_grounded(raw_num, unit, facts):
                    violations.append(
                        f"Beat {b.id} ({field_name}): ungrounded number/claim '{m.group(0)}' not found in repo_facts.json."
                    )

        # Pronunciation normalization check
        unnorm = find_unnormalized_acronyms(b.display_text, b.spoken_text)
        if unnorm:
            violations.append(
                f"Beat {b.id}: unnormalized acronyms in spoken_text {unnorm}; run normalize_for_tts()."
            )

    return CriticResult(
        passed=len(violations) == 0,
        total_words=total_words,
        beat1_words=beat1_words,
        violations=violations,
    )
