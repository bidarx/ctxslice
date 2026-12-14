"""Ignore-rule matching (.gitignore + sensible defaults) and binary file detection."""

from __future__ import annotations

import fnmatch
from pathlib import Path

DEFAULT_IGNORE_DIRS = {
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

DEFAULT_IGNORE_FILES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "Cargo.lock",
    "uv.lock",
    ".DS_Store",
    "Thumbs.db",
}

BINARY_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".bmp", ".tiff", ".psd",
    ".mp4", ".mov", ".avi", ".mkv", ".mp3", ".wav", ".ogg", ".flac",
    ".zip", ".tar", ".gz", ".7z", ".rar", ".bz2", ".xz",
    ".exe", ".dll", ".so", ".dylib", ".bin", ".o", ".obj", ".pyc", ".pyo",
    ".pdf", ".woff", ".woff2", ".ttf", ".otf", ".eot",
    ".glb", ".fbx", ".blend", ".uasset", ".unitypackage", ".sqlite", ".db",
}


def load_gitignore_patterns(root: Path) -> list[str]:
    """Load non-comment patterns from root/.gitignore if present."""
    gitignore = root / ".gitignore"
    if not gitignore.is_file():
        return []
    patterns: list[str] = []
    for raw in gitignore.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("!"):
            continue
        patterns.append(line.rstrip("/"))
    return patterns


def is_ignored(rel_path: Path, patterns: list[str], extra_excludes: list[str]) -> bool:
    """Return True if a relative path should be skipped."""
    parts = rel_path.parts
    if any(part in DEFAULT_IGNORE_DIRS for part in parts[:-1]):
        return True
    if rel_path.name in DEFAULT_IGNORE_FILES:
        return True
    if rel_path.suffix.lower() in BINARY_EXTENSIONS:
        return True

    posix = rel_path.as_posix()
    for pat in patterns + extra_excludes:
        if fnmatch.fnmatch(posix, pat) or fnmatch.fnmatch(rel_path.name, pat):
            return True
        if any(fnmatch.fnmatch(part, pat) for part in parts):
            return True
    return False


def is_binary_bytes(sample: bytes) -> bool:
    """Heuristic check for binary content using NUL byte detection."""
    return b"\x00" in sample
