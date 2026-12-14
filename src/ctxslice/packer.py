"""Core codebase scanner, token estimator, budgeter, and Markdown/XML formatter."""

from __future__ import annotations

import fnmatch
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

from ctxslice.ignore import is_binary_bytes, is_ignored, load_gitignore_patterns
from ctxslice.redact import redact_text

TOKEN_CHUNK_RE = re.compile(r"[A-Za-z0-9_]+|[^\sA-Za-z0-9_]")

LANG_BY_EXT = {
    ".py": "python",
    ".js": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".jsx": "jsx",
    ".json": "json",
    ".md": "markdown",
    ".yml": "yaml",
    ".yaml": "yaml",
    ".toml": "toml",
    ".sh": "bash",
    ".ps1": "powershell",
    ".html": "html",
    ".css": "css",
    ".rs": "rust",
    ".go": "go",
    ".cs": "csharp",
    ".cpp": "cpp",
    ".c": "c",
    ".sql": "sql",
}


@dataclass
class PackedFile:
    rel_path: str
    content: str
    tokens: int
    lines: int
    redactions: int = 0


@dataclass
class PackResult:
    root: str
    included: list[PackedFile] = field(default_factory=list)
    skipped_budget: list[tuple[str, int]] = field(default_factory=list)
    total_tokens: int = 0
    total_redactions: int = 0


def estimate_tokens(text: str) -> int:
    """Estimate LLM token count using a fast hybrid char/lexeme heuristic."""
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


def pack_directory(
    root: str | Path,
    *,
    include_globs: list[str] | None = None,
    exclude_globs: list[str] | None = None,
    max_tokens: int | None = None,
    max_file_bytes: int = 512_000,
    redact: bool = True,
    use_gitignore: bool = True,
) -> PackResult:
    """Collect text files under root, redact secrets, and enforce optional token budget."""
    root_path = Path(root).resolve()
    if not root_path.exists():
        raise FileNotFoundError(f"Path does not exist: {root_path}")

    patterns = load_gitignore_patterns(root_path) if use_gitignore else []
    extra_excludes = list(exclude_globs or [])
    includes = list(include_globs or [])

    candidates: list[Path] = []
    if root_path.is_file():
        candidates.append(root_path)
        base_dir = root_path.parent
    else:
        base_dir = root_path
        for path in sorted(root_path.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(base_dir)
            if is_ignored(rel, patterns, extra_excludes):
                continue
            if includes:
                posix = rel.as_posix()
                if not any(fnmatch.fnmatch(posix, g) or fnmatch.fnmatch(rel.name, g) for g in includes):
                    continue
            candidates.append(path)

    result = PackResult(root=str(root_path))

    for file_path in candidates:
        try:
            size = file_path.stat().st_size
            if size > max_file_bytes:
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
        rel_str = file_path.relative_to(base_dir).as_posix()

        if max_tokens is not None and (result.total_tokens + tokens) > max_tokens:
            result.skipped_budget.append((rel_str, tokens))
            continue

        result.included.append(
            PackedFile(
                rel_path=rel_str,
                content=text,
                tokens=tokens,
                lines=text.count("\n") + (1 if text and not text.endswith("\n") else 0),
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
        f"- **Estimated tokens:** ~{result.total_tokens:,}",
        f"- **Secrets redacted:** {result.total_redactions}",
    ]
    if result.skipped_budget:
        parts.append(f"- **Skipped due to token budget:** {len(result.skipped_budget)}")
    parts.extend(["", "## File Tree", "", "```text", build_tree(all_paths), "```", ""])

    for f in result.included:
        lang = LANG_BY_EXT.get(Path(f.rel_path).suffix.lower(), "")
        parts.append(f"## `{f.rel_path}` (~{f.tokens} tokens)")
        parts.append(f"```{lang}")
        parts.append(f.content.rstrip("\n"))
        parts.append("```")
        parts.append("")

    if result.skipped_budget:
        parts.append("## Skipped (Over Token Budget)")
        for rel, tok in result.skipped_budget:
            parts.append(f"- `{rel}` (~{tok} tokens)")
        parts.append("")

    return "\n".join(parts)


def format_xml(result: PackResult) -> str:
    lines = [
        f'<context_bundle root="{xml_escape(Path(result.root).name)}" '
        f'files="{len(result.included)}" estimated_tokens="{result.total_tokens}" '
        f'redactions="{result.total_redactions}">'
    ]
    for f in result.included:
        lines.append(f'  <file path="{xml_escape(f.rel_path)}" tokens="{f.tokens}">')
        lines.append(xml_escape(f.content))
        lines.append("  </file>")
    lines.append("</context_bundle>")
    return "\n".join(lines) + "\n"
