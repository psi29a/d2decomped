# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with: python3 -m unittest tools/test_gaps.py"""
import importlib.util
import os
import runpy
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("gaps", Path(__file__).with_name("gaps.py"))
gaps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gaps)


class GapsTests(unittest.TestCase):
    def test_addresses_in_every_spelling(self):
        text = "FUN_005005b0, LAB_00589aa0, 0x4b35b0, 0x0045c3e0, 00675360; not 0x10, 12345678 or 0x6e55a01"
        self.assertEqual(gaps.addresses(text), [0x5005b0, 0x589aa0, 0x4b35b0, 0x45c3e0, 0x675360])

    def test_credits_merge_one_person_under_several_names(self):
        def row(login, commits=0, reported=0, traced=0):
            return {"login": login, "commits": commits, "reported": reported, "traced": traced}
        people = {"Bret Curtis": row("psi29a", 30), "psi29a": row("psi29a", 1),            # one login
                  "DK": row("dvkorolev", 7), "dvkorolev": row(None, reported=14),          # trailer = login
                  "CascaMori": row("CascaMori", 47), "Casca Mori": row(None, reported=3),  # spaces, case
                  "Dravis": row(None, 5), "Chuck": row(None, 4)}                           # no match: kept
        merged = sorted(gaps.merge_people(people).values(), key=lambda person: person["name"])
        self.assertEqual([(person["name"], person["login"], person["commits"], person["reported"]) for person in merged],
                         [("Bret Curtis", "psi29a", 31, 0), ("CascaMori", "CascaMori", 47, 3), ("Chuck", None, 4, 0),
                          ("DK", "dvkorolev", 7, 14), ("Dravis", None, 5, 0)])

    def test_credits_a_login_beats_an_author_name_spelled_like_it(self):
        def row(login, commits=0, reported=0):
            return {"login": login, "commits": commits, "reported": reported, "traced": 0}
        # Author "bob" is alice's account; a later person's login is bob; "Reported-by: bob" is that person.
        people = {"bob": row("alice", 5), "Robert": row("bob", 1), "Bob": row(None, reported=2)}
        merged = {person["login"]: person for person in gaps.merge_people(people).values()}
        self.assertEqual((merged["alice"]["commits"], merged["alice"]["reported"]), (5, 0))
        self.assertEqual((merged["bob"]["commits"], merged["bob"]["reported"]), (1, 2))

    def test_holding_maps_an_address_inside_a_body(self):
        funcs = gaps.Functions([(0x401000, "FUN_00401000", 0x20), (0x401040, "FUN_00401040", 0x10)])
        self.assertEqual(funcs.holding(0x401000), 0x401000)
        self.assertEqual(funcs.holding(0x40101f), 0x401000)
        self.assertIsNone(funcs.holding(0x401020))  # the gap between them
        self.assertIsNone(funcs.holding(0x400fff))

    def test_holding_follows_a_split_body(self):
        # FUN_00401000's tail sits past FUN_00401040 (game-ranges.tsv), its gap belongs to no one.
        funcs = gaps.Functions([(0x401000, "FUN_00401000", 0x28), (0x401040, "FUN_00401040", 0x10)],
                               {0x401000: [(0x401000, 0x40101f), (0x401060, 0x401067)]})
        self.assertEqual(funcs.holding(0x401010), 0x401000)
        self.assertIsNone(funcs.holding(0x401024))    # a run of `size` from the entry would have held it
        self.assertEqual(funcs.holding(0x401045), 0x401040)
        self.assertEqual(funcs.holding(0x401064), 0x401000)
        self.assertIsNone(funcs.holding(0x401068))

    def test_holding_prefers_a_split_range_to_an_inferred_run(self):
        # 1.14d's FUN_00688718 holds 006987ee-006987fa, where FUN_006987ee's own 13 bytes also
        # lie: the split range wins, as pr_guard.body_holding has it.
        funcs = gaps.Functions([(0x688718, "FUN_00688718", 145), (0x6987ee, "FUN_006987ee", 13)],
                               {0x688718: [(0x688718, 0x6887a8), (0x6987ee, 0x6987fa)]})
        self.assertEqual(funcs.holding(0x6987f0), 0x688718)
        self.assertEqual(funcs.holding(0x688720), 0x688718)

    def test_holding_keeps_an_entry_inside_a_split_range(self):
        # FUN_006987ee, the x87 exit, is its own entry although cos's split ranges hold its bytes.
        funcs = gaps.Functions([(0x688718, "FUN_00688718", 145), (0x6987ee, "FUN_006987ee", 13)],
                               {0x688718: [(0x688718, 0x6887a8), (0x6987ee, 0x6987fa)]})
        self.assertEqual(funcs.holding(0x6987ee), 0x6987ee)
        self.assertEqual(funcs.holding(0x6987f0), 0x688718)

    def test_level_by_path(self):
        self.assertEqual(gaps.level("tools/emu/drlg.py"), 3)
        self.assertEqual(gaps.level("components/game/ai.hpp"), 2)
        self.assertEqual(gaps.level("apps/whisper/hooks.cpp"), 1)
        self.assertEqual(gaps.level("docs/research/re/drlg.md"), 1)
        self.assertEqual(gaps.level("tools/emu/README.md"), 1)
        self.assertEqual(gaps.level("tests/README.md"), 1)

    def test_verified_needs_a_port_and_a_check(self):
        self.assertEqual(gaps.status_of({1, 2, 3}), "verified")
        self.assertEqual(gaps.status_of({2}), "ported")
        self.assertEqual(gaps.status_of({1, 3}), "oracle")
        self.assertEqual(gaps.status_of({1}), "cited")
        self.assertEqual(gaps.status_of(set()), "untouched")

    def test_hooked_functions_are_identified_by_address(self):
        source = """machine.hook(0x401000, callback, 2); machine.call(0x4010c0)
machine.stub(0, {
    0x401040: 1,
    0x401080: 2,
})
machine.call(0x4010c0)
machine.hook(target, callback, 0)
"""
        self.assertEqual(gaps.hooked_addresses("tools/emu/oracle.py", source),
                         {0x401000, 0x401040, 0x401080})
        self.assertEqual(gaps.hooked_addresses("tests/oracle.py", source), set())

    def test_legacy_oracle_excludes_all_references_to_hooked_functions(self):
        funcs = gaps.Functions([(0x401000, "FUN_00401000", 0x20),
                                (0x401040, "FUN_00401040", 0x20)])
        source = '''"""Compare FUN_00401000 while calling FUN_00401040."""
machine.hook(0x401000, callback, 2); machine.call(0x401040)
'''
        self.assertEqual(gaps.replaced_oracle_functions("tools/emu/oracle.py", source, funcs),
                         {0x401000})
        self.assertEqual(gaps.oracle_run_addresses("tools/emu/oracle.py", source, funcs),
                         [0x401040, 0x401040])
        declared = "# gaps-runs: FUN_00401000\n" + source
        self.assertEqual(gaps.oracle_run_addresses("tools/emu/oracle.py", declared, funcs),
                         [0x401000])

    def test_an_oracle_can_declare_exactly_which_addresses_it_runs(self):
        source = """# gaps-runs: FUN_00401000 00401040
# gaps-runs: 0x401080 FUN_00401000
machine.call(0x4010c0)
"""
        self.assertEqual(gaps.declared_oracle_runs("tools/emu/oracle.py", source),
                         [0x401000, 0x401040, 0x401080])
        self.assertIsNone(gaps.declared_oracle_runs("tools/emu/plain.py", "machine.call(0x401000)"))
        self.assertIsNone(gaps.declared_oracle_runs("tests/oracle.py", source))

    def test_an_oracle_runs_what_its_code_calls(self):
        funcs = gaps.Functions([(address, f"FUN_{address:08x}", 0x20)
                                for address in (0x401000, 0x401040, 0x401080, 0x4010c0)])

        def runs(source, path="tools/emu/oracle.py"):
            return gaps.executed_functions(path, source, funcs)
        self.assertEqual(runs('"""FUN_00401000 through FUN_00401040."""\n# FUN_00401080\nmachine.call(0x4010c0)\n'), {0x4010c0})
        self.assertEqual(runs("RUN = 0x401000\nmachine.call(RUN, 0x401040)\n"), {0x401000})
        self.assertEqual(runs("for entry in (0x401000, 0x401040):\n    machine.call(entry)\n"), {0x401000, 0x401040})
        self.assertEqual(runs("FIRST, SECOND = 0x401000, 0x401040\nmachine.call(SECOND)\n"), {0x401040})
        self.assertEqual(runs('ENTRIES = {"find": 0x401000, "sort": 0x401040}\nmachine.call("sort", 1)\n'), {0x401040})
        # Through the script's own functions, less what it hooks, however it does.
        self.assertEqual(runs("SKIP = {0x401040: 1}\ndef quiet(address):\n    machine.hook(address, nothing, 0)\n"
                              "def run(name, address):\n    machine.call(address)\ndef check(address):\n    run(1, address)\n"
                              "for entry in SKIP:\n    quiet(entry)\nmachine.stub(0, {0x401080: 1})\n"
                              "check(0x401000)\ncheck(0x401040)\ncheck(0x401080)\n"), {0x401000})
        # Only read, or named beside calls that are all hooked: no run.
        self.assertEqual(runs("code = machine.read(0x401000, 32)\n"), set())
        self.assertEqual(runs("machine.hook(0x401000, nothing, 0)\nmachine.call(0x401000)\nEXPECTED = 0x401040\n"), set())
        self.assertEqual(runs("# gaps-runs: FUN_00401040\nmachine.call(0x401000)\n"), {0x401040})
        self.assertEqual(runs("machine.call(0x401000)\n", "tests/oracle.py"), set())
        self.assertEqual(runs("machine.call(0x401000)\n", "tools/emu/emu.py"), set())

    def test_an_oracle_runs_what_its_rig_calls(self):
        funcs = gaps.Functions([(0x401000, "FUN_00401000", 0x20)])
        with tempfile.TemporaryDirectory() as directory, patch.object(gaps, "RIG_DIR", directory):
            Path(directory, "_test_rig.py").write_text("class Rig:\n    def go(self, label, address):\n        self.machine.call(address)\n")
            gaps.rig_functions.cache_clear()
            source = 'from _test_rig import Rig\nRig().go("first", 0x401000)\n'
            self.assertEqual(gaps.executed_functions("tools/emu/oracle.py", source, funcs), {0x401000})
        gaps.rig_functions.cache_clear()

    def test_library_ranges_leave_out_only_what_d2d_doesnt_port(self):
        ranges = [(0x427160, 0x42e120)]
        self.assertTrue(gaps.unnamed_library(0x427160, "cited", ranges))       # the first entry
        self.assertTrue(gaps.unnamed_library(0x42e120, "untouched", ranges))   # the last entry
        self.assertTrue(gaps.unnamed_library(0x42a000, "oracle", ranges))      # checked, still not d2d's
        self.assertFalse(gaps.unnamed_library(0x42a000, "ported", ranges))     # a port counts again
        self.assertFalse(gaps.unnamed_library(0x42a000, "verified", ranges))
        self.assertFalse(gaps.unnamed_library(0x42e121, "cited", ranges))
        self.assertFalse(gaps.unnamed_library(0x42a000, "cited", []))          # a tree from before library.tsv

    def test_replaced_plumbing_leaves_out_only_what_d2d_doesnt_port(self):
        replaced = {0x409ab0}
        self.assertTrue(gaps.replaced_by_d2d(0x409ab0, "cited", replaced))
        self.assertTrue(gaps.replaced_by_d2d(0x409ab0, "oracle", replaced))     # checked, still not d2d's
        self.assertFalse(gaps.replaced_by_d2d(0x409ab0, "ported", replaced))    # a port counts again
        self.assertFalse(gaps.replaced_by_d2d(0x409ab0, "verified", replaced))
        self.assertFalse(gaps.replaced_by_d2d(0x409ac0, "cited", replaced))
        self.assertFalse(gaps.replaced_by_d2d(0x409ab0, "cited", set()))        # a tree from before replaced.tsv

    def test_off_limits_leaves_out_only_what_d2d_doesnt_port(self):
        listed = {0x47fa20}
        self.assertTrue(gaps.off_limits_for_now(0x47fa20, "oracle", listed))
        self.assertFalse(gaps.off_limits_for_now(0x47fa20, "ported", listed))
        self.assertFalse(gaps.off_limits_for_now(0x47fa30, "oracle", listed))
        self.assertFalse(gaps.off_limits_for_now(0x47fa20, "oracle", set()))    # a tree from before out-of-scope.tsv

    def test_tables_skip_headers_and_stop_at_a_heading(self):
        lines = ["# Title", "| What | Where |", "|---|---|", "| a | FUN_00401000 |", "",
                 "## Traced", "| What |", "|---|", "| b |"]
        rows = list(gaps.tables(lines, stop="## Traced"))
        self.assertEqual(rows, [(4, "Title", {"What": "a", "Where": "FUN_00401000"})])

    def test_rows_after_prose_keep_their_header(self):
        lines = ["| Address | What |", "|---|---|", "| `0x5fd200` | a |", "", "A note.", "| `0x543de0` | b |"]
        rows = [row for _, _, row in gaps.tables(lines)]
        self.assertEqual(rows, [{"Address": "`0x5fd200`", "What": "a"}, {"Address": "`0x543de0`", "What": "b"}])

    def test_a_note_runs_on_through_its_comment_lines(self):
        lines = ["    // ponytail: a point given twice", "    // is dropped (FUN_00650090).", "    code();",
                 "x();  // ponytail: trailing", "// next line", "// ponytail: one", "// ponytail: two", "//", "// after"]
        self.assertEqual(list(gaps.note_spans(lines)), [
            (1, 2, "a point given twice is dropped (FUN_00650090)."), (4, 4, "trailing"), (6, 6, "one"), (7, 7, "two")])

    def test_done_only_when_nothing_remains(self):
        self.assertTrue(gaps.done_line(dict.fromkeys(("gaps", "frontier", "untouched", "cited"), 0)).startswith("DONE"))
        self.assertEqual(gaps.done_line({"gaps": 2, "frontier": 0, "untouched": 0, "cited": 1}),
                         "remaining: 2 gaps, 1 cited")

    def test_fn_validates_arguments_before_reading_source(self):
        script = Path(__file__).parent / "ghidra" / "fn.py"
        with tempfile.TemporaryDirectory() as directory:
            cases = (([], "usage: fn.py"), (["--tail=nope", "401000"], "--tail requires"),
                     (["401000"], "cannot read"))
            with patch.dict(os.environ, {"D2_GHIDRA_DECOMP_C": str(Path(directory) / "missing.c")}):
                for arguments, message in cases:
                    with self.subTest(arguments=arguments), patch.object(sys, "argv", [str(script), *arguments]), \
                            self.assertRaisesRegex(SystemExit, message):
                        runpy.run_path(str(script), run_name="__main__")


    def test_needs_from_a_notes_words(self):
        def needs(text): return [n for n, p in gaps.NEEDS.items() if gaps.re.search(p, text, gaps.re.I)]
        self.assertEqual(needs("a walk home always sets off"), ["pathing"])
        self.assertEqual(needs("It reads the client's talk state"), ["client state"])
        self.assertEqual(needs("a dual-wielder's primary hand"), ["dual-wield"])
        self.assertEqual(needs("FUN_00526100's table"), [])

    def test_shade_runs_red_to_green(self):
        self.assertEqual(gaps.shade(0), "hsl(0, 70%, 42%)")      # red
        self.assertEqual(gaps.shade(50), "hsl(60, 70%, 42%)")    # yellow
        self.assertEqual(gaps.shade(100), "hsl(120, 70%, 42%)")  # green

    def test_progress_badge_displays_the_rounded_percentage(self):
        for value, expected in ((0, "0.0%"), (42.37, "42.4%"), (100, "100.0%")):
            with self.subTest(value=value):
                svg = ET.fromstring(gaps.progress_badge(value))
                self.assertIn(expected, svg.attrib["aria-label"])
                self.assertEqual(svg.find("{http://www.w3.org/2000/svg}title").text,
                                 f"game.exe code: {expected} done")
                self.assertIn(expected, [node.text for node in svg.iter("{http://www.w3.org/2000/svg}text")])

    def test_written_badge_tracks_byte_weighted_gap_map(self):
        totals = {status: {"functions": 1, "bytes": size} for status, size in
                  zip(gaps.LEVELS, (5, 5, 40, 30, 20))}
        totals.update(library=0, dead=0, platform=0, unnamed_library=0, replaced=0, out_of_scope={"functions": 0, "bytes": 0},
                      oracle_runs={"functions": 1, "bytes": 5})
        summary = {"totals": totals, "generated": {"commit": "abc", "date": "2026-01-01"},
                   "remaining": {}, "modules": {}, "port_next": [], "blocking": [], "gaps": [],
                   "oracles": {"scripts": [], "missing": {}}, "credits": []}
        with tempfile.TemporaryDirectory() as directory:
            for ported_bytes, expected in ((30, "50.0%"), (130, "75.0%")):
                totals["ported"]["bytes"] = ported_bytes
                gaps.write(directory, summary, [], [])
                badge = ET.parse(Path(directory) / "progress.svg").getroot()
                page = (Path(directory) / "gaps.md").read_text(encoding="utf-8")
                self.assertIn(expected, badge.attrib["aria-label"])
                self.assertIn(f"**{expected} done**", page)
                run, checked = ("10.0%", "40.0%") if ported_bytes == 30 else ("3.3%", "13.3%")   # 5 and 20 of 50, then of 150
                self.assertIn(run, ET.parse(Path(directory) / "checked.svg").getroot().attrib["aria-label"])
                self.assertIn(f"**{run} of the ported code is run by an oracle**", page)
                self.assertIn(f"**{checked} has some check**", page)
            # Out-of-scope code counts as done, of all bytes: (20 + 30 + 100) / (100 + 100).
            totals["ported"]["bytes"] = 30
            totals["out_of_scope"] = {"functions": 1, "bytes": 100}
            gaps.write(directory, summary, [], [])
            self.assertIn("**75.0% done**", (Path(directory) / "gaps.md").read_text(encoding="utf-8"))

if __name__ == "__main__":
    unittest.main()
