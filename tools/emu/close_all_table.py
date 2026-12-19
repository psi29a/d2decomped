# SPDX-License-Identifier: GPL-3.0-or-later
"""Esc's close-all table and the stash's most, as the oracle.

    uv run python close_all_table.py > ../../tests/close_all_table_cases.inc

FUN_00456300 (Esc's close-all; opening an NPC, FUN_004b66b0, runs it too)
walks the 38 UI flags at 0x7a27c0 and shuts each open one whose dword in
the table at 0x6d6378 is 1. This reads the 38 dwords from game.exe, and
runs FUN_00623460 (the most gold a stash holds, its line drawn by
FUN_0048edf0), printing the file d2d's test_storage_close compares with
kCloseAllShuts and kStashGoldMax (apps/d2d/panels/storage_close.hpp).
"""
import struct

import emu

TABLE, UIS = 0x6D6378, 38
STASH_GOLD_MAX = 0x623460


def main():
    e = emu.Emu()
    flags = struct.unpack(f"<{UIS}I", e.read(TABLE, UIS * 4))
    print("// tools/emu/close_all_table.py: game.exe's dwords at 0x6d6378, one per UI flag, then FUN_00623460's answer")
    print("{ " + ", ".join(str(flag) for flag in flags) + " },")
    print(f"{e.call(STASH_GOLD_MAX, 0)},")      # RET 0x4: one stack dword, the unit, never read


if __name__ == "__main__":
    main()
