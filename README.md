# ctxslice

> Zero-dependency AI context packer with `.gitignore` awareness, strict token budgeting, and automatic secret redaction.

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Dependencies: None](https://img.shields.io/badge/dependencies-zero-brightgreen.svg)](#installation)

**ctxslice** packages a local repository or directory into a clean, LLM-ready **Markdown** or **XML** bundle without pulling in Node.js, Rust, or third-party packages. It automatically respects `.gitignore`, skips binaries and lockfiles, scrubs leaked API keys before they ever reach a prompt, and enforces an optional `--max-tokens` budget.

## Features

- **Zero Dependencies**: Pure Python 3.10+ standard library.
- **Automatic Secret Redaction** (on by default): Replaces OpenAI, Anthropic, GitHub, AWS, Google, Slack, Stripe, Bearer tokens, and private key blocks with `[REDACTED:<TYPE>]`.
- **Token Budgeting (`--max-tokens`)**: Keeps bundles inside your target context window and lists any skipped files clearly.
- **`.gitignore` & Binary Aware**: Skips `.git`, `node_modules`, lockfiles, build artifacts, and binary files automatically.
- **Flexible Outputs**: `markdown`, `xml`, `json` metadata, `--stats` breakdown, `-o` file export, or `--copy` directly to your OS clipboard.

## Installation

```bash
pip install .
```

Or run directly without installing:

```bash
PYTHONPATH=src python -m ctxslice --help
```

## Usage Examples

### Inspect per-file token usage
```bash
ctxslice . --stats
```

### Pack a project under a 16,000-token budget and copy to clipboard
```bash
ctxslice . --max-tokens 16000 --copy
```

### Export XML bundle for only Python files
```bash
ctxslice src --include "*.py" --format xml -o context.xml
```

### Example `--stats` Output
```text
ctxslice v0.1.0 — 4 file(s), ~1,240 tokens
      512 tok    148 lines  src/ctxslice/packer.py
      310 tok     98 lines  src/ctxslice/cli.py
      245 tok     79 lines  src/ctxslice/ignore.py
      173 tok     44 lines  src/ctxslice/redact.py
```

## Development & Testing

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

## License

MIT License — see [LICENSE](LICENSE).
