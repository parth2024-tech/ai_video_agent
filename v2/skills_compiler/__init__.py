"""Phase 1 Tutorial Deconstructor & Neuro-Symbolic Editing Skill Compiler."""

__all__ = [
    "AudioCue",
    "EditingSkill",
    "KeyframeTransform",
    "slice_reference_clip",
    "validate_and_finalize_skill",
]


def __getattr__(name: str):
    if name in __all__:
        from v2.skills_compiler import skill_schema

        return getattr(skill_schema, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
