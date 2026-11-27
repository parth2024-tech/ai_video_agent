"""Tech acronym, unit, CLI flag & dotfile pronunciation normalizer for Kokoro-82M TTS."""

from __future__ import annotations

import re

_PRONUNCIATION_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bRCLONE\b"), "R-clone"),
    (re.compile(r"\bRclone\b"), "R-clone"),
    (re.compile(r"\brclone\b"), "R-clone"),
    (re.compile(r"\bripgrep\b", re.IGNORECASE), "rip-grep"),
    (re.compile(r"\bpaisakit\b", re.IGNORECASE), "paisa kit"),
    (re.compile(r"\bCIBIL\b"), "sibil"),
    (re.compile(r"\bNIFTY\b"), "Nifty"),
    (re.compile(r"\bFINTECH\b", re.IGNORECASE), "fin-tech"),
    (re.compile(r"\bSEBI\b"), "seh-bee"),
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
    (re.compile(r"\bGDB\b"), "G-D-B"),
    (re.compile(r"\bELF\b"), "E-L-F"),
    (re.compile(r"\bSTDOUT\b"), "standard out"),
    (re.compile(r"\bSTDERR\b"), "standard error"),
]

# Known uppercase words that TTS already pronounces naturally as words
_NATURAL_UPPERCASE_WORDS = {
    "OK", "VS", "IS", "IN", "ON", "AT", "TO", "BY", "OR", "NO", "GO",
    "RUST", "GIT", "BAT", "CAT", "MAC", "ZIP", "JSON",
}

_DOTFILE_MAP = {
    "gitignore": "dot git ignore",
    "gitattributes": "dot git attributes",
    "dockerignore": "dot docker ignore",
    "npmignore": "dot N-P-M ignore",
    "eslintrc": "dot E-S lint R-C",
    "env": "dot E N V",
    "zshrc": "dot Z-S-H R-C",
    "bashrc": "dot bash R-C",
}

_UPPERCASE_LONG_FLAGS = {"json", "toml", "yaml", "xml", "csv", "html", "http", "url", "cpu", "cli"}


_NATURAL_CAMEL_TOKENS = {
    "NaCl",
    "SecretBox",
    "XSalsa20",
    "Poly1305",
    "TypeScript",
    "JavaScript",
    "YouTube",
    "GitHub",
    "macOS",
    "iOS",
    "LinkedIn",
    "DevTools",
    "WebGL",
}


def normalize_identifier_for_speech(text: str) -> str:
    """Split hyphenated/camelCase repo identifiers and strip -hub/-app/-repo suffixes for natural TTS."""
    protected_tokens: list[tuple[str, str]] = []

    def _stash(match: re.Match[str]) -> str:
        tok = f"\x01ID{len(protected_tokens)}\x01"
        protected_tokens.append((tok, match.group(0)))
        return tok

    # Preserve internal \x01PH...\x01 placeholders and known compound nouns (NaCl, SecretBox, TypeScript)
    cleaned = re.sub(r"\x01PH\d+\x01", _stash, text)
    if _NATURAL_CAMEL_TOKENS:
        pat = r"\b(?:" + "|".join(re.escape(w) for w in sorted(_NATURAL_CAMEL_TOKENS, key=len, reverse=True)) + r")\b"
        cleaned = re.sub(pat, _stash, cleaned)

    # Drop repo packaging suffixes like paisakit-hub -> paisakit, my-app -> my
    cleaned = re.sub(
        r"\b([A-Za-z0-9]{2,}(?:[-_][A-Za-z0-9]+)*)[-_](?:hub|app|repo|web|ui)\b",
        r"\1",
        cleaned,
        flags=re.IGNORECASE,
    )
    # Split camelCase boundaries (PaisaKit -> Paisa Kit) without touching all-caps acronyms
    cleaned = re.sub(r"(?<=[a-z])(?=[A-Z][a-z])", " ", cleaned)
    # Replace underscores & lowercase multi-word hyphens with spaces
    cleaned = re.sub(r"(?<=[A-Za-z0-9])_(?=[A-Za-z0-9])", " ", cleaned)
    cleaned = re.sub(r"(?<=[a-z]{2})-(?=[a-z]{2})", " ", cleaned)

    for tok, original in protected_tokens:
        cleaned = cleaned.replace(tok, original)
    return cleaned


def normalize_for_tts(display_text: str) -> str:
    """Convert metrics, CLI flags, dotfiles, and tech acronyms into clean spoken phonetics."""
    spoken = display_text
    protected: list[tuple[str, str]] = []

    def _protect(rendered: str) -> str:
        token = f"\x01PH{len(protected)}\x01"
        protected.append((token, rendered))
        return token

    # 1. Expand dotfiles (.gitignore -> dot git ignore, .env -> dot E N V)
    def _expand_dotfile(m: re.Match[str]) -> str:
        name = m.group(1)
        lower = name.lower()
        if lower in _DOTFILE_MAP:
            return _protect(_DOTFILE_MAP[lower])
        if len(name) <= 4:
            return _protect("dot " + " ".join(name.upper()))
        return _protect(f"dot {name}")

    spoken = re.sub(r"(?<![A-Za-z0-9_.])\.([A-Za-z][A-Za-z0-9_-]*)\b", _expand_dotfile, spoken)

    # 2. Expand long CLI flags (--json -> dash dash JSON, --fast-list -> dash dash fast list)
    def _expand_long_flag(m: re.Match[str]) -> str:
        parts = [p for p in m.group(1).split("-") if p]
        rendered_parts = [
            p.upper() if p.lower() in _UPPERCASE_LONG_FLAGS else p
            for p in parts
        ]
        return _protect("dash dash " + " ".join(rendered_parts))

    spoken = re.sub(r"(?<![A-Za-z0-9-])--([A-Za-z][A-Za-z0-9-]*)\b", _expand_long_flag, spoken)

    # 3. Expand short CLI flags (-n -w -> dash N and dash W; -n -> dash N; -uuu -> dash U U U)
    def _expand_short_flag_pair(m: re.Match[str]) -> str:
        return _protect(f"dash {m.group(1).upper()} and dash {m.group(2).upper()}")

    spoken = re.sub(
        r"(?<![A-Za-z0-9-])-([A-Za-z])\s+-([A-Za-z])(?![A-Za-z0-9-])",
        _expand_short_flag_pair,
        spoken,
    )

    def _expand_single_short_flag(m: re.Match[str]) -> str:
        chars = m.group(1)
        if len(chars) == 1:
            return _protect(f"dash {chars.upper()}")
        return _protect("dash " + " ".join(chars.upper()))

    spoken = re.sub(
        r"(?<![A-Za-z0-9-])-([A-Za-z]{1,4})(?![A-Za-z0-9-])",
        _expand_single_short_flag,
        spoken,
    )

    # 4. Expand units & magnitudes (0.082s -> 0.082 seconds, 48.2 GB -> 48.2 gigabytes, 70.3k -> 70.3 thousand)
    spoken = re.sub(r"\b(\d+(?:\.\d+)?)\s*ms\b", r"\1 milliseconds", spoken)
    spoken = re.sub(
        r"\b(\d+(?:\.\d+)?)s\b",
        lambda m: f"{m.group(1)} {'second' if m.group(1) == '1' else 'seconds'}",
        spoken,
    )
    spoken = re.sub(r"\b(\d+(?:\.\d+)?)\s*GB\b", r"\1 gigabytes", spoken)
    spoken = re.sub(r"\b(\d+(?:\.\d+)?)\s*MB\b", r"\1 megabytes", spoken)
    spoken = re.sub(r"\b(\d+(?:\.\d+)?)\s*KB\b", r"\1 kilobytes", spoken)
    spoken = re.sub(r"\b(\d+(?:\.\d+)?)\s*TB\b", r"\1 terabytes", spoken)
    spoken = re.sub(r"\b(\d+(?:\.\d+)?)[kK]\b", r"\1 thousand", spoken)
    spoken = re.sub(r"\b(\d+(?:\.\d+)?)x\b", r"\1 times", spoken)

    # 5. Normalize hyphenated/camelCase repo names & apply brand/acronym pronunciation rules
    spoken = normalize_identifier_for_speech(spoken)
    for pattern, replacement in _PRONUNCIATION_RULES:
        spoken = pattern.sub(replacement, spoken)

    # 6. Hyphenate remaining 2..5 letter acronyms (XDG -> X-D-G) & lowercase 6+ caps words (SUSPEND -> suspend)
    def _normalize_remaining_upper(match: re.Match[str]) -> str:
        tok = match.group(0)
        if tok in _NATURAL_UPPERCASE_WORDS:
            return tok
        if len(tok) >= 6:
            return tok.lower()
        return "-".join(tok)

    spoken = re.sub(
        r"(?<![A-Za-z0-9_-])([A-Z]{2,})(?![A-Za-z0-9_-])",
        _normalize_remaining_upper,
        spoken,
    )

    for token, rendered in protected:
        spoken = spoken.replace(token, rendered)
    return spoken


def find_unnormalized_acronyms(display_text: str, spoken_text: str) -> list[str]:
    """Return any uppercase tech acronyms present verbatim in spoken_text that should be normalized."""
    flagged: list[str] = []
    for match in re.finditer(r"(?<![A-Za-z0-9_-])([A-Z]{2,}[0-9]*)(?![A-Za-z0-9_-])", display_text):
        tok = match.group(1)
        if tok in _NATURAL_UPPERCASE_WORDS:
            continue
        if re.search(rf"(?<![A-Za-z0-9_-]){re.escape(tok)}(?![A-Za-z0-9_-])", spoken_text):
            flagged.append(tok)
    return flagged
