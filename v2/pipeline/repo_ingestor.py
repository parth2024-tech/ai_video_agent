"""Deterministic any-GitHub-repo ingestor -> grounded repo_facts.json with SHA-256 cache."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import tomllib
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, ConfigDict, Field

from v2.pipeline.cache import StageCache, sha256_json

INGESTOR_SPEC_VERSION = "repo-ingestor-v3"


class RepoFacts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_url: str
    owner: str
    repo_name: str
    commit_sha: Optional[str] = None
    tagline: str
    stars: Optional[int] = None
    stars_display: Optional[str] = None
    license: str = "Open Source"
    primary_language: str = "Unknown"
    languages: list[str] = Field(default_factory=list)
    binary_names: list[str] = Field(default_factory=list)
    cli_commands: list[str] = Field(default_factory=list)
    benchmarks_and_numbers: list[str] = Field(default_factory=list)
    verified_numbers: list[str] = Field(default_factory=list)
    key_features: list[str] = Field(default_factory=list)
    readme_excerpt: str = ""
    facts_sha256: str = ""


def parse_repo_source(repo_source: str) -> tuple[str, str, str, bool]:
    """Return (normalized_source_url, owner, repo_name, is_local_path)."""
    raw = repo_source.strip()
    local_candidate = Path(raw).expanduser()
    if local_candidate.exists() and local_candidate.is_dir():
        resolved = local_candidate.resolve()
        return str(resolved), resolved.parent.name, resolved.name, True

    if raw.startswith("git@github.com:"):
        slug = raw[len("git@github.com:") :].removesuffix(".git").strip("/")
        parts = slug.split("/")
        if len(parts) >= 2:
            owner, repo = parts[0], parts[1]
            return f"https://github.com/{owner}/{repo}", owner, repo, False

    if raw.startswith("http://") or raw.startswith("https://"):
        parsed = urlparse(raw)
        parts = [p for p in parsed.path.strip("/").split("/") if p]
        if parsed.netloc.lower() == "github.com" and len(parts) >= 2:
            owner = parts[0]
            repo = parts[1].removesuffix(".git")
            return f"https://github.com/{owner}/{repo}", owner, repo, False
        raise ValueError(f"Unsupported repository URL: {repo_source}")

    if "/" in raw and not raw.startswith("."):
        parts = [p for p in raw.strip("/").split("/") if p]
        if len(parts) == 2:
            owner, repo = parts[0], parts[1].removesuffix(".git")
            return f"https://github.com/{owner}/{repo}", owner, repo, False

    raise ValueError(
        f"Expected GitHub URL, 'owner/repo', or existing local directory; got: {repo_source}"
    )


def _format_stars(stars: Optional[int]) -> Optional[str]:
    if stars is None:
        return None
    if stars >= 1000:
        return f"{stars / 1000:.1f}k"
    return str(stars)


def _fetch_github_api_metadata(owner: str, repo: str) -> dict[str, object]:
    url = f"https://api.github.com/repos/{owner}/{repo}"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "ai-video-agent-v2",
    }
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with httpx.Client(timeout=8.0, follow_redirects=True) as client:
            resp = client.get(url, headers=headers)
            if resp.status_code == 200:
                return resp.json()
    except Exception:
        return {}
    return {}


def _extract_manifest_metadata(repo_dir: Path, fallback_name: str) -> dict[str, object]:
    binaries: list[str] = []
    languages: list[str] = []
    description: Optional[str] = None
    license_id: Optional[str] = None

    cargo_toml = repo_dir / "Cargo.toml"
    if cargo_toml.is_file():
        languages.append("Rust")
        try:
            data = tomllib.loads(cargo_toml.read_text(encoding="utf-8", errors="ignore"))
            pkg = data.get("package", {})
            if isinstance(pkg, dict):
                if isinstance(pkg.get("description"), str) and pkg["description"].strip():
                    description = pkg["description"].strip()
                if isinstance(pkg.get("license"), str) and pkg["license"].strip():
                    license_id = pkg["license"].strip()
                pkg_name = pkg.get("name")
                if isinstance(pkg_name, str) and pkg_name.strip():
                    binaries.append(pkg_name.strip())
            bins = data.get("bin", [])
            if isinstance(bins, list):
                for b in bins:
                    if isinstance(b, dict) and isinstance(b.get("name"), str):
                        binaries.append(b["name"].strip())
        except Exception:
            pass

    pkg_json = repo_dir / "package.json"
    if pkg_json.is_file():
        languages.append("TypeScript" if (repo_dir / "tsconfig.json").is_file() else "JavaScript")
        try:
            data = json.loads(pkg_json.read_text(encoding="utf-8", errors="ignore"))
            if not description and isinstance(data.get("description"), str):
                description = data["description"].strip()
            if not license_id and isinstance(data.get("license"), str):
                license_id = data["license"].strip()
            bin_field = data.get("bin")
            if isinstance(bin_field, str):
                name = data.get("name")
                if isinstance(name, str):
                    binaries.append(name.split("/")[-1])
            elif isinstance(bin_field, dict):
                binaries.extend(str(k) for k in bin_field.keys())
        except Exception:
            pass

    pyproject = repo_dir / "pyproject.toml"
    if pyproject.is_file():
        languages.append("Python")
        try:
            data = tomllib.loads(pyproject.read_text(encoding="utf-8", errors="ignore"))
            proj = data.get("project", {})
            if isinstance(proj, dict):
                if not description and isinstance(proj.get("description"), str):
                    description = proj["description"].strip()
                lic = proj.get("license")
                if not license_id and isinstance(lic, dict) and isinstance(lic.get("text"), str):
                    license_id = lic["text"].strip()
                scripts = proj.get("scripts", {})
                if isinstance(scripts, dict):
                    binaries.extend(str(k) for k in scripts.keys())
        except Exception:
            pass

    if (repo_dir / "go.mod").is_file():
        languages.append("Go")
        binaries.append(fallback_name)

    if not license_id:
        for cand in ["LICENSE", "LICENSE.md", "LICENSE-MIT", "COPYING"]:
            p = repo_dir / cand
            if p.is_file():
                head = p.read_text(encoding="utf-8", errors="ignore")[:600].upper()
                if "MIT LICENSE" in head:
                    license_id = "MIT"
                elif "APACHE LICENSE" in head:
                    license_id = "Apache-2.0"
                elif "UNLICENSE" in head:
                    license_id = "Unlicense"
                elif "GPL" in head:
                    license_id = "GPL"
                break

    binaries.append(fallback_name)
    dedup_bins = []
    for b in binaries:
        clean = b.strip()
        if clean and clean not in dedup_bins:
            dedup_bins.append(clean)

    return {
        "binaries": dedup_bins,
        "languages": languages,
        "description": description,
        "license": license_id,
    }


def _clean_markdown_line(text: str) -> str:
    # Strip markdown links [label](url) -> label, inline HTML, images, extra spaces
    text = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("`", "")
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


def _parse_readme(repo_dir: Path, known_binaries: list[str]) -> dict[str, object]:
    readme_text = ""
    for cand in ["README.md", "README.MD", "Readme.md", "README.rst", "README.txt", "README"]:
        p = repo_dir / cand
        if p.is_file():
            readme_text = p.read_text(encoding="utf-8", errors="ignore")
            break

    # Extract fenced shell/console command snippets
    cli_commands: list[str] = []
    fence_pattern = re.compile(
        r"```(?:bash|sh|shell|console|zsh|terminal|powershell)?\s*\n(.*?)```",
        re.DOTALL | re.IGNORECASE,
    )
    bin_prefixes = tuple(known_binaries + ["cargo", "brew", "apt", "pip", "npm", "npx", "curl", "docker", "go"])
    for match in fence_pattern.finditer(readme_text):
        block = match.group(1)
        for raw_line in block.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or line.startswith("//"):
                continue
            line = re.sub(r"^(?:\$|❯|>)\s*", "", line).strip()
            # Filter noisy sample output lines unless they look like actual shell commands
            if len(line) > 88 or len(line) < 3:
                continue
            first_tok = line.split()[0] if line.split() else ""
            if first_tok in bin_prefixes or any(line.startswith(b + " ") for b in known_binaries):
                if line not in cli_commands:
                    cli_commands.append(line)

    # Always scan inline backticks & table code cells for primary binary commands
    for bt in re.finditer(r"`([^`\n]{4,72})`", readme_text):
        snippet = re.sub(r"^(?:\$|❯|>)\s*", "", bt.group(1).strip())
        first_tok = snippet.split()[0] if snippet.split() else ""
        if first_tok in known_binaries and " " in snippet and snippet not in cli_commands:
            cli_commands.append(snippet)

    # Also scan markdown table cells (| `rg -n ...` | or | rg -n ... |)
    for raw_line in readme_text.splitlines():
        if raw_line.strip().startswith("|"):
            for cell in raw_line.split("|"):
                cand = re.sub(r"^(?:\$|❯|>)\s*", "", cell.strip().strip("`").strip())
                first_tok = cand.split()[0] if cand.split() else ""
                if first_tok in known_binaries and " " in cand and len(cand) <= 88 and cand not in cli_commands:
                    cli_commands.append(cand)

    # Prioritize primary tool commands ahead of package-manager install commands
    primary_cmds = [c for c in cli_commands if (c.split()[0] if c.split() else "") in known_binaries]
    other_cmds = [c for c in cli_commands if c not in primary_cmds]
    cli_commands = primary_cmds + other_cmds

    # Extract clean paragraphs, bullet features, and numeric benchmark lines
    key_features: list[str] = []
    benchmarks: list[str] = []
    first_para: Optional[str] = None
    excerpt_lines: list[str] = []

    no_code = re.sub(r"```.*?```", "", readme_text, flags=re.DOTALL)
    for raw_line in no_code.splitlines():
        s = raw_line.strip()
        if not s or s.startswith("[![") or s.startswith("<p ") or s.startswith("<img") or s.startswith("---"):
            continue
        cleaned = _clean_markdown_line(s)
        if not cleaned or len(cleaned) < 12:
            continue
        if cleaned.startswith("#"):
            heading = cleaned.lstrip("#").strip()
            if heading and len(heading) <= 60:
                excerpt_lines.append(f"## {heading}")
            continue
        if not first_para and not s.startswith(("-", "*", "|")) and len(cleaned) >= 28:
            first_para = cleaned[:220]
        if s.startswith(("- ", "* ")) and len(key_features) < 12:
            feat = cleaned.lstrip("-* ").strip()
            if 15 <= len(feat) <= 140:
                key_features.append(feat)
        if re.search(r"\d+(?:\.\d+)?\s*(?:ms|s|sec|seconds|MB|GB|KB|x|%|k\b|\+|files|themes|languages)", cleaned, re.IGNORECASE):
            if len(cleaned) <= 180 and cleaned not in benchmarks:
                benchmarks.append(cleaned)
        if len("\n".join(excerpt_lines)) < 3600:
            excerpt_lines.append(cleaned)

    return {
        "cli_commands": cli_commands[:24],
        "key_features": key_features,
        "benchmarks": benchmarks[:16],
        "first_para": first_para,
        "readme_excerpt": "\n".join(excerpt_lines)[:3800],
        "raw_readme": readme_text,
    }


def _collect_verified_numbers(
    stars: Optional[int],
    stars_display: Optional[str],
    raw_readme: str,
    benchmarks: list[str],
    cli_commands: list[str],
) -> list[str]:
    corpus = " ".join(
        [
            str(stars or ""),
            stars_display or "",
            raw_readme[:40000],
            " ".join(benchmarks),
            " ".join(cli_commands),
        ]
    )
    nums: set[str] = set()
    for m in re.finditer(r"\b(\d[\d,]*(?:\.\d+)?)([kKmMbBxXs%+]?)\b", corpus):
        core = m.group(1)
        tok = m.group(0)
        nums.add(tok)
        nums.add(tok.replace(",", ""))
        nums.add(core)
        nums.add(core.replace(",", ""))
    if stars is not None:
        nums.add(str(stars))
        nums.add(f"{stars:,}")
        if stars >= 1000:
            nums.add(f"{stars / 1000:.1f}k")
            nums.add(f"{stars // 1000}k")
            nums.add(f"{stars // 1000}K")
            nums.add(f"{stars / 1000:.1f}K")
    return sorted(nums)


def ingest_repo(
    repo_source: str,
    cache_dir: Optional[Path] = None,
    use_cache: bool = True,
) -> RepoFacts:
    """Ingest a GitHub URL or local repo path into grounded RepoFacts JSON."""
    source_url, owner, repo_name, is_local = parse_repo_source(repo_source)
    default_cache = Path(__file__).resolve().parents[1] / ".cache"
    cache = StageCache(cache_dir or default_cache, enabled=use_cache)

    source_cache_key = sha256_json(
        {"source_url": source_url, "spec": INGESTOR_SPEC_VERSION}
    )
    if cache.has_files("repo", source_cache_key, ["repo_facts.json"]):
        cached = cache.load_json("repo", source_cache_key, "repo_facts.json")
        return RepoFacts.model_validate(cached)

    api_meta = {} if is_local else _fetch_github_api_metadata(owner, repo_name)

    with tempfile.TemporaryDirectory(prefix="repo_ingest_") as tmpdir:
        work_repo = Path(tmpdir) / repo_name
        if is_local:
            repo_root = Path(source_url)
        else:
            subprocess.run(
                ["git", "clone", "--depth", "1", "--quiet", source_url, str(work_repo)],
                check=True,
                timeout=90,
            )
            repo_root = work_repo

        commit_sha: Optional[str] = None
        try:
            rev = subprocess.run(
                ["git", "-C", str(repo_root), "rev-parse", "HEAD"],
                capture_output=True,
                text=True,
                check=True,
                timeout=5,
            )
            commit_sha = rev.stdout.strip()[:12]
        except Exception:
            pass

        manifest = _extract_manifest_metadata(repo_root, repo_name)
        binaries: list[str] = list(manifest["binaries"])  # type: ignore[arg-type]
        readme_info = _parse_readme(repo_root, binaries)

        # Prefer concise technical binary aliases seen at command start
        stars = api_meta.get("stargazers_count")
        stars_int = int(stars) if isinstance(stars, int) else None
        stars_display = _format_stars(stars_int)

        api_desc = api_meta.get("description")
        tagline = (
            str(api_desc).strip()
            if isinstance(api_desc, str) and api_desc.strip()
            else (
                str(manifest["description"])
                if manifest.get("description")
                else str(readme_info.get("first_para") or f"{repo_name} developer CLI tool")
            )
        )

        api_license = api_meta.get("license")
        spdx = (
            api_license.get("spdx_id")
            if isinstance(api_license, dict) and isinstance(api_license.get("spdx_id"), str)
            else None
        )
        license_str = spdx or str(manifest.get("license") or "Open Source")

        langs: list[str] = list(manifest["languages"])  # type: ignore[arg-type]
        api_lang = api_meta.get("language")
        if isinstance(api_lang, str) and api_lang.strip() and api_lang not in langs:
            langs.insert(0, api_lang.strip())
        primary_language = langs[0] if langs else "CLI"

        benchmarks: list[str] = list(readme_info["benchmarks"])  # type: ignore[arg-type]
        cli_commands: list[str] = list(readme_info["cli_commands"])  # type: ignore[arg-type]
        raw_readme = str(readme_info["raw_readme"])
        verified_numbers = _collect_verified_numbers(
            stars_int, stars_display, raw_readme, benchmarks, cli_commands
        )

        facts = RepoFacts(
            source_url=source_url,
            owner=owner,
            repo_name=repo_name,
            commit_sha=commit_sha,
            tagline=tagline[:220],
            stars=stars_int,
            stars_display=stars_display,
            license=license_str,
            primary_language=primary_language,
            languages=langs,
            binary_names=binaries,
            cli_commands=cli_commands,
            benchmarks_and_numbers=benchmarks,
            verified_numbers=verified_numbers,
            key_features=list(readme_info["key_features"]),  # type: ignore[arg-type]
            readme_excerpt=str(readme_info["readme_excerpt"]),
        )
        facts.facts_sha256 = sha256_json(facts.model_dump(exclude={"facts_sha256"}))

    if cache.enabled:
        cache.store_json("repo", source_cache_key, "repo_facts.json", facts.model_dump())
    return facts
