"""Core codebase scanner, presets, git-tracked discovery, estimated token budgeter, and formatters."""

from __future__ import annotations

import fnmatch
import math
import os
import re
import stat
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from ctxslice.ignore import (
    DEFAULT_IGNORE_DIRS,
    IgnoreRule,
    is_binary_bytes,
    is_ignored,
    load_gitignore_patterns,
)
from ctxslice.redact import redact_text

TOKEN_CHUNK_RE = re.compile(r"[A-Za-z0-9_]+|[^\sA-Za-z0-9_]")
BACKTICK_RUN_RE = re.compile(r"`+")

LANG_BY_EXT: dict[str, str] = {
    ".py": "python", ".js": "javascript", ".ts": "typescript", ".tsx": "tsx", ".jsx": "jsx",
    ".json": "json", ".md": "markdown", ".yml": "yaml", ".yaml": "yaml", ".toml": "toml",
    ".sh": "bash", ".ps1": "powershell", ".html": "html", ".css": "css", ".rs": "rust",
    ".go": "go", ".cs": "csharp", ".cpp": "cpp", ".c": "c", ".sql": "sql",
}


@dataclass(frozen=True)
class PresetConfig:
    include: tuple[str, ...]
    exclude: tuple[str, ...]
    max_tokens: int


PRESETS: dict[str, PresetConfig] = {
    "minimal": PresetConfig(
        include=(),
        exclude=("tests/*", "test_*", "*.test.*", "*.spec.*"),
        max_tokens=8000,
    ),
    "review": PresetConfig(
        include=(),
        exclude=("*.lock", "*.min.js", "*.min.css"),
        max_tokens=24000,
    ),
    "full": PresetConfig(
        include=(),
        exclude=(),
        max_tokens=64000,
    ),
    "python": PresetConfig(
        include=("*.py", "pyproject.toml", "README.md"),
        exclude=(),
        max_tokens=32000,
    ),
    "web": PresetConfig(
        include=("*.ts", "*.tsx", "*.js", "*.jsx", "*.html", "*.css", "package.json", "README.md"),
        exclude=("*.min.js", "*.min.css"),
        max_tokens=32000,
    ),
}


@dataclass
class PackedFile:
    rel_path: str
    content: str
    estimated_tokens: int
    lines: int
    size_bytes: int
    redactions: int = 0

    @property
    def tokens(self) -> int:
        return self.estimated_tokens


@dataclass
class PackResult:
    root: str
    included: list[PackedFile] = field(default_factory=list)
    skipped_budget: list[tuple[str, int]] = field(default_factory=list)
    skipped_large: list[tuple[str, int]] = field(default_factory=list)
    skipped_symlinks: list[str] = field(default_factory=list)
    total_tokens: int = 0
    total_redactions: int = 0


def estimate_tokens(text: str) -> int:
    """Approximate LLM token count using a fast heuristic (not an exact model tokenizer)."""
    if not text:
        return 0
    lexemes = len(TOKEN_CHUNK_RE.findall(text))
    char_est = math.ceil(len(text) / 4)
    return max(1, round((lexemes + char_est) / 2))


def _safe_fence(content: str) -> str:
    """Return a Markdown backtick fence guaranteed longer than any backtick run inside content."""
    longest = max((len(m.group(0)) for m in BACKTICK_RUN_RE.finditer(content)), default=0)
    return "`" * max(3, longest + 1)


def build_tree(paths: list[str]) -> str:
    """Render a compact ASCII directory tree from sorted relative POSIX paths."""
    tree: dict[str, Any] = {}
    for p in paths:
        node = tree
        for part in p.split("/"):
            node = node.setdefault(part, {})

    lines: list[str] = []

    def walk(node: dict[str, Any], prefix: str = "") -> None:
        items = sorted(node.items(), key=lambda kv: (len(kv[1]) == 0, kv[0].lower()))
        for idx, (name, children) in enumerate(items):
            is_last = idx == len(items) - 1
            connector = "`-- " if is_last else "|-- "
            lines.append(f"{prefix}{connector}{name}")
            if children:
                ext = "    " if is_last else "|   "
                walk(children, prefix + ext)

    walk(tree)
    return "\n".join(lines)


def _git_tracked_files(root: Path) -> list[Path] | None:
    """Return sorted list of git-tracked non-symlink files under root, or None if not a git repo."""
    try:
        proc = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=str(root),
            capture_output=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    raw_items = [item for item in proc.stdout.decode("utf-8", errors="replace").split("\x00") if item]
    return sorted(root / rel for rel in raw_items)


def _is_link(path: Path) -> bool:
    # On Windows, os.walk can descend into directory junctions even with followlinks=False.
    if os.name != "nt":
        return path.is_symlink()
    try:
        return bool(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    except OSError:
        return True


def _has_link_component(path: Path, base_dir: Path) -> bool:
    current = base_dir
    for part in path.relative_to(base_dir).parts:
        current /= part
        if _is_link(current):
            return True
    return False


def _walk_pruned(root_path: Path, rules: list[IgnoreRule], extra_excludes: list[str]) -> tuple[list[Path], list[str]]:
    """Walk root_path with os.walk(followlinks=False), pruning ignored directories early."""
    has_negation = any(r.negated for r in rules)
    files: list[Path] = []
    symlinks: list[str] = []

    for dirpath, dirnames, filenames in os.walk(root_path, topdown=True, followlinks=False):
        cur_dir = Path(dirpath)
        kept_dirs: list[str] = []
        for dname in sorted(dirnames):
            full_dir = cur_dir / dname
            rel_dir = full_dir.relative_to(root_path)
            if _is_link(full_dir):
                symlinks.append(rel_dir.as_posix())
                continue
            if dname in DEFAULT_IGNORE_DIRS:
                continue
            if not has_negation and is_ignored(rel_dir, rules, extra_excludes, is_dir=True):
                continue
            kept_dirs.append(dname)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            full_file = cur_dir / fname
            rel_file = full_file.relative_to(root_path)
            if _is_link(full_file):
                symlinks.append(rel_file.as_posix())
                continue
            files.append(full_file)

    return files, symlinks


def pack_directory(
    root: str | Path,
    *,
    include_globs: list[str] | None = None,
    exclude_globs: list[str] | None = None,
    max_tokens: int | None = None,
    max_file_bytes: int = 512_000,
    redact: bool = True,
    use_gitignore: bool = True,
    git_tracked_only: bool = False,
    preset: str | None = None,
    selected_rel_paths: set[str] | None = None,
) -> PackResult:
    """Collect text files under root, redact secrets, and enforce optional estimated token budget."""
    if max_tokens is not None and max_tokens <= 0:
        raise ValueError("max_tokens must be a positive integer.")
    if max_file_bytes <= 0:
        raise ValueError("max_file_bytes must be a positive integer.")

    root_path = Path(root).resolve()
    if not root_path.exists():
        raise FileNotFoundError(f"Path does not exist: {root_path}")

    includes = list(include_globs or [])
    extra_excludes = list(exclude_globs or [])
    budget = max_tokens

    if preset:
        if preset not in PRESETS:
            raise ValueError(f"Unknown preset '{preset}'. Available: {', '.join(PRESETS)}")
        p_cfg = PRESETS[preset]
        if not includes:
            includes = list(p_cfg.include)
        extra_excludes = list(p_cfg.exclude) + extra_excludes
        if budget is None:
            budget = p_cfg.max_tokens

    rules = load_gitignore_patterns(root_path) if use_gitignore else []
    result = PackResult(root=str(root_path))

    candidates: list[Path] = []
    if root_path.is_file():
        candidates.append(root_path)
        base_dir = root_path.parent
    else:
        base_dir = root_path
        if git_tracked_only:
            raw_files = _git_tracked_files(root_path)
            if raw_files is None:
                raise ValueError(f"'{root_path}' is not a git repository (required for --git-tracked).")
            symlinks: list[str] = []
        else:
            raw_files, symlinks = _walk_pruned(root_path, rules, extra_excludes)
            result.skipped_symlinks.extend(symlinks)

        for path in raw_files:
            if git_tracked_only and _has_link_component(path, base_dir):
                result.skipped_symlinks.append(path.relative_to(base_dir).as_posix())
                continue
            if git_tracked_only and not path.is_file():
                continue
            rel = path.relative_to(base_dir)
            posix = rel.as_posix()
            if selected_rel_paths is not None and posix not in selected_rel_paths:
                continue
            if is_ignored(rel, rules, extra_excludes, is_dir=False):
                continue
            if includes:
                if not any(fnmatch.fnmatch(posix, g) or fnmatch.fnmatch(rel.name, g) for g in includes):
                    continue
            candidates.append(path)

    for file_path in candidates:
        rel_str = file_path.relative_to(base_dir).as_posix()
        try:
            size = file_path.stat().st_size
            if size > max_file_bytes:
                result.skipped_large.append((rel_str, size))
                continue
            raw_bytes = file_path.read_bytes()
        except OSError:
            continue

        if is_binary_bytes(raw_bytes[:4096]):
            continue

        text = raw_bytes.decode("utf-8", errors="replace")
        redactions = 0
        if redact:
            text, redactions = redact_text(text)

        tokens = estimate_tokens(text)

        if budget is not None and (result.total_tokens + tokens) > budget:
            result.skipped_budget.append((rel_str, tokens))
            continue

        result.included.append(
            PackedFile(
                rel_path=rel_str,
                content=text,
                estimated_tokens=tokens,
                lines=text.count("\n") + (1 if text and not text.endswith("\n") else 0),
                size_bytes=size,
                redactions=redactions,
            )
        )
        result.total_tokens += tokens
        result.total_redactions += redactions

    return result


def format_markdown(result: PackResult) -> str:
    all_paths = [f.rel_path for f in result.included] + [p for p, _ in result.skipped_budget]
    parts = [
        f"# Context Bundle (`{Path(result.root).name}`)",
        "",
        f"- **Included files:** {len(result.included)}",
        f"- **Estimated tokens (heuristic approximation):** ~{result.total_tokens:,}",
        f"- **Secrets redacted:** {result.total_redactions}",
    ]
    if result.skipped_budget:
        parts.append(f"- **Skipped due to estimated token budget:** {len(result.skipped_budget)}")
    if result.skipped_large:
        parts.append(f"- **Skipped due to max file size limit:** {len(result.skipped_large)}")
    parts.extend(["", "## File Tree", "", "```text", build_tree(all_paths), "```", ""])

    for f in result.included:
        lang = LANG_BY_EXT.get(Path(f.rel_path).suffix.lower(), "")
        fence = _safe_fence(f.content)
        parts.append(f"## `{f.rel_path}` (~{f.estimated_tokens} est. tokens)")
        parts.append(f"{fence}{lang}")
        parts.append(f.content.rstrip("\n"))
        parts.append(fence)
        parts.append("")

    if result.skipped_budget:
        parts.append("## Skipped (Over Estimated Token Budget)")
        for rel, tok in result.skipped_budget:
            parts.append(f"- `{rel}` (~{tok} est. tokens)")
        parts.append("")

    if result.skipped_large:
        parts.append("## Skipped (Exceeds Max File Size)")
        for rel, sz in result.skipped_large:
            parts.append(f"- `{rel}` ({sz / 1024:.1f} KB)")
        parts.append("")

    return "\n".join(parts)


# XML 1.0 cannot represent these characters, even as numeric references.
_INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def _xml_text(value: str) -> str:
    return _INVALID_XML.sub("\ufffd", value)


def format_xml(result: PackResult) -> str:
    root = ET.Element(
        "context_bundle",
        root=_xml_text(Path(result.root).name),
        files=str(len(result.included)),
        estimated_tokens=str(result.total_tokens),
        redactions=str(result.total_redactions),
    )
    for item in result.included:
        node = ET.SubElement(root, "file", path=_xml_text(item.rel_path), estimated_tokens=str(item.estimated_tokens))
        node.text = _xml_text(item.content)
    return ET.tostring(root, encoding="unicode", short_empty_elements=False) + "\n"
