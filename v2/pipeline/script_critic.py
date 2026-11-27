"""Deterministic Fact, Grounding, Retention & Anti-Slop Critic for VideoTimelineV2 scripts."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Optional

from pydantic import ValidationError

from v2.pipeline.pronunciation import find_unnormalized_acronyms
from v2.pipeline.repo_ingestor import RepoFacts
from v2.pipeline.script_planner import ScriptPlan
from v2.skills_compiler.skill_retriever import load_compiled_skills, skill_duration_ms
from v2.skills_compiler.skill_schema import EditingSkill
from v2.skills_compiler.style_schema import VideoStyleProfile, relative_luminance

STACK_WORD_RE = re.compile(
    r"\b(?:typescript|javascript|react|next\.?js|python|node(?:\.js)?)\b",
    re.IGNORECASE,
)
BANNED_DEV_LABELS = {"MODE", "CORE", "OUT", "ACTION", "CMD", "TRACK", "BENEFIT", "PROOF"}
HERO_METRIC_VALUE_RE = re.compile(r"(?:\d|vs\b|/|%|\+|zero\b|instant\b|free\b|emi\b|tax\b|750)", re.IGNORECASE)
DEV_CLI_DETAIL_RE = re.compile(
    r"^(?:npm|pnpm|yarn|bun|npx|cargo|pip)\s+(?:run|install|start|build|dev|test)\b",
    re.IGNORECASE,
)
BRIGHT_ARCHETYPE_IDS = {
    "editorial_kinetic",
    "mobile_glass_frame",
    "neo_brutalist_pop",
    "bento_data_motion",
}


def _word_trigrams(text: str) -> set[tuple[str, str, str]]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    if len(words) < 3:
        return set()
    return {(words[i], words[i + 1], words[i + 2]) for i in range(len(words) - 2)}


def _trigram_jaccard(text_a: str, text_b: str) -> float:
    a = _word_trigrams(text_a)
    b = _word_trigrams(text_b)
    if not a or not b:
        return 0.0
    union = a | b
    return len(a & b) / len(union) if union else 0.0

BOILERPLATE_INTRO_RE = re.compile(
    r"(?i)(?:^\s*(?:meet|introducing|welcome\s+to|discover)\b|\bis\s+an\s+open[- ]source\b)"
)
ACADEMIC_SLOP_RE = re.compile(
    r"(?i)\b(?:demonstrates superior performance|superior performance|seamless integration|comprehensive (?:suite|solution)|delve into|harness the power|unleash|revolutionize|game[- ]changer|cutting[- ]edge)\b"
)
CTA_RE = re.compile(
    r"(?i)\b(?:try|run|install|star|comment|save|grab|check out|clone|cargo|brew|npm|pip|today|now)\b"
)
COMMAND_FLAG_RE = re.compile(r"(?<!\w)(--?[A-Za-z][A-Za-z0-9-]*)")
NUMERIC_CLAIM_RE = re.compile(
    r"\b(\d[\d,]*(?:\.\d+)?)\s*(ms|s|sec|seconds|MB/s|GB/s|KB/s|MB|GB|KB|TB|x|%|k|K|\+|files|lines|themes|languages|stars)?\b"
)
BANNED_PLACEHOLDERS = (
    "flow diagram",
    "input -> pipe",
    "input → pipe",
    "hero shot",
    "hero isometric",
    "screen focus",
    "keyboard macro",
    "wide desk",
    "grounded detail",
    "grounded summary",
    "feature active",
    "pipe active",
    "short title",
)
STOPWORDS = {
    "this", "that", "with", "from", "your", "into", "over", "than", "then",
    "they", "them", "have", "when", "what", "which", "while", "where", "very",
    "more", "most", "just", "only", "also", "across", "every", "each", "both",
    "make", "makes", "made", "fast", "faster", "clean", "cleanly", "code", "tool",
}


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
    if not unit and num_clean in {"0", "1"}:
        return True

    verified = {v.lower().replace(",", "") for v in facts.verified_numbers}
    excerpt_low = facts.readme_excerpt.lower()
    bench_low = " ".join(facts.benchmarks_and_numbers).lower()
    unit_low = unit.lower()

    if unit_low in {"s", "sec", "seconds"}:
        if (
            f"{num_clean}s" in verified
            or f"{num_clean} s" in excerpt_low
            or f"{num_clean} sec" in excerpt_low
            or f"{num_clean} seconds" in excerpt_low
            or f"{num_clean}s" in bench_low
        ):
            return True
        return False

    if unit_low in {"x", "ms", "mb/s", "gb/s", "kb/s", "mb", "gb", "kb", "tb", "%", "k"}:
        token_full = f"{num_clean}{unit_low}"
        return (
            token_full in verified
            or token_full in excerpt_low
            or token_full in bench_low
            or f"{num_clean} {unit_low}" in excerpt_low
        )

    token_full = f"{num_clean}{unit_low}"
    return (
        token_full in verified
        or num_clean in verified
        or f"{raw_num}{unit}".lower() in excerpt_low
    )


def _content_tokens(text: str, repo_name: str) -> set[str]:
    repo_l = repo_name.lower()
    tokens: set[str] = set()
    for raw in re.findall(r"[A-Za-z0-9_.-]{4,}", text.lower()):
        cleaned = raw.strip(".,!?;:'\"()-")
        if len(cleaned) < 4 or cleaned in STOPWORDS or cleaned == repo_l:
            continue
        tokens.add(cleaned)
    return tokens


GENERIC_FEATURE_BOILERPLATE = STOPWORDS | {
    "for", "and", "the", "are", "but", "not", "you", "all", "can", "out", "use",
    "new", "now", "one", "two", "get", "has", "how", "its", "may", "way", "who",
    "via", "see", "run", "dev", "npm", "npx", "pip", "cargo", "brew", "install",
    "app", "apps", "web", "browser", "server", "client", "build", "builds",
    "building", "compiles", "compile", "compiler", "restarting", "test", "tests",
    "testing", "feature", "features", "framework", "stack", "developer",
    "developers", "workflow", "workflows", "module", "modules", "project",
    "projects", "system", "simple", "modern", "built", "using", "based",
    "written", "type", "types", "language", "local", "open", "source", "hub",
    "daily", "step", "instant", "instantly", "smoothly", "easily", "runs",
    "finish", "waiting", "without", "automatically", "structured", "output",
    "first", "today", "young", "adults", "here", "tool", "tools", "command",
}


def _extract_feature_tokens(facts: RepoFacts) -> set[str]:
    """Extract concrete product/domain tokens from RepoFacts (excluding language & dev-cliche filler)."""
    ban = GENERIC_FEATURE_BOILERPLATE | {facts.primary_language.lower(), facts.repo_name.lower()}
    corpus = " ".join([facts.tagline] + facts.key_features + facts.benchmarks_and_numbers).lower()
    tokens: set[str] = set()
    for raw in re.findall(r"[a-z0-9][a-z0-9_+.-]{1,}", corpus):
        cleaned = raw.strip(".,!?;:'\"()-")
        if len(cleaned) < 3 or cleaned in ban or cleaned.isdigit():
            continue
        tokens.add(cleaned)
    for cmd in facts.cli_commands:
        for flag in _extract_flags(cmd):
            tokens.add(flag.lower())
    return tokens


def _text_matches_feature_tokens(text: str, feature_tokens: set[str]) -> bool:
    if not feature_tokens:
        return True
    low = text.lower()
    words = {
        raw.strip(".,!?;:'\"()")
        for raw in re.findall(r"(?:--?[a-z0-9-]+|[a-z0-9][a-z0-9_+.-]{1,})", low)
    }
    words = {w for w in words if len(w) >= 3}
    for w in words:
        if w in feature_tokens or w.rstrip("s") in feature_tokens or f"{w}s" in feature_tokens:
            return True
    return any(ft in low for ft in feature_tokens if len(ft) >= 6 or ft.startswith("-"))


def prioritize_feature_tokens(feature_tokens: set[str], limit: int = 8) -> list[str]:
    """Order crisp domain nouns (3..7 chars) cleanly before verbose adjectives/gerunds."""
    return sorted(
        feature_tokens,
        key=lambda t: (
            any(ch.isdigit() for ch in t) or t.startswith("-"),
            t.endswith("ing") or len(t) > 7,
            len(t),
            t,
        ),
    )[:limit]


def evaluate_script_plan(
    plan: ScriptPlan,
    facts: RepoFacts,
    skills: Optional[dict[str, EditingSkill]] = None,
    beat_durations_ms: Optional[dict[int, int]] = None,
    style: Optional[VideoStyleProfile] = None,
) -> CriticResult:
    """Validate schema, strict repo grounding, WPM word budget, anti-slop, skill restraint, and alignment."""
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
        last_beat = beats[-1]
        cta_blob = " ".join(
            [
                last_beat.display_text,
                last_beat.notification.title if last_beat.notification else "",
                last_beat.notification.body if last_beat.notification else "",
                last_beat.screen.command,
            ]
        )
        if not CTA_RE.search(cta_blob):
            violations.append(
                f"Final Beat {last_beat.id} must include a clear closing CTA (star/try/install/comment/run)."
            )

    shot_types = {b.shot_type for b in beats}
    if len(shot_types) < 2:
        violations.append(
            f"Need >= 2 distinct shot_types across beats to avoid slide monotony, got {sorted(shot_types)}."
        )
    requires_laptop = style is None or style.style_id in ("dark_macbook_studio_v1", "dev_macbook_3d") or "laptop_3d" in style.preferred_shot_mix
    if requires_laptop and "laptop_3d" not in shot_types:
        violations.append("At least 1 beat must use 'laptop_3d'.")
    is_non_dev_style = style is not None and style.style_id not in ("dark_macbook_studio_v1", "dev_macbook_3d")
    if style is not None:
        bg_lum = relative_luminance(style.background_hex)
        if style.style_id in BRIGHT_ARCHETYPE_IDS and bg_lum < 0.72:
            violations.append(
                f"Theme luminance: '{style.style_id}' background {style.background_hex} has luminance {bg_lum:.2f} (< 0.72)."
            )
        if not is_non_dev_style and bg_lum > 0.18:
            violations.append(
                f"Theme luminance: '{style.style_id}' background {style.background_hex} has luminance {bg_lum:.2f} (> 0.18)."
            )
    if is_non_dev_style:
        for idx_s in range(len(beats) - 2):
            if beats[idx_s].shot_type == beats[idx_s + 1].shot_type == beats[idx_s + 2].shot_type:
                violations.append(
                    f"Anti-monotony: Beats {beats[idx_s].id}..{beats[idx_s + 2].id} repeat shot_type='{beats[idx_s].shot_type}' 3 times in a row."
                )
        if style is not None and style.preferred_shot_mix and style.preferred_shot_mix[0] == "kinetic_statement":
            if beats and beats[0].shot_type != "kinetic_statement":
                violations.append("Beat 1 must open on a full-bleed 'kinetic_statement' hook for visual contrast.")

    if len(beats) >= 5:
        opener_ids: dict[str, list[int]] = {}
        for b in beats:
            m_open = re.match(r"^\s*([A-Za-z0-9']+)", b.display_text)
            if m_open:
                w = m_open.group(1).lower()
                opener_ids.setdefault(w, []).append(b.id)
        for word_open, ids_open in opener_ids.items():
            if len(ids_open) > 2:
                violations.append(
                    f"Sentence opener repetition: '{word_open}' starts Beats {ids_open} (max 2 allowed; rewrite Beats {ids_open[1:]} with distinct hooks/verbs)."
                )

    stack_mentions = 0
    stack_hits: list[str] = []

    cam_modes_3d = {b.camera_mode for b in beats if b.shot_type == "laptop_3d"}
    if sum(1 for b in beats if b.shot_type == "laptop_3d") >= 2 and len(cam_modes_3d) < 2:
        violations.append(
            f"laptop_3d beats must vary camera_mode (>= 2 distinct modes), got {sorted(cam_modes_3d)}."
        )

    cmd_corpus = _command_corpus(facts)
    allowed_bins = {b.lower() for b in facts.binary_names}
    installer_bins = {"cargo", "brew", "apt", "pip", "npm", "npx", "curl", "git", "go"}

    row_detail_beat_presence: Counter[str] = Counter()
    notif_body_counts: Counter[str] = Counter()
    seen_line_signatures: dict[tuple[tuple[str, str], ...], int] = {}
    feature_tokens = _extract_feature_tokens(facts)

    for idx_beat, b in enumerate(beats):
        if 0 < idx_beat < (len(beats) - 1) and len(feature_tokens) >= 2:
            if not _text_matches_feature_tokens(b.display_text, feature_tokens):
                sample_feats = prioritize_feature_tokens(feature_tokens, 8)
                violations.append(
                    f"Beat {b.id} (feature_grounding): narration uses generic boilerplate instead of concrete repo features (cite at least one of {sample_feats})."
                )
        if b.highlight_phrase.lower() not in b.display_text.lower():
            violations.append(
                f"Beat {b.id}: highlight_phrase '{b.highlight_phrase}' is not a substring of display_text."
            )

        if ACADEMIC_SLOP_RE.search(b.display_text):
            violations.append(
                f"Beat {b.id}: contains stiff academic/AI-slop phrasing; use crisp spoken developer words."
            )

        if re.search(r"[\[\]\\|`]", b.display_text):
            violations.append(
                f"Beat {b.id}: display_text must be natural spoken prose without raw regex brackets, pipes, or backticks ('{b.display_text}')."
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

        # Explicit flags or companion pipes mentioned in Beat narration MUST appear in screen.command
        spoken_flags = re.findall(r"(?<!\w)(--[A-Za-z][A-Za-z0-9-]+|-[A-Za-z])\b", b.display_text)
        for sf in spoken_flags:
            if sf.lower() not in cmd.lower():
                violations.append(
                    f"Beat {b.id}: display_text cites flag '{sf}', so screen.command ('{cmd}') must include '{sf}'."
                )

        # Placeholder ban & bare badge/float check
        ui_strings = [
            ("eyebrow", b.eyebrow),
            ("metric_label", b.screen.metric_label or ""),
            ("metric_value", b.screen.metric_value or ""),
            ("subtitle", b.screen.subtitle or ""),
            ("notification.title", b.notification.title if b.notification else ""),
            ("notification.body", b.notification.body if b.notification else ""),
        ]
        for idx, line in enumerate(b.screen.lines):
            ui_strings.append((f"screen.lines[{idx}].label", line.label))
            ui_strings.append((f"screen.lines[{idx}].detail", line.detail))

        for fname, text in ui_strings:
            low = text.strip().lower()
            if not low:
                continue
            for ph in BANNED_PLACEHOLDERS:
                if ph in low:
                    violations.append(
                        f"Beat {b.id} ({fname}): leaked placeholder string '{ph}' in '{text}'."
                    )

        mv = (b.screen.metric_value or "").strip()
        if mv and (re.fullmatch(r"\d", mv) or re.fullmatch(r"\d+\.\d+", mv)):
            violations.append(
                f"Beat {b.id} (metric_value): bare numeric badge '{mv}' lacks unit/context label."
            )
        for idx, line in enumerate(b.screen.lines):
            d_clean = line.detail.strip()
            if re.fullmatch(r"\d", d_clean) or re.fullmatch(r"\d+\.\d+", d_clean):
                violations.append(
                    f"Beat {b.id} (screen.lines[{idx}].detail): uncontextualized bare number '{d_clean}'."
                )
            d_low = d_clean.lower()
            if d_low.startswith("cmd: ") or (
                facts.repo_name.lower() in d_low and d_low.endswith(" mode")
            ):
                violations.append(
                    f"Beat {b.id} (screen.lines[{idx}].detail): synthetic boilerplate row '{d_clean}'; write real CLI telemetry."
                )

        if b.notification and b.notification.body.strip():
            notif_body_counts[b.notification.body.strip().lower()] += 1

        if is_non_dev_style:
            if style is not None and "laptop_3d" not in style.preferred_shot_mix and b.shot_type == "laptop_3d":
                violations.append(
                    f"Beat {b.id}: shot_type 'laptop_3d' is banned for non-dev style '{style.style_id}'."
                )
            stack_fields = [
                ("display_text", b.display_text),
                ("subtitle", b.screen.subtitle or ""),
                *((f"lines[{idx_l}]", f"{l.label} {l.detail}") for idx_l, l in enumerate(b.screen.lines)),
                ("notification.title", b.notification.title if b.notification else ""),
                ("notification.body", b.notification.body if b.notification else ""),
            ]
            for fld_name, fld_val in stack_fields:
                matches = STACK_WORD_RE.findall(fld_val)
                if matches:
                    stack_mentions += len(matches)
                    for m_tok in matches:
                        stack_hits.append(f"Beat {b.id}.{fld_name}='{m_tok}'")
            if b.shot_type != "laptop_3d":
                for idx_l, line in enumerate(b.screen.lines):
                    lbl_up = line.label.strip().upper()
                    if lbl_up in BANNED_DEV_LABELS:
                        violations.append(
                            f"Beat {b.id} (screen.lines[{idx_l}].label): banned developer/slide tag '{line.label}' outside dev_macbook_3d."
                        )
                    if DEV_CLI_DETAIL_RE.match(line.detail.strip()) or DEV_CLI_DETAIL_RE.match(line.label.strip()):
                        violations.append(
                            f"Beat {b.id} (screen.lines[{idx_l}]): raw CLI install/run text '{line.detail}' belongs only in laptop_3d."
                        )
            if b.shot_type == "hero_metric":
                mv_str = (b.screen.metric_value or "").strip()
                if not mv_str or not re.search(r"(?:\d|vs\b|/|%|\+|zero\b|free\b|instant\b)", mv_str, re.IGNORECASE):
                    violations.append(
                        f"Beat {b.id} (hero_metric): metric_value '{mv_str}' must show a real figure, ratio, or comparison (e.g. '750+', 'Old vs New', '0% EMI'), not a bare generic noun."
                    )

        line_blob = " ".join(f"{l.label} {l.detail}" for l in b.screen.lines)
        if line_blob.strip():
            j_disp = _trigram_jaccard(line_blob, b.display_text)
            if j_disp > 0.30:
                violations.append(
                    f"Beat {b.id} (anti_duplication): screen.lines repeats >30% 3-grams from display_text ({j_disp:.2f}); show complementary visual telemetry instead."
                )
            if b.show_callout and b.notification:
                notif_blob = f"{b.notification.title} {b.notification.body}"
                j_notif = _trigram_jaccard(line_blob, notif_blob)
                if j_notif > 0.30:
                    violations.append(
                        f"Beat {b.id} (anti_duplication): screen.lines repeats >30% 3-grams from notification ({j_notif:.2f})."
                    )

        # Cross-beat row signature & detail repetition tracking
        sig = tuple((l.label.strip().lower(), l.detail.strip().lower()) for l in b.screen.lines)
        if sig in seen_line_signatures:
            violations.append(
                f"Beat {b.id}: shares identical screen.lines rows with Beat {seen_line_signatures[sig]}."
            )
        else:
            seen_line_signatures[sig] = b.id

        unique_details_in_beat = {
            l.detail.strip().lower()
            for l in b.screen.lines
            if len(l.detail.strip()) >= 3
        }
        for d in unique_details_in_beat:
            row_detail_beat_presence[d] += 1

        # Semantic token overlap between narration and command/UI
        narration_tokens = _content_tokens(b.display_text, facts.repo_name)
        if narration_tokens:
            ui_blob = " ".join(
                [
                    cmd,
                    b.screen.subtitle or "",
                    b.screen.metric_value or "",
                    b.notification.title if b.notification else "",
                    b.notification.body if b.notification else "",
                    *(l.label + " " + l.detail for l in b.screen.lines),
                ]
            ).lower()
            has_overlap = any(
                tok in ui_blob or (len(tok) >= 5 and tok[:4] in ui_blob)
                for tok in narration_tokens
            )
            if not has_overlap:
                violations.append(
                    f"Beat {b.id}: screen/notification shares zero key semantic tokens with display_text ({sorted(narration_tokens)[:5]})."
                )

        # Numeric benchmark & spec grounding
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

    for detail_val, beat_count in row_detail_beat_presence.items():
        if beat_count > 2:
            violations.append(
                f"Recycled terminal row detail '{detail_val}' repeats across {beat_count} beats (max 2 allowed)."
            )

    for body_val, body_count in notif_body_counts.items():
        if body_count > 2:
            violations.append(
                f"Recycled notification.body '{body_val}' repeats across {body_count} beats (max 2 allowed)."
            )

    if is_non_dev_style and stack_mentions > 1:
        hits_str = ", ".join(stack_hits[:6])
        violations.append(
            f"Stack-word spam: non-dev video mentions stack terms (TypeScript/React/Python/etc.) {stack_mentions} times [{hits_str}] (max 1 allowed)."
        )

    # Phase 3: Deterministic Learned Skill Existence, Cooldown, Restraint Budget & Duration Fit
    active_skills = [b.skill_id for b in beats if b.skill_id]
    if active_skills:
        loaded_skills = skills if skills is not None else load_compiled_skills()
        max_hero_beats = len(beats) // 2
        if len(active_skills) > max_hero_beats:
            violations.append(
                f"Skill restraint budget exceeded: {len(active_skills)}/{len(beats)} beats assign a skill_id (max {max_hero_beats} allowed)."
            )
        last_seen_idx: dict[str, int] = {}
        for idx, b in enumerate(beats):
            sid = b.skill_id
            if not sid:
                continue
            if sid not in loaded_skills:
                violations.append(
                    f"Beat {b.id}: unknown skill_id '{sid}' not found in compiled skills library."
                )
                continue
            if sid in last_seen_idx and (idx - last_seen_idx[sid]) <= 2:
                prev_bid = beats[last_seen_idx[sid]].id
                violations.append(
                    f"Beat {b.id}: skill_id '{sid}' violates cooldown (already used on Beat {prev_bid}; wait at least 2 intervening beats)."
                )
            last_seen_idx[sid] = idx
            required_ms = skill_duration_ms(loaded_skills[sid])
            est_ms = (
                beat_durations_ms[b.id]
                if beat_durations_ms and b.id in beat_durations_ms
                else max(1200, round((len(b.display_text.split()) / 170.0) * 60_000))
            )
            if required_ms > est_ms:
                violations.append(
                    f"Beat {b.id}: skill '{sid}' spans {required_ms}ms which exceeds beat duration (~{est_ms}ms)."
                )

    return CriticResult(
        passed=len(violations) == 0,
        total_words=total_words,
        beat1_words=beat1_words,
        violations=violations,
    )
