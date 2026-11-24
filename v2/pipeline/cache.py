"""Content-addressed SHA-256 stage cache under v2/.cache/."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_json(obj: Any) -> str:
    canonical = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return sha256_bytes(canonical.encode("utf-8"))


def hash_directory_manifest(directory: Path, pattern: str = "*.wav") -> str:
    """Compute deterministic SHA-256 over filenames + contents matching pattern."""
    entries = [
        (p.name, sha256_file(p))
        for p in sorted(directory.glob(pattern))
        if p.is_file()
    ]
    return sha256_json(entries)


class StageCache:
    """Manages content-addressed artifacts for TTS, WhisperX alignment, and SFX mixing."""

    def __init__(self, cache_root: Path, enabled: bool = True) -> None:
        self.cache_root = cache_root
        self.enabled = enabled
        if self.enabled:
            (self.cache_root / "tts").mkdir(parents=True, exist_ok=True)
            (self.cache_root / "align").mkdir(parents=True, exist_ok=True)
            (self.cache_root / "mix").mkdir(parents=True, exist_ok=True)

    def stage_dir(self, stage: str, key: str) -> Path:
        return self.cache_root / stage / key

    def has_files(self, stage: str, key: str, relpaths: list[str]) -> bool:
        if not self.enabled:
            return False
        d = self.stage_dir(stage, key)
        return all((d / rel).is_file() for rel in relpaths)

    def store_json(self, stage: str, key: str, name: str, payload: Any) -> Path:
        d = self.stage_dir(stage, key)
        d.mkdir(parents=True, exist_ok=True)
        target = d / name
        target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return target

    def load_json(self, stage: str, key: str, name: str) -> Any:
        return json.loads((self.stage_dir(stage, key) / name).read_text(encoding="utf-8"))

    def copy_into_cache(self, stage: str, key: str, src: Path, name: str) -> Path:
        d = self.stage_dir(stage, key)
        d.mkdir(parents=True, exist_ok=True)
        dst = d / name
        shutil.copy2(src, dst)
        return dst

    def copy_from_cache(self, stage: str, key: str, name: str, dst: Path) -> Path:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.stage_dir(stage, key) / name, dst)
        return dst
