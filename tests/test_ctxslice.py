"""Unit and CLI tests for ctxslice v0.2.0."""

from __future__ import annotations

import io
import json
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from ctxslice.cli import main
from ctxslice.packer import build_tree, estimate_tokens, format_markdown, format_xml, pack_directory
from ctxslice.redact import redact_text


class TestCtxSlice(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_token_estimation_and_tree(self) -> None:
        self.assertEqual(estimate_tokens(""), 0)
        self.assertGreater(estimate_tokens("def hello(name: str) -> str:\n    return name\n"), 5)
        tree = build_tree(["src/app.py", "README.md"])
        self.assertIn("src", tree)
        self.assertIn("app.py", tree)

    def test_redaction_scrubs_secrets(self) -> None:
        sample = "OPENAI=sk-proj-abcdefghijklmnopqrstuvwxyz123456\nGH=ghp_1234567890abcdefghijklmnopqrstuvwxyz\n"
        redacted, count = redact_text(sample)
        self.assertEqual(count, 2)
        self.assertNotIn("sk-proj-", redacted)
        self.assertIn("[REDACTED:OPENAI_KEY]", redacted)

    def test_gitignore_large_file_and_budget(self) -> None:
        (self.root / ".gitignore").write_text("ignored.txt\nsecret_dir/\n", encoding="utf-8")
        (self.root / "ignored.txt").write_text("nope", encoding="utf-8")
        (self.root / "secret_dir").mkdir()
        (self.root / "secret_dir" / "x.py").write_text("nope", encoding="utf-8")
        (self.root / "binary.dat").write_bytes(b"\x00\x01\x02binary")
        (self.root / "a.py").write_text("x = 'sk-proj-abcdefghijklmnopqrstuvwxyz123456'\n", encoding="utf-8")
        (self.root / "b.py").write_text("word " * 500, encoding="utf-8")
        (self.root / "huge.txt").write_text("A" * 5000, encoding="utf-8")

        res = pack_directory(self.root, max_tokens=100, max_file_bytes=3500, redact=True)
        included_paths = [f.rel_path for f in res.included]
        self.assertIn("a.py", included_paths)
        self.assertNotIn("ignored.txt", included_paths)
        self.assertNotIn("binary.dat", included_paths)
        self.assertEqual([p for p, _ in res.skipped_large], ["huge.txt"])
        self.assertEqual([p for p, _ in res.skipped_budget], ["b.py"])
        self.assertIn("Skipped (Exceeds Max File Size)", format_markdown(res))
        self.assertIn('estimated_tokens="', format_xml(res))

    def test_presets_tree_only_and_git_tracked(self) -> None:
        (self.root / "app.py").write_text("print('hi')\n", encoding="utf-8")
        (self.root / "notes.txt").write_text("untracked\n", encoding="utf-8")

        res_py = pack_directory(self.root, preset="python")
        self.assertEqual([f.rel_path for f in res_py.included], ["app.py"])

        subprocess.run(["git", "init"], cwd=str(self.root), check=True, capture_output=True)
        subprocess.run(["git", "add", "app.py"], cwd=str(self.root), check=True, capture_output=True)

        res_git = pack_directory(self.root, git_tracked_only=True)
        self.assertEqual([f.rel_path for f in res_git.included], ["app.py"])

        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main([str(self.root), "--tree-only", "--git-tracked"])
        self.assertEqual(code, 0)
        self.assertIn("app.py", buf.getvalue())
        self.assertNotIn("notes.txt", buf.getvalue())

    def test_cli_json_and_stats(self) -> None:
        (self.root / "main.py").write_text("print('hello world')\n", encoding="utf-8")
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main([str(self.root), "--format", "json"])
        self.assertEqual(code, 0)
        data = json.loads(buf.getvalue())
        self.assertIn("token_estimate_note", data)
        self.assertEqual(len(data["files"]), 1)

    def test_gitignore_negation_anchoring_fence_escaping_and_validation(self) -> None:
        (self.root / ".gitignore").write_text("*.log\n!important.log\n/root_only.txt\n", encoding="utf-8")
        (self.root / "debug.log").write_text("drop", encoding="utf-8")
        (self.root / "important.log").write_text("keep me", encoding="utf-8")
        (self.root / "root_only.txt").write_text("ignore at root", encoding="utf-8")
        sub = self.root / "nested"
        sub.mkdir()
        (sub / "root_only.txt").write_text("keep nested", encoding="utf-8")
        (self.root / "doc.md").write_text("Example:\n```python\nprint(1)\n```\n", encoding="utf-8")

        res = pack_directory(self.root)
        paths = [f.rel_path for f in res.included]
        self.assertIn("important.log", paths)
        self.assertNotIn("debug.log", paths)
        self.assertNotIn("root_only.txt", paths)
        self.assertIn("nested/root_only.txt", paths)

        md = format_markdown(res)
        self.assertIn("````markdown", md)

        with self.assertRaises(ValueError):
            pack_directory(self.root, max_tokens=0)
        with self.assertRaises(ValueError):
            pack_directory(self.root, max_file_bytes=-10)


if __name__ == "__main__":
    unittest.main()
