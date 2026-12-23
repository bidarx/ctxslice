<p align="center">
  <img src="assets/logo.svg" alt="ctxslice logo" width="96" height="96">
</p>

# ctxslice

> Zero-dependency AI context packer with presets, git-tracked mode, estimated token budgeting, automatic secret redaction, and optional dark-mode Tkinter GUI.

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Dependencies: None](https://img.shields.io/badge/dependencies-zero-brightgreen.svg)](#installation)

<p align="center">
  <img src="assets/demo.gif" alt="ctxslice terminal demo" width="760">
</p>

**Product Site:** https://bidarx.github.io/ctxslice/

**ctxslice** packages a local repository into a clean Markdown or XML context bundle for LLMs using only the Python 3.10+ standard library.

> **Note on Token Estimates:** Token counts shown by `ctxslice` are fast heuristic approximations (not exact model-specific BPE counts) designed to keep bundles within approximate context budgets without heavy tokenizer dependencies.

## Installation

Use Python 3.10 or later in an activated virtual environment.

    git clone https://github.com/bidarx/ctxslice.git
    cd ctxslice
    python -m pip install .
    ctxslice --version

From a Git checkout, create a review bundle and verify that it parses.

    ctxslice . --git-tracked --preset review --format xml -o review.xml
    python -c "import xml.etree.ElementTree as ET; print(ET.parse('review.xml').getroot().attrib)"

XML output replaces unsupported control characters with U+FFFD. Directory traversal skips symbolic links and Windows reparse points, including junctions and some cloud placeholders. Inspect the bundle before sharing. Automatic redaction can miss secrets.

## Features

- **Context Presets (`--preset`)**: `minimal` (~8k est. tokens), `review` (~24k), `full` (~64k), `python`, and `web`.
- **Git-Tracked Mode (`--git-tracked`)**: Pack only files tracked by Git (`git ls-files`).
- **Automatic Secret Redaction** (on by default): Scrubs common API keys, tokens, and private key blocks before copying or exporting.
- **Large File Guard (`--max-file-kb`)**: Skips oversized files cleanly and reports them in the summary.
- **Directory Tree Export (`--tree-only`)** and **Clipboard Copy (`--copy`)**.
- **Optional Lightweight Dark-Mode GUI (`ctxslice --gui`)**: Built with stdlib Tkinter—live file checklist, bundle preview, copy, and export without affecting headless CLI usage.

## Quick Start

```bash
ctxslice . --preset review --git-tracked --copy
ctxslice . --tree-only
ctxslice . --format xml -o context.xml
ctxslice . --gui
```

## Comparison With Related Tools

| Capability | `ctxslice` | `repomix` | `code2prompt` |
|---|---|---|---|
| Runtime | Python 3.10+ stdlib (zero deps) | Node.js | Rust binary |
| Built-in secret redaction | Yes (default on) | Optional plugin/check | No |
| Token counting | Heuristic estimate | Exact tiktoken | Exact tiktoken |
| Optional local GUI | Yes (stdlib Tkinter) | Web UI | No |

## Before sharing a context bundle

- Use `--git-tracked` to narrow the input to tracked files; tracked files can still contain confidential information.
- Review the exported bundle before sending it to an external model, especially proprietary source code, internal URLs, and credentials not covered by automatic redaction.
- Start with the `minimal` preset when only a small portion of the repository is needed.

## FAQ & Known Limitations
- **Why are token counts approximate?** `ctxslice` intentionally avoids downloading tokenizer binaries or third-party packages so it stays zero-dependency and instant offline.
- **Does `--gui` work on headless Linux servers?** No; Tkinter requires a display server. The CLI works everywhere without Tkinter.

## Roadmap
- Custom `.ctxslice.json` per-project preset definitions.
- Optional diff-only context packing (`--git-diff`).

## License

MIT License — see [LICENSE](LICENSE).
