"""Skill Indexer & Retriever bridging Phase 1 compiled skills to the Phase 3 Director & Critic."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from v2.skills_compiler.skill_schema import EditingSkill

DEFAULT_SKILLS_DIR = Path(__file__).resolve().parents[1] / "skills"


def skill_duration_ms(skill: EditingSkill) -> int:
    """Return total active animation span (ms) across all parallel/delayed KeyframeTransforms."""
    if not skill.transforms:
        return 0
    return max(int(t.delay_ms + t.duration_ms) for t in skill.transforms)


def load_compiled_skills(skills_dir: Optional[Path] = None) -> dict[str, EditingSkill]:
    """Read and Pydantic-validate every skill directory under v2/skills/*/skill.json."""
    root = skills_dir or DEFAULT_SKILLS_DIR
    if not root.exists() or not root.is_dir():
        return {}

    registry: dict[str, EditingSkill] = {}
    for entry in sorted(root.iterdir(), key=lambda p: p.name):
        if not entry.is_dir():
            continue
        skill_path = entry / "skill.json"
        if not skill_path.is_file():
            continue
        skill = EditingSkill.model_validate_json(skill_path.read_text(encoding="utf-8"))
        registry[skill.skill_id] = skill
    return registry


def build_skill_prompt_cards(
    skills: Optional[dict[str, EditingSkill]] = None,
    skills_dir: Optional[Path] = None,
) -> list[dict[str, Any]]:
    """Convert compiled EditingSkills into compact prompt cards for the Director storyboard pass."""
    loaded = skills if skills is not None else load_compiled_skills(skills_dir)
    cards: list[dict[str, Any]] = []
    for skill_id, skill in loaded.items():
        cards.append(
            {
                "skill_id": skill_id,
                "category": skill.category,
                "narrative_intent": list(skill.narrative_intent[:3]),
                "trigger_condition": skill.trigger_condition,
                "anti_patterns": list(skill.anti_patterns[:2]),
                "duration_ms": skill_duration_ms(skill),
            }
        )
    return cards


def format_skills_for_director(
    skills: Optional[dict[str, EditingSkill]] = None,
    skills_dir: Optional[Path] = None,
) -> str:
    """Serialize skill prompt cards concisely for LLM injection (empty string if no skills exist)."""
    cards = build_skill_prompt_cards(skills=skills, skills_dir=skills_dir)
    if not cards:
        return "[]"
    return json.dumps(cards, separators=(",", ":"))
