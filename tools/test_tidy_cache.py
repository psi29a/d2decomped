#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""tools/tidy-cache.py: a clean run is skipped next time; any change clang-tidy could see runs it again.

    python3 tools/test_tidy_cache.py

A fake clang-tidy counts its runs and prints a finding when the source holds
FINDING; the source is preprocessed by the compile command's own compiler.
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parent / "tidy-cache.py"
FAKE = """#!/bin/sh
[ "$1" = "--version" ] && { echo "fake tidy 1"; exit 0; }
for last; do :; done
echo run >> "$(dirname "$0")/runs"
grep -q FINDING "$last" && { echo "$last:1:1: warning: a finding [fake]"; exit 1; }
exit 0
"""


@unittest.skipUnless(shutil.which("c++"), "no C++ compiler")
class TidyCacheTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        (self.root / "bin").mkdir()
        self.tidy = self.root / "bin" / "clang-tidy"
        self.tidy.write_text(FAKE)
        self.tidy.chmod(0o755)
        (self.root / "build").mkdir()
        self.source, self.header = self.root / "unit.cpp", self.root / "unit.hpp"
        self.header.write_text("int value();\n")
        self.source.write_text('#include "unit.hpp"\nint value() { return 1; }\n')
        command = {"directory": str(self.root / "build"), "file": str(self.source),
                   "command": f"c++ -I{self.root} -c {self.source} -o unit.o"}
        (self.root / "build" / "compile_commands.json").write_text(json.dumps([command]))

    def tidy_runs(self):
        """Run the tool once; return its exit code and how many times clang-tidy has run so far."""
        run = subprocess.run([sys.executable, str(TOOL), "--cache", str(self.root / "cache"), "--clang-tidy", str(self.tidy),
                              "-p", str(self.root / "build"), "--quiet", str(self.source)], capture_output=True, check=False)
        runs = self.root / "bin" / "runs"
        return run.returncode, len(runs.read_text().splitlines()) if runs.exists() else 0

    def test_clean_run_is_skipped_next_time(self):
        self.assertEqual(self.tidy_runs(), (0, 1))
        self.assertEqual(self.tidy_runs(), (0, 1))

    def test_a_header_change_runs_again(self):
        self.tidy_runs()
        self.header.write_text("int value();\nint other();\n")
        self.assertEqual(self.tidy_runs(), (0, 2))

    def test_a_comment_change_runs_again(self):
        self.tidy_runs()
        self.source.write_text('#include "unit.hpp"\nint value() { return 1; }  // NOLINT\n')
        self.assertEqual(self.tidy_runs(), (0, 2))

    def test_a_finding_is_never_recorded(self):
        self.source.write_text('#include "unit.hpp"\nint value() { return 1; }  // FINDING\n')
        self.assertEqual(self.tidy_runs(), (1, 1))
        self.assertEqual(self.tidy_runs(), (1, 2))

    def test_a_file_without_a_compile_command_always_runs(self):
        (self.root / "build" / "compile_commands.json").write_text("[]")
        self.assertEqual(self.tidy_runs(), (0, 1))
        self.assertEqual(self.tidy_runs(), (0, 2))


if __name__ == "__main__":
    unittest.main()
