# SPDX-License-Identifier: GPL-3.0-or-later
"""Esc's close-all table and the stash's most, as the oracle.

    uv run python close_all_table.py > ../../tests/close_all_table_cases.inc

FUN_00456300 (Esc's close-all; opening an NPC, FUN_004b66b0, runs it too)
walks the 38 UI flags at 0x7a27c0 and shuts each open one whose dword in
the table at 0x6d6378 is 1. This reads the 38 dwords from game.exe, and
runs FUN_00623460 (the most gold a stash holds, its line drawn by
FUN_0048edf0), then reads the NPC menu's (UI 8's) row of the panel table
FUN_00453910 asks (0x711130: 0 pass, 1 shut that one, 2 or more refuse),
printing the file d2d's test_storage_close compares with kCloseAllShuts,
kStashGoldMax and kNpcDialogRow (apps/d2d/panels/storage_close.hpp).
"""
import struct

import emu

TABLE, UIS = 0x6D6378, 38
STASH_GOLD_MAX = 0x623460
PANEL_TABLE, NPC_UI = 0x711130, 8      # FUN_00453910's row pointers, one per UI up; UI 8 the NPC's menu


def main():
    e = emu.Emu()
    flags = struct.unpack(f"<{UIS}I", e.read(TABLE, UIS * 4))
    print("// tools/emu/close_all_table.py: game.exe's dwords at 0x6d6378, one per UI flag, then FUN_00623460's answer, then UI 8's row of 0x711130")
    print("{ " + ", ".join(str(flag) for flag in flags) + " },")
    print(f"{e.call(STASH_GOLD_MAX, 0)},")      # RET 0x4: one stack dword, the unit, never read
    npc_row = struct.unpack("<I", e.read(PANEL_TABLE + 4 * NPC_UI, 4))[0]
    print("{ " + ", ".join(str(cell) for cell in struct.unpack(f"<{UIS}I", e.read(npc_row, UIS * 4))) + " },")


if __name__ == "__main__":
    main()
