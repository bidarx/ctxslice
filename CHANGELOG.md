# Changelog

## [0.2.2] - Unreleased

- Skip linked directories, including Windows junctions and linked parents of tracked files.
- Escape XML attributes, preserve file text without added line breaks and replace characters forbidden by XML 1.0. Write UTF-8 XML to pipes on Windows.

## [0.2.1] - 2026-12-16
### Fixed
- Replaced rglob with pruned os.walk(..., followlinks=False) to skip node_modules/.git early and prevent symlink escapes.
- Added .gitignore !negation and root-anchored /path rule support.
- Added dynamic Markdown backtick fence escaping for .md files containing code blocks.
- Configured ruff, mypy --strict, and optional [dev] dependencies (zero runtime dependencies preserved).

## [0.2.0] - 2026-12-14
### Added
- Built-in context presets (`--preset minimal|review|full|python|web`).
- `--git-tracked` mode using `git ls-files` to pack only repository-tracked files.
- `--tree-only` directory tree export mode.
- `--max-file-kb` large-file guard with explicit skipped-file reporting.
- Optional lightweight dark-mode Tkinter GUI (`ctxslice --gui`) with live file selection, preview, copy, and export.
- Explicit heuristic token-estimation disclaimers in all output formats.
- Project logo (`assets/logo.svg`) and package-build CI job.

## [0.1.0] - 2026-12-14
### Added
- Initial release with `.gitignore` support, binary filtering, token budgeting, secret redaction, Markdown/XML/JSON output, `--stats`, and `--copy`.
