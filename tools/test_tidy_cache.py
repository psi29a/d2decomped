#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""tools/tidy-cache.py: a clean run or one with findings is skipped next time, its result given back; any change
clang-tidy could see runs it again.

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
grep -q FINDING "$last" && { echo "$last:1:1: warning: a finding [fake]"; echo "1 warning generated." >&2; exit 1; }
grep -q CRASH "$last" && { echo "a stack dump" >&2; exit 139; }
grep -q STDERR "$last" && echo "a profile" >&2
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

    def command(self, flags, extra=""):
        """Write the compile database with one entry per flag set."""
        entries = [{"directory": str(self.root / "build"), "file": str(self.source),
                    "command": f"c++ -I{self.root} {flag} -c {self.source} -o unit.o"} for flag in flags]
        (self.root / "build" / "compile_commands.json").write_text(json.dumps(entries))

    def tidy_runs(self, *extra):
        """Run the tool once; return its exit code and how many times clang-tidy has run so far."""
        return self.tidy_run(*extra)[:2]

    def tidy_run(self, *extra):
        """Run the tool once; its exit code, clang-tidy's runs so far, its stdout and stderr."""
        run = subprocess.run([sys.executable, str(TOOL), "--cache", str(self.root / "cache"), "--clang-tidy", str(self.tidy),
                              "-p", str(self.root / "build"), "--quiet", *extra, str(self.source)], capture_output=True, text=True, check=False)
        runs = self.root / "bin" / "runs"
        return run.returncode, len(runs.read_text().splitlines()) if runs.exists() else 0, run.stdout, run.stderr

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

    def test_a_finding_is_given_back_next_time(self):
        self.source.write_text('#include "unit.hpp"\nint value() { return 1; }  // FINDING\n')
        first = self.tidy_run()
        self.assertEqual(first[:2], (1, 1))
        self.assertIn("warning: a finding [fake]", first[2])
        self.assertEqual(self.tidy_run(), (1, 1, first[2], first[3]))   # not run: its output and exit code as they were

    def test_a_fixed_finding_runs_again(self):
        self.source.write_text('#include "unit.hpp"\nint value() { return 1; }  // FINDING\n')
        self.tidy_runs()
        self.source.write_text('#include "unit.hpp"\nint value() { return 1; }\n')
        self.assertEqual(self.tidy_runs(), (0, 2))

    def test_a_marker_cut_short_runs_again(self):
        self.source.write_text('#include "unit.hpp"\nint value() { return 1; }  // FINDING\n')
        self.tidy_runs()
        [marker] = [path for path in (self.root / "cache").rglob("*") if path.is_file()]
        marker.write_text(marker.read_text()[:10])
        self.assertEqual(self.tidy_runs(), (1, 2))
        self.assertEqual(self.tidy_runs(), (1, 2))

    def test_a_crash_is_never_recorded(self):
        self.source.write_text('#include "unit.hpp"\nint value() { return 1; }  // CRASH\n')
        self.assertEqual(self.tidy_runs(), (139, 1))
        self.assertEqual(self.tidy_runs(), (139, 2))

    def test_a_comment_in_a_macro_definition_runs_again(self):
        self.header.write_text("#define DECLARE int ab = 0;  // NOLINT(readability-identifier-length)\nint value();\n")
        self.tidy_runs()
        self.header.write_text("#define DECLARE int ab = 0;\nint value();\n")
        self.assertEqual(self.tidy_runs(), (0, 2))

    def test_compile_flags_are_in_the_key(self):
        self.command(["-Wno-conversion"])
        self.tidy_runs()
        self.command(["-Wconversion"])
        self.assertEqual(self.tidy_runs(), (0, 2))

    def test_every_compile_entry_counts(self):
        (self.root / "second.hpp").write_text("int second();\n")
        self.source.write_text('#include "unit.hpp"\n#ifdef SECOND\n#include "second.hpp"\n#endif\nint value() { return 1; }\n')
        self.command(["", "-DSECOND"])
        self.tidy_runs()
        (self.root / "second.hpp").write_text("int second();\nint third();\n")
        self.assertEqual(self.tidy_runs(), (0, 2))

    def test_extra_args_reach_the_preprocessing(self):
        (self.root / "extra.hpp").write_text("int extra();\n")
        self.source.write_text('#include "unit.hpp"\n#ifdef EXTRA\n#include "extra.hpp"\n#endif\nint value() { return 1; }\n')
        self.tidy_runs("--extra-arg=-DEXTRA")
        (self.root / "extra.hpp").write_text("int extra();\nint more();\n")
        self.assertEqual(self.tidy_runs("--extra-arg=-DEXTRA"), (0, 2))

    def test_a_config_files_contents_are_in_the_key(self):
        config = self.root / "custom.yaml"
        config.write_text("Checks: '-*'\n")
        self.tidy_runs(f"--config-file={config}")
        config.write_text("Checks: '-*,readability-identifier-length'\n")
        self.assertEqual(self.tidy_runs(f"--config-file={config}"), (0, 2))

    def test_output_on_stderr_is_never_recorded(self):
        self.source.write_text('#include "unit.hpp"\nint value() { return 1; }  // STDERR\n')
        self.tidy_runs()
        self.assertEqual(self.tidy_runs(), (0, 2))

    def test_no_database_always_runs(self):
        (self.root / "build" / "compile_commands.json").unlink()
        self.assertEqual(self.tidy_runs(), (0, 1))
        self.assertEqual(self.tidy_runs(), (0, 2))

    def test_a_file_without_a_compile_command_always_runs(self):
        (self.root / "build" / "compile_commands.json").write_text("[]")
        self.assertEqual(self.tidy_runs(), (0, 1))
        self.assertEqual(self.tidy_runs(), (0, 2))


if __name__ == "__main__":
    unittest.main()
