"""Ignore-rule matching (.gitignore with negation/anchoring + defaults) and binary file detection."""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass
from pathlib import Path

DEFAULT_IGNORE_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "node_modules",
        "__pycache__",
        ".venv",
        "venv",
        "env",
        "dist",
        "build",
        ".next",
        ".nuxt",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "target",
        "bin",
        "obj",
        ".idea",
        ".vs",
    }
)

DEFAULT_IGNORE_FILES = frozenset(
    {
        "package-lock.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "poetry.lock",
        "Cargo.lock",
        "uv.lock",
        ".DS_Store",
        "Thumbs.db",
    }
)

BINARY_EXTENSIONS = frozenset(
    {
        ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".bmp", ".tiff", ".psd",
        ".mp4", ".mov", ".avi", ".mkv", ".mp3", ".wav", ".ogg", ".flac",
        ".zip", ".tar", ".gz", ".7z", ".rar", ".bz2", ".xz",
        ".exe", ".dll", ".so", ".dylib", ".bin", ".o", ".obj", ".pyc", ".pyo",
        ".pdf", ".woff", ".woff2", ".ttf", ".otf", ".eot",
        ".glb", ".fbx", ".blend", ".uasset", ".unitypackage", ".sqlite", ".db",
    }
)


@dataclass(frozen=True)
class IgnoreRule:
    pattern: str
    negated: bool = False
    anchored: bool = False
    dir_only: bool = False


def parse_gitignore_lines(lines: list[str]) -> list[IgnoreRule]:
    """Parse .gitignore lines supporting comments, !negation, leading / anchoring, and trailing / dirs."""
    rules: list[IgnoreRule] = []
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        negated = line.startswith("!")
        if negated:
            line = line[1:].strip()
        if not line:
            continue
        dir_only = line.endswith("/")
        line = line.rstrip("/")
        anchored = line.startswith("/")
        if anchored:
            line = line.lstrip("/")
        if line:
            rules.append(IgnoreRule(pattern=line, negated=negated, anchored=anchored, dir_only=dir_only))
    return rules


def load_gitignore_patterns(root: Path) -> list[IgnoreRule]:
    """Load parsed rules from root/.gitignore if present."""
    gitignore = root / ".gitignore"
    if not gitignore.is_file():
        return []
    return parse_gitignore_lines(gitignore.read_text(encoding="utf-8", errors="ignore").splitlines())


def _rule_matches(rel_path: Path, rule: IgnoreRule, is_dir: bool) -> bool:
    posix = rel_path.as_posix()
    parts = rel_path.parts
    if rule.dir_only:
        if is_dir and (fnmatch.fnmatch(posix, rule.pattern) or fnmatch.fnmatch(rel_path.name, rule.pattern)):
            return True
        # Also match any file residing inside a matching directory
        if rule.anchored:
            return len(parts) > 1 and fnmatch.fnmatch(parts[0], rule.pattern)
        return any(fnmatch.fnmatch(part, rule.pattern) for part in parts[:-1])

    if rule.anchored:
        return fnmatch.fnmatch(posix, rule.pattern) or (
            len(parts) > 1 and fnmatch.fnmatch(parts[0], rule.pattern)
        )

    if "/" in rule.pattern:
        return fnmatch.fnmatch(posix, rule.pattern)
    return (
        fnmatch.fnmatch(posix, rule.pattern)
        or fnmatch.fnmatch(rel_path.name, rule.pattern)
        or any(fnmatch.fnmatch(part, rule.pattern) for part in parts)
    )


def is_ignored(
    rel_path: Path,
    rules: list[IgnoreRule],
    extra_excludes: list[str],
    *,
    is_dir: bool = False,
) -> bool:
    """Return True if a relative path should be skipped."""
    parts = rel_path.parts
    check_dirs = parts if is_dir else parts[:-1]
    if any(part in DEFAULT_IGNORE_DIRS for part in check_dirs):
        return True
    if not is_dir:
        if rel_path.name in DEFAULT_IGNORE_FILES:
            return True
        if rel_path.suffix.lower() in BINARY_EXTENSIONS:
            return True

    ignored = False
    for rule in rules:
        if _rule_matches(rel_path, rule, is_dir=is_dir):
            ignored = not rule.negated

    if ignored:
        return True

    posix = rel_path.as_posix()
    for pat in extra_excludes:
        if (
            fnmatch.fnmatch(posix, pat)
            or fnmatch.fnmatch(rel_path.name, pat)
            or any(fnmatch.fnmatch(part, pat) for part in parts)
        ):
            return True
    return False


def is_binary_bytes(sample: bytes) -> bool:
    """Heuristic check for binary content using NUL byte detection."""
    return b"\x00" in sample
