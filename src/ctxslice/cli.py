"""Command-line interface for ctxslice."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Sequence

from ctxslice import __version__
from ctxslice.packer import PRESETS, build_tree, format_markdown, format_xml, pack_directory


def copy_to_clipboard(text: str) -> bool:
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
        description="Pack a codebase into an estimated-token-budgeted, secret-redacted LLM context bundle.",
    )
    parser.add_argument("--version", action="version", version=f"ctxslice {__version__}")
    parser.add_argument("path", nargs="?", default=".", help="Directory or file to pack (default: .).")
    parser.add_argument("-o", "--output", help="Write bundle to a file instead of stdout.")
    parser.add_argument("--format", choices=("markdown", "xml", "json"), default="markdown")
    parser.add_argument("--preset", choices=tuple(PRESETS.keys()), default=None, help="Context preset.")
    parser.add_argument("--max-tokens", type=int, default=None, help="Maximum estimated token budget.")
    parser.add_argument("--max-file-kb", type=int, default=500, help="Skip files larger than N KB (default: 500).")
    parser.add_argument("--include", action="append", default=[], help="Glob pattern to include (repeatable).")
    parser.add_argument("--exclude", action="append", default=[], help="Glob pattern to exclude (repeatable).")
    parser.add_argument("--git-tracked", action="store_true", help="Only include git-tracked files.")
    parser.add_argument("--tree-only", action="store_true", help="Output directory tree only.")
    parser.add_argument("--no-redact", action="store_true", help="Disable automatic secret redaction.")
    parser.add_argument("--no-gitignore", action="store_true", help="Do not read .gitignore.")
    parser.add_argument("--stats", action="store_true", help="Print per-file estimated token summary only.")
    parser.add_argument("--copy", action="store_true", help="Copy generated output to clipboard.")
    parser.add_argument("--gui", action="store_true", help="Launch lightweight dark-mode Tkinter GUI.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.gui:
        from ctxslice.gui import launch_gui

        return launch_gui(args.path)

    try:
        result = pack_directory(
            args.path,
            include_globs=args.include,
            exclude_globs=args.exclude,
            max_tokens=args.max_tokens,
            max_file_bytes=args.max_file_kb * 1024,
            redact=not args.no_redact,
            use_gitignore=not args.no_gitignore,
            git_tracked_only=args.git_tracked,
            preset=args.preset,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.tree_only:
        tree_text = build_tree([f.rel_path for f in result.included])
        if args.output:
            try:
                Path(args.output).write_text(tree_text + "\n", encoding="utf-8")
            except OSError as exc:
                print(f"Error writing {args.output}: {exc}", file=sys.stderr)
                return 2
        else:
            print(tree_text)
        if args.copy:
            copy_to_clipboard(tree_text)
        return 0

    if args.stats:
        print(
            f"ctxslice v{__version__} — {len(result.included)} file(s), "
            f"~{result.total_tokens:,} estimated tokens (heuristic)"
        )
        for f in sorted(result.included, key=lambda x: x.estimated_tokens, reverse=True):
            print(f"  ~{f.estimated_tokens:>6} tok  {f.lines:>5} lines  {f.rel_path}")
        if result.skipped_budget:
            print(f"Skipped (over budget): {len(result.skipped_budget)} file(s)")
        if result.skipped_large:
            print(f"Skipped (exceeds {args.max_file_kb} KB): {len(result.skipped_large)} file(s)")
        return 0

    if args.format == "xml":
        rendered = format_xml(result)
    elif args.format == "json":
        rendered = json.dumps(
            {
                "root": result.root,
                "estimated_tokens": result.total_tokens,
                "token_estimate_note": "Heuristic approximation, not an exact model tokenizer count.",
                "total_redactions": result.total_redactions,
                "files": [
                    {
                        "path": f.rel_path,
                        "estimated_tokens": f.estimated_tokens,
                        "lines": f.lines,
                        "size_bytes": f.size_bytes,
                        "redactions": f.redactions,
                    }
                    for f in result.included
                ],
                "skipped_budget": [{"path": p, "estimated_tokens": t} for p, t in result.skipped_budget],
                "skipped_large": [{"path": p, "size_bytes": s} for p, s in result.skipped_large],
            },
            indent=2,
        )
    else:
        rendered = format_markdown(result)

    if args.output:
        try:
            Path(args.output).write_text(rendered, encoding="utf-8")
        except OSError as exc:
            print(f"Error writing {args.output}: {exc}", file=sys.stderr)
            return 2
        print(
            f"Wrote {args.output} ({len(result.included)} files, ~{result.total_tokens:,} est. tokens, "
            f"{result.total_redactions} redactions)"
        )
    else:
        if args.format == "xml" and hasattr(sys.stdout, "buffer"):
            sys.stdout.buffer.write(rendered.encode("utf-8"))
        else:
            print(rendered)

    if args.copy:
        if copy_to_clipboard(rendered):
            print("Copied bundle to clipboard.", file=sys.stderr)
        else:
            print("Warning: Could not access system clipboard.", file=sys.stderr)

    return 0
