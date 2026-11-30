# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with: python3 -m unittest tools/test_coverity.py (no Coverity credentials needed)"""
import contextlib
import importlib.util
import io
import subprocess
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("coverity", Path(__file__).with_name("coverity.py"))
coverity = importlib.util.module_from_spec(spec)
spec.loader.exec_module(coverity)


class SourceLineTests(unittest.TestCase):
    def test_the_line_as_the_scan_read_it(self):
        with tempfile.TemporaryDirectory() as directory:
            def git(*args):
                return subprocess.run(["git", "-C", directory, *args], check=True, capture_output=True, text=True).stdout
            git("init", "-q", "-b", "main")
            path = Path(directory, "tests/test_a.cpp")
            path.parent.mkdir()
            path.write_text("int main() try {\n    push_back(foe);\n")
            git("add", "-A")
            git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "scanned")
            scanned = git("rev-parse", "HEAD").strip()
            path.write_text("int main() try {\n    // moved\n    push_back(std::move(foe));\n")   # main moved on
            saved, coverity.REPO = coverity.REPO, Path(directory)
            try:
                self.assertEqual(coverity.source_line("/tests/test_a.cpp", "2", scanned), f"at {scanned[:9]}: push_back(foe);")
                self.assertTrue(coverity.source_line("/tests/test_a.cpp", "2", "0" * 40).endswith(": // moved"))
                self.assertTrue(coverity.source_line("/tests/test_a.cpp", "2").startswith("in this checkout"))
                self.assertEqual(coverity.source_line("/tests/test_a.cpp", ""), "(no line)")
                self.assertEqual(coverity.source_line("/tests/gone.cpp", "1"), "(not in this checkout)")
            finally:
                coverity.REPO = saved


class BuildLogTests(unittest.TestCase):
    def test_crashes_and_dropped_functions(self):
        log = ('WARNING: cov-emit returned with signal 11 (SIGSEGV) for file /home/runner/work/d2decomped/d2decomped/apps/d2d/main.cpp (TU 154)\n'
               '"/home/runner/work/d2decomped/d2decomped/components/rules/ai/thinks.cpp",\n'
               '          line 22: warning #1563: function "d2d::rules::think_row" not emitted,\n'
               '          consider modeling it\n')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "build-log.txt")
            path.write_text(log)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                coverity.build_log(str(path))
        self.assertIn("1 files the front end crashed on", out.getvalue())
        self.assertIn("  apps/d2d/main.cpp  (SIGSEGV)", out.getvalue())
        self.assertIn("  d2d::rules::think_row  components/rules/ai/thinks.cpp:22  x1", out.getvalue())


if __name__ == "__main__":
    unittest.main()
