# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with: python3 -m unittest tools/test_ghidra_orphans.py"""
import importlib.util
import struct
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("orphans", Path(__file__).parent / "ghidra" / "orphans.py")
orphans = importlib.util.module_from_spec(spec)
spec.loader.exec_module(orphans)

CODE = 0x401000


def call(at, target, opcode=b"\xe8"):
    return opcode + struct.pack("<i", target - (at + 5))


class OrphansTests(unittest.TestCase):
    def test_every_kind_of_reference_is_found(self):
        code = bytearray(b"\x90" * 0x40)
        code[0x00:0x05] = call(CODE + 0x00, CODE + 0x30)                               # call
        code[0x05:0x0a] = call(CODE + 0x05, CODE + 0x30, b"\xe9")                      # jmp
        code[0x0a:0x10] = b"\x0f\x84" + struct.pack("<i", CODE + 0x30 - (CODE + 0x10))  # jcc
        code[0x10:0x12] = b"\xeb" + struct.pack("<b", 0x30 - 0x12)                      # short jmp
        code[0x12:0x14] = b"\x74" + struct.pack("<b", 0x30 - 0x14)                      # short jcc
        data = struct.pack("<II", 0, CODE + 0x30)                                      # unaligned is found too
        found = orphans.references([(CODE, bytes(code), True), (0x6cc001, data, False)], [CODE + 0x30])
        self.assertEqual(sorted(found[CODE + 0x30]),
                         [("call", CODE), ("jcc", CODE + 0x0a), ("jmp", CODE + 0x05), ("pointer", 0x6cc005),
                          ("short", CODE + 0x10), ("short", CODE + 0x12)])

    def test_data_bytes_that_look_like_a_call_are_not_code(self):
        data = call(0x6cc000, CODE + 0x30)
        self.assertEqual(orphans.references([(0x6cc000, data, False)], [CODE + 0x30])[CODE + 0x30], [])

    def test_only_orphans_reaching_a_function_leave_it_an_orphan(self):
        # live -> c -> e; a <-> b with nothing else; d is called from outside any function.
        holder = {0x10: "live", 0x20: "a", 0x30: "b", 0x40: "c", 0x60: None}.get
        found = {"a": [("call", 0x30)], "b": [("call", 0x20)], "c": [("call", 0x10)],
                 "e": [("call", 0x40)], "d": [("jmp", 0x60)], "f": []}
        verdict = orphans.verdicts(found, lambda address: holder(address), set())
        self.assertEqual({name for name, (orphan, _) in verdict.items() if orphan}, {"a", "b", "f"})

    def test_an_existing_stub_orphan_counts_as_one(self):
        verdict = orphans.verdicts({"x": [("call", 0x50)]}, lambda address: "old", {"old"})
        self.assertTrue(verdict["x"][0])

    def test_a_short_or_foreign_file_is_refused(self):
        for image in (b"", b"MZ" + bytes(0x3e), b"MZ" + bytes(0x3a) + struct.pack("<I", 0x40) + b"XX" + bytes(2)):
            with self.subTest(size=len(image)), self.assertRaises(ValueError):
                orphans.sections(image)

    def test_a_section_past_the_end_is_refused(self):
        header = bytearray(0x40 + 24 + 0xe0 + 40)
        header[:2] = b"MZ"
        struct.pack_into("<I", header, 0x3c, 0x40)
        header[0x40:0x44] = b"PE" + bytes(2)
        struct.pack_into("<HH", header, 0x40 + 6, 1, 0)
        struct.pack_into("<H", header, 0x40 + 20, 0xe0)
        struct.pack_into("<IIII", header, 0x40 + 24 + 0xe0 + 8, 0x100, 0x1000, 0x100, 0x200)  # raw 0x200..0x300
        with self.assertRaises(ValueError):
            orphans.sections(bytes(header) + bytes(0x200 - len(header)) + bytes(4))
        self.assertEqual(len(orphans.sections(bytes(header) + bytes(0x300 - len(header)))[0][1]), 0x100)

    def test_a_table_row_gives_only_its_own_addresses(self):
        row = "| `FUN_0041d880`, `FUN_0041d8d0` | calls `FUN_0041f9e0` | orphan's callee (`FUN_0041f850`) |"
        self.assertEqual(orphans.entries(row), [0x41d880, 0x41d8d0])
        self.assertEqual(orphans.entries("0041d880 FUN_0041d8d0 0x41d900"), [0x41d880, 0x41d8d0, 0x41d900])

    def test_an_escaped_pipe_in_a_row_leaves_its_kind_in_place(self):
        text = ("| `FUN_006207f0` | \\|dx\\| / \\|dy\\| | orphan (no call, jump or pointer) |\n"
                "| `FUN_00620830` | used | unreachable |")
        self.assertEqual(orphans.orphan_rows(text), {0x6207f0})


if __name__ == "__main__":
    unittest.main()
