# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00492c10 in game.exe 1.14d.

Thirteen bytes `33 c0 83 3d cc ee 7b 00 02 0f 95 c0 c3` at 0x492c10 (Disasm
0x492c10..0x492c40 on 2026-12-22): XOR EAX,EAX / CMP dword [0x7beecc],2 /
SETNE AL / RET, then three cc — the answer is 1 when the state word at
DAT_007beecc differs from 2, else 0. net-packets.md:868 names DAT_007beecc the
Show Portraits toggle (string 0xf8e); draw.cpp:948 keeps it in d2d as the Z key's
portraits_hidden bool; automap_scroll.py already hooks this address and feeds it
a portraits state. The only write found (XrefsTo 0x7beecc, 2026-12-22) stores 0
at 0x4939bb in FUN_004939b0, and other readers compare against 0 (0x493b87) or
against 2 as here (0x493340).

XrefsTo (2026-12-22): four sites over two callers, neither with a names.tsv row
— three in FUN_00457520 (automap.md:184/447 calls it the mini map's box) and one
in FUN_00459440 (automap.md:174, the automap drawing); only automap code around
them is ported.

# gaps-runs: 00492c10
"""
from _leaf_rig import main


def model(c):
    """One when DAT_0x7beecc holds anything but 2, zero when it holds 2."""
    c.put(0x7beecc, c.v)
    return int(c.v != 2)


if __name__ == "__main__":
    main(0x00492c10, 13, 0, model)