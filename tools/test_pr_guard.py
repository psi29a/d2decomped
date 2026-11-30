# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with: python3 -m unittest tools/test_pr_guard.py"""
import importlib.util
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("pr_guard", Path(__file__).with_name("pr_guard.py"))
pr_guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pr_guard)


class GuardTests(unittest.TestCase):
    def run_guard(self, files, labels=(), at_base=False):
        """Commit an empty base, then `files` on top (a str: a symlink to it); return (fails, warns).

        at_base: leave the working tree at the base, as CI does (it checks out the
        base and fetches the PR head only as data), and check the head by hash.
        """
        with tempfile.TemporaryDirectory() as directory:
            def git(*args, data=None):
                return subprocess.run(["git", "-C", directory, *args], check=True, capture_output=True, input=data).stdout
            git("init", "-q", "-b", "main")
            git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "base")
            for name, data in files.items():
                if isinstance(data, bytes):
                    path = Path(directory, name)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
            git("add", "-A")
            # A symlink only in the index (mode 120000): Windows needs a privilege for a real one.
            for name, data in files.items():
                if isinstance(data, str):
                    blob = git("hash-object", "-w", "--stdin", data=data.encode()).decode().strip()
                    git("update-index", "--add", "--cacheinfo", f"120000,{blob},{name}")
            git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "change")
            head = "HEAD"
            if at_base:
                git("branch", "pr")
                git("checkout", "-q", "main~1")
                head = "pr"
            cwd = os.getcwd()
            os.chdir(directory)
            try:
                fails, warns, _ = pr_guard.check("main~1", set(labels), {0x45c3e0: 0x40}, head)
            finally:
                os.chdir(cwd)
            return fails, warns

    def test_true_evidence_passes(self):
        fails, warns = self.run_guard({"docs/a.md": b"FUN_0045c3e0 and the table at 0x731d00\n"})
        self.assertEqual((fails, warns), ([], []))

    def test_impossible_addresses_fail(self):
        fails, _ = self.run_guard({"docs/a.md": b"FUN_00731d00 (in .data) and 0x6cbf00 (no section)\n"})
        self.assertEqual(len(fails), 2)

    def test_unknown_entry_warns(self):
        fails, warns = self.run_guard({"docs/a.md": b"FUN_00401234\n"})
        self.assertEqual((len(fails), len(warns)), (0, 1))

    def test_a_function_inside_another_body_fails(self):
        fails, warns = self.run_guard({"docs/a.md": b"FUN_0045c3f0, but LAB_0045c3f0 is fine\n"})
        self.assertEqual((len(fails), len(warns)), (1, 0))
        self.assertIn("inside FUN_0045c3e0", fails[0])

    def test_a_split_body_holds_its_tail_and_not_its_gap(self):
        entries = {0x401000: 0x28, 0x401040: 0x10}
        split = {0x401000: [(0x401000, 0x40101f), (0x401060, 0x401067)]}
        self.assertEqual(pr_guard.body_holding(0x401064, entries, split), 0x401000)
        self.assertIsNone(pr_guard.body_holding(0x401024, entries, split))
        self.assertEqual(pr_guard.body_holding(0x401045, entries, split), 0x401040)

    def test_plan_edit_warns(self):
        fails, warns = self.run_guard({"docs/PLAN.md": b"status\n"})
        self.assertEqual((len(fails), len(warns)), (0, 1))
        self.assertIn("PLAN.md", warns[0])

    def test_binary_outside_assets_fails(self):
        fails, _ = self.run_guard({"components/x.bin": b"\x00\x01\x02MZ", "assets/icon/i.png": b"\x89PNG\x00"})
        self.assertEqual(len(fails), 1)
        self.assertIn("components/x.bin", fails[0])

    def test_a_symlink_fails(self):
        fails, _ = self.run_guard({"tools/emu/.venv": "/home/someone/emu/.venv"})
        self.assertEqual(len(fails), 1)
        self.assertIn("symlink", fails[0])

    def test_local_only_files_fail_even_as_text(self):
        fails, _ = self.run_guard({"docs/research/re/game-strings.tsv": b"address\tlength\tvalue\n",
                                   "docs/research/re/drlg.c": b"int x;\n"})
        self.assertEqual(len(fails), 2)

    def test_an_http_client_with_a_variable_url_needs_the_label(self):
        fails, _ = self.run_guard({"tools/fetch.py": b'requests.get(os.environ["SOURCE_URL"])\n'})
        self.assertEqual(len(fails), 1)

    def test_a_cited_tool_must_be_in_the_tree(self):
        fails, _ = self.run_guard({"components/x.hpp": b"// tools/emu/gone.py and tools/emu/here.py check it\n",
                                   "tools/emu/here.py": b"print()\n"})
        self.assertEqual(len(fails), 1)
        self.assertIn("tools/emu/gone.py", fails[0])

    def test_a_tool_the_pr_adds_and_cites_passes_from_the_base_checkout(self):
        files = {"components/x.hpp": b"// tools/emu/x.py checks it\n", "tools/emu/x.py": b"print()\n"}
        fails, _ = self.run_guard(files, at_base=True)
        self.assertEqual(fails, [])

    def test_a_tool_in_neither_tree_fails_from_the_base_checkout(self):
        fails, _ = self.run_guard({"components/x.hpp": b"// tools/emu/gone.py checks it\n"}, at_base=True)
        self.assertEqual(len(fails), 1)
        self.assertIn("tools/emu/gone.py", fails[0])

    def test_a_test_main_must_catch(self):
        fails, _ = self.run_guard({"tests/test_a.cpp": b"int main() {\n    return 0;\n}\n"})
        self.assertEqual(len(fails), 1)
        self.assertIn("main doesn't catch", fails[0])
        caught = b"int main(int argc, char** argv) try {\n    return 0;\n} catch (const std::exception& error) {\n    return 1;\n}\n"
        fails, _ = self.run_guard({"tests/game/test_b.cpp": caught, "components/x.cpp": b"int main() {\n}\n"})
        self.assertEqual(fails, [])

    def test_a_range_list_names_each_element_type(self):
        bare = b"for (auto [x, y] : { std::pair{ 0, 1 }, { 1, 0 } }) {}\n"
        fails, _ = self.run_guard({"components/a.cpp": bare, "tests/b.cpp": b"for (const Expected one : { Expected{ 0, 1 }, { 2, 3 } }) {}\n"})
        self.assertEqual(len(fails), 2)
        typed = (b"for (auto [x, y] : { std::pair{ 0, 1 }, std::pair{ 1, 0 } }) {}\n"
                 b"for (auto [act, checks] : { std::pair{ 1, Checks{ { { 2, 3 } } } }, std::pair{ 2, Checks{} } }) {}\n")
        fails, _ = self.run_guard({"components/a.cpp": typed, "docs/a.md": bare})
        self.assertEqual(fails, [])

    def test_risky_code_needs_the_label(self):
        files = {"components/x.cpp": b'auto h = InternetOpen("x");\n', ".github/workflows/w.yml": b"on: push\n"}
        fails, _ = self.run_guard(files)
        self.assertEqual(len(fails), 2)
        fails, _ = self.run_guard(files, labels=["security-reviewed"])
        self.assertEqual(fails, [])


if __name__ == "__main__":
    unittest.main()
