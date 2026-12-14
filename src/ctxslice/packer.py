"""Core codebase scanner, presets, git-tracked discovery, estimated token budgeter, and formatters."""

from __future__ import annotations

import fnmatch
import math
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

from ctxslice.ignore import is_binary_bytes, is_ignored, load_gitignore_patterns
from ctxslice.redact import redact_text

TOKEN_CHUNK_RE = re.compile(r"[A-Za-z0-9_]+|[^\sA-Za-z0-9_]")

LANG_BY_EXT = {
    ".py": "python", ".js": "javascript", ".ts": "typescript", ".tsx": "tsx", ".jsx": "jsx",
    ".json": "json", ".md": "markdown", ".yml": "yaml", ".yaml": "yaml", ".toml": "toml",
    ".sh": "bash", ".ps1": "powershell", ".html": "html", ".css": "css", ".rs": "rust",
    ".go": "go", ".cs": "csharp", ".cpp": "cpp", ".c": "c", ".sql": "sql",
}

PRESETS: dict[str, dict[str, object]] = {
    "minimal": {
        "include": [],
        "exclude": ["tests/*", "test_*", "*.test.*", "*.spec.*"],
        "max_tokens": 8000,
    },
    "review": {
        "include": [],
        "exclude": ["*.lock", "*.min.js", "*.min.css"],
        "max_tokens": 24000,
    },
    "full": {
        "include": [],
        "exclude": [],
        "max_tokens": 64000,
    },
    "python": {
        "include": ["*.py", "pyproject.toml", "README.md"],
        "exclude": [],
        "max_tokens": 32000,
    },
    "web": {
        "include": ["*.ts", "*.tsx", "*.js", "*.jsx", "*.html", "*.css", "package.json", "README.md"],
        "exclude": ["*.min.js", "*.min.css"],
        "max_tokens": 32000,
    },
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
    total_tokens: int = 0
    total_redactions: int = 0


def estimate_tokens(text: str) -> int:
    """Approximate LLM token count using a fast heuristic (not an exact model tokenizer)."""
    if not text:
        return 0
    lexemes = len(TOKEN_CHUNK_RE.findall(text))
    char_est = math.ceil(len(text) / 4)
    return max(1, round((lexemes + char_est) / 2))


def build_tree(paths: list[str]) -> str:
    """Render a compact ASCII directory tree from sorted relative POSIX paths."""
    tree: dict = {}
    for p in paths:
        node = tree
        for part in p.split("/"):
            node = node.setdefault(part, {})

    lines: list[str] = []

    def walk(node: dict, prefix: str = "") -> None:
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
    """Return list of git-tracked files under root, or None if not a git repo."""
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
    return sorted((root / rel) for rel in raw_items if (root / rel).is_file())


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
            includes = list(p_cfg["include"])  # type: ignore[arg-type]
        extra_excludes = list(p_cfg["exclude"]) + extra_excludes  # type: ignore[arg-type]
        if budget is None:
            budget = int(p_cfg["max_tokens"])  # type: ignore[arg-type]

    patterns = load_gitignore_patterns(root_path) if use_gitignore else []

    candidates: list[Path] = []
    if root_path.is_file():
        candidates.append(root_path)
        base_dir = root_path.parent
    else:
        base_dir = root_path
        raw_files = _git_tracked_files(root_path) if git_tracked_only else None
        if raw_files is None:
            if git_tracked_only:
                raise ValueError(f"'{root_path}' is not a git repository (required for --git-tracked).")
            raw_files = sorted(p for p in root_path.rglob("*") if p.is_file())

        for path in raw_files:
            rel = path.relative_to(base_dir)
            posix = rel.as_posix()
            if selected_rel_paths is not None and posix not in selected_rel_paths:
                continue
            if is_ignored(rel, patterns, extra_excludes):
                continue
            if includes:
                if not any(fnmatch.fnmatch(posix, g) or fnmatch.fnmatch(rel.name, g) for g in includes):
                    continue
            candidates.append(path)

    result = PackResult(root=str(root_path))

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
        parts.append(f"## `{f.rel_path}` (~{f.estimated_tokens} est. tokens)")
        parts.append(f"```{lang}")
        parts.append(f.content.rstrip("\n"))
        parts.append("```")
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


def format_xml(result: PackResult) -> str:
    lines = [
        f'<context_bundle root="{xml_escape(Path(result.root).name)}" '
        f'files="{len(result.included)}" estimated_tokens="{result.total_tokens}" '
        f'redactions="{result.total_redactions}">'
    ]
    for f in result.included:
        lines.append(f'  <file path="{xml_escape(f.rel_path)}" estimated_tokens="{f.estimated_tokens}">')
        lines.append(xml_escape(f.content))
        lines.append("  </file>")
    lines.append("</context_bundle>")
    return "\n".join(lines) + "\n"
