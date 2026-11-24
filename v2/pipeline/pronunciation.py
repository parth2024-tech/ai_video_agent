"""Tech acronym & brand pronunciation normalizer for Kokoro-82M TTS."""

from __future__ import annotations

import re

_PRONUNCIATION_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bRCLONE\b"), "R-clone"),
    (re.compile(r"\bRclone\b"), "R-clone"),
    (re.compile(r"\brclone\b"), "R-clone"),
    (re.compile(r"\bXSalsa20\b"), "X-Salsa 20"),
    (re.compile(r"\bPoly1305\b"), "Poly 13-05"),
    (re.compile(r"\bNaCl\b"), "Nackle"),
    (re.compile(r"\bAES-256-GCM\b"), "A-E-S 256 G-C-M"),
    (re.compile(r"\bAES-256\b"), "A-E-S 256"),
    (re.compile(r"\bMD5\b"), "M-D-5"),
    (re.compile(r"\bCLI\b"), "C-L-I"),
    (re.compile(r"\bAWS\b"), "A-W-S"),
    (re.compile(r"\bS3\b"), "S-3"),
    (re.compile(r"\bSSD\b"), "S-S-D"),
]


def normalize_for_tts(display_text: str) -> str:
    """Convert on-screen tech tokens into natural spoken phonetics without changing display_text."""
    spoken = display_text
    for pattern, replacement in _PRONUNCIATION_RULES:
        spoken = pattern.sub(replacement, spoken)
    return spoken
