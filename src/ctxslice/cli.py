"""Command-line interface for ctxslice."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Sequence

from ctxslice import __version__
from ctxslice.packer import format_markdown, format_xml, pack_directory


def copy_to_clipboard(text: str) -> bool:
    """Copy text to the OS clipboard using native platform utilities."""
    if sys.platform == "win32":
        cmd = ["clip"]
    elif sys.platform == "darwin":
        cmd = ["pbcopy"]
    else:
        cmd = ["xclip", "-selection", "clipboard"]
    try:
        subprocess.run(cmd, input=text.encode("utf-8"), check=True)
        return True
    except (OSError, subprocess.CalledProcessError):
        return False


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ctxslice",
        description="Pack a codebase into a token-budgeted, secret-redacted LLM context bundle.",
    )
    parser.add_argument("--version", action="version", version=f"ctxslice {__version__}")
    parser.add_argument("path", nargs="?", default=".", help="Directory or file to pack (default: .).")
    parser.add_argument("-o", "--output", help="Write bundle to a file instead of stdout.")
    parser.add_argument("--format", choices=("markdown", "xml", "json"), default="markdown")
    parser.add_argument("--max-tokens", type=int, default=None, help="Maximum estimated token budget.")
    parser.add_argument("--include", action="append", default=[], help="Glob pattern to include (repeatable).")
    parser.add_argument("--exclude", action="append", default=[], help="Glob pattern to exclude (repeatable).")
    parser.add_argument("--no-redact", action="store_true", help="Disable automatic secret redaction.")
    parser.add_argument("--no-gitignore", action="store_true", help="Do not read .gitignore.")
    parser.add_argument("--stats", action="store_true", help="Print per-file token summary only.")
    parser.add_argument("--copy", action="store_true", help="Copy generated bundle to clipboard.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        result = pack_directory(
            args.path,
            include_globs=args.include,
            exclude_globs=args.exclude,
            max_tokens=args.max_tokens,
            redact=not args.no_redact,
            use_gitignore=not args.no_gitignore,
        )
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.stats:
        print(f"ctxslice v{__version__} — {len(result.included)} file(s), ~{result.total_tokens:,} tokens")
        for f in sorted(result.included, key=lambda x: x.tokens, reverse=True):
            print(f"  {f.tokens:>7} tok  {f.lines:>5} lines  {f.rel_path}")
        if result.skipped_budget:
            print(f"Skipped (over budget): {len(result.skipped_budget)} file(s)")
        return 0

    if args.format == "xml":
        rendered = format_xml(result)
    elif args.format == "json":
        rendered = json.dumps(
            {
                "root": result.root,
                "total_tokens": result.total_tokens,
                "total_redactions": result.total_redactions,
                "files": [
                    {
                        "path": f.rel_path,
                        "tokens": f.tokens,
                        "lines": f.lines,
                        "redactions": f.redactions,
                    }
                    for f in result.included
                ],
                "skipped_budget": [
                    {"path": p, "tokens": t} for p, t in result.skipped_budget
                ],
            },
            indent=2,
        )
    else:
        rendered = format_markdown(result)

    if args.output:
        Path(args.output).write_text(rendered, encoding="utf-8")
        print(
            f"Wrote {args.output} ({len(result.included)} files, ~{result.total_tokens:,} tokens, "
            f"{result.total_redactions} redactions)"
        )
    else:
        print(rendered)

    if args.copy:
        if copy_to_clipboard(rendered):
            print("Copied bundle to clipboard.", file=sys.stderr)
        else:
            print("Warning: Could not access system clipboard.", file=sys.stderr)

    return 0
