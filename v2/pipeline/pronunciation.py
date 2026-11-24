"""Tech acronym & brand pronunciation normalizer for Kokoro-82M TTS."""

from __future__ import annotations

import re

_PRONUNCIATION_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bRCLONE\b"), "R-clone"),
    (re.compile(r"\bRclone\b"), "R-clone"),
    (re.compile(r"\brclone\b"), "R-clone"),
    (re.compile(r"\bripgrep\b", re.IGNORECASE), "rip-grep"),
    (re.compile(r"\bXSalsa20\b"), "X-Salsa 20"),
    (re.compile(r"\bPoly1305\b"), "Poly 13-05"),
    (re.compile(r"\bNaCl\b"), "Nackle"),
    (re.compile(r"\bAES-256-GCM\b"), "A-E-S 256 G-C-M"),
    (re.compile(r"\bAES-256\b"), "A-E-S 256"),
    (re.compile(r"\bSHA-256\b"), "sha 256"),
    (re.compile(r"\bSHA-1\b"), "sha 1"),
    (re.compile(r"\bMD5\b"), "M-D-5"),
    (re.compile(r"\bUTF-8\b"), "U-T-F 8"),
    (re.compile(r"\bPCRE2\b"), "P-C-R-E 2"),
    (re.compile(r"\bSIMD\b"), "S-I-M-D"),
    (re.compile(r"\bCLI\b"), "C-L-I"),
    (re.compile(r"\bAPI\b"), "A-P-I"),
    (re.compile(r"\bURL\b"), "U-R-L"),
    (re.compile(r"\bSSH\b"), "S-S-H"),
    (re.compile(r"\bHTTPS\b"), "H-T-T-P-S"),
    (re.compile(r"\bHTTP\b"), "H-T-T-P"),
    (re.compile(r"\bCPU\b"), "C-P-U"),
    (re.compile(r"\bGPU\b"), "G-P-U"),
    (re.compile(r"\bAWS\b"), "A-W-S"),
    (re.compile(r"\bS3\b"), "S-3"),
    (re.compile(r"\bSSD\b"), "S-S-D"),
    (re.compile(r"\bVCS\b"), "V-C-S"),
    (re.compile(r"\bTTY\b"), "T-T-Y"),
    (re.compile(r"\bMIT\b"), "M-I-T"),
    (re.compile(r"\bANSI\b"), "ann-see"),
    (re.compile(r"\bTOML\b"), "tom-ul"),
    (re.compile(r"\bYAML\b"), "yamm-ul"),
    (re.compile(r"\bJSON\b"), "jay-son"),
    (re.compile(r"\bGUI\b"), "gooey"),
    (re.compile(r"\bSTDOUT\b"), "standard out"),
    (re.compile(r"\bSTDERR\b"), "standard error"),
]

# Known uppercase words that TTS already pronounces naturally as words
_NATURAL_UPPERCASE_WORDS = {"OK", "VS", "IS", "IN", "ON", "AT", "TO", "BY", "OR", "NO", "GO", "RUST", "GIT", "BAT", "CAT", "MAC", "ZIP"}


def normalize_for_tts(display_text: str) -> str:
    """Convert on-screen tech tokens into natural spoken phonetics without changing display_text."""
    spoken = display_text
    for pattern, replacement in _PRONUNCIATION_RULES:
        spoken = pattern.sub(replacement, spoken)

    # Hyphenate remaining 2..5 letter uppercase acronyms (e.g. XDG -> X-D-G),
    # and lowercase 6+ letter uppercase words (e.g. SUSPEND -> suspend) so TTS reads them smoothly.
    def _normalize_remaining_upper(match: re.Match[str]) -> str:
        tok = match.group(0)
        if tok in _NATURAL_UPPERCASE_WORDS:
            return tok
        if len(tok) >= 6:
            return tok.lower()
        return "-".join(tok)

    spoken = re.sub(r"(?<![A-Za-z0-9-])([A-Z]{2,})(?![A-Za-z0-9-])", _normalize_remaining_upper, spoken)
    return spoken


def find_unnormalized_acronyms(display_text: str, spoken_text: str) -> list[str]:
    """Return any uppercase tech acronyms present verbatim in spoken_text that should be normalized."""
    flagged: list[str] = []
    for match in re.finditer(r"(?<![A-Za-z0-9-])([A-Z]{2,}[0-9]*)(?![A-Za-z0-9-])", display_text):
        tok = match.group(1)
        if tok in _NATURAL_UPPERCASE_WORDS:
            continue
        if re.search(rf"(?<![A-Za-z0-9-]){re.escape(tok)}(?![A-Za-z0-9-])", spoken_text):
            flagged.append(tok)
    return flagged
