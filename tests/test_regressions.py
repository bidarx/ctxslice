import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from xml.etree import ElementTree

from ctxslice.packer import PackedFile, PackResult, format_xml, pack_directory


class XmlTests(unittest.TestCase):
    def test_round_trip(self):
        path = 'a"b&<.txt'
        result = PackResult('root"name', [PackedFile(path, 'x<&>\x0b\x1b', 1, 1, 5)])
        tree = ElementTree.fromstring(format_xml(result))
        self.assertEqual(tree.get("root"), 'root"name')
        self.assertEqual(tree[0].get("path"), path)
        self.assertEqual(tree[0].text, "x<&>\ufffd\ufffd")

    def test_cli_xml(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "notes.txt"
            src.write_bytes(b"a\x0bb")
            data = subprocess.check_output([sys.executable, "-m", "ctxslice", tmp, "--format", "xml"])
            self.assertEqual(ElementTree.fromstring(data)[0].text, "a\ufffdb")


class LinkedDirectoryTests(unittest.TestCase):
    def test_external_directory_is_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            outside = Path(tmp) / "private"
            outside.mkdir()
            (outside / "notes.txt").write_text("outside")
            link = root / "linked"
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            link.mkdir()
            tracked = link / "notes.txt"
            tracked.write_text("original")
            subprocess.run(["git", "add", "linked/notes.txt"], cwd=root, check=True)
            tracked.unlink()
            link.rmdir()
            if os.name == "nt":
                subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(outside)], check=True)
            else:
                link.symlink_to(outside, target_is_directory=True)
            for git_only in (True, False):
                result = pack_directory(root, git_tracked_only=git_only)
                self.assertEqual(result.included, [])
                self.assertTrue(result.skipped_symlinks)
