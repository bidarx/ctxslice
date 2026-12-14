"""Unit and CLI tests for ctxslice."""

from __future__ import annotations

import io
import json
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
        self.assertIn("README.md", tree)

    def test_redaction_scrubs_secrets(self) -> None:
        sample = "OPENAI=sk-proj-abcdefghijklmnopqrstuvwxyz123456\nGH=ghp_1234567890abcdefghijklmnopqrstuvwxyz\n"
        redacted, count = redact_text(sample)
        self.assertEqual(count, 2)
        self.assertNotIn("sk-proj-", redacted)
        self.assertNotIn("ghp_", redacted)
        self.assertIn("[REDACTED:OPENAI_KEY]", redacted)
        self.assertIn("[REDACTED:GITHUB_TOKEN]", redacted)

    def test_gitignore_binary_and_budget(self) -> None:
        (self.root / ".gitignore").write_text("ignored.txt\nsecret_dir/\n", encoding="utf-8")
        (self.root / "ignored.txt").write_text("should not be packed", encoding="utf-8")
        (self.root / "secret_dir").mkdir()
        (self.root / "secret_dir" / "x.py").write_text("nope", encoding="utf-8")
        (self.root / "binary.dat").write_bytes(b"\x00\x01\x02binary")
        (self.root / "a.py").write_text("x = 'sk-proj-abcdefghijklmnopqrstuvwxyz123456'\n", encoding="utf-8")
        (self.root / "b.py").write_text("word " * 500, encoding="utf-8")

        res = pack_directory(self.root, max_tokens=100, redact=True)
        included_paths = [f.rel_path for f in res.included]
        self.assertIn("a.py", included_paths)
        self.assertNotIn("ignored.txt", included_paths)
        self.assertNotIn("secret_dir/x.py", included_paths)
        self.assertNotIn("binary.dat", included_paths)
        self.assertEqual(res.total_redactions, 1)
        self.assertEqual([p for p, _ in res.skipped_budget], ["b.py"])
        a_file = next(f for f in res.included if f.rel_path == "a.py")
        self.assertNotIn("sk-proj-", a_file.content)

        md = format_markdown(res)
        self.assertIn("Skipped (Over Token Budget)", md)
        xml = format_xml(res)
        self.assertIn('<file path="a.py"', xml)

    def test_cli_json_and_stats(self) -> None:
        (self.root / "main.py").write_text("print('hello world')\n", encoding="utf-8")
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main([str(self.root), "--format", "json"])
        self.assertEqual(code, 0)
        data = json.loads(buf.getvalue())
        self.assertEqual(len(data["files"]), 1)

        buf2 = io.StringIO()
        with redirect_stdout(buf2):
            code2 = main([str(self.root), "--stats"])
        self.assertEqual(code2, 0)
        self.assertIn("main.py", buf2.getvalue())


if __name__ == "__main__":
    unittest.main()
