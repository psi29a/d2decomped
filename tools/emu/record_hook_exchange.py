# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_005173d3 in game.exe 1.14d.

Twelve unaligned bytes `a1 34 18 88 00 89 0d 34 18 88 00 c3` at 0x5173d3
(Disasm 0x5173d3..0x517400 on 2026-12-22): MOV EAX,[DAT_0x881834] /
MOV [DAT_0x881834],ECX / RET — the fastcall exchange over the hook slot
DAT_0x881834: store ECX there and give back the word it held. net-join.md:446
names the swap ("record_start ... installs it through FUN_005173d3, which swaps
the hook at DAT_00881834 ... and returns the old one"); game-boot-init.md:16
lists the boot call on the table at 0x44c850.

XrefsTo (2026-12-22): two sites — 0x44e2b4 in game_boot_init (MOV ECX,0x44c850
before the call) and 0x45194f in d2d_record_start, both names.tsv rows; only
record_start is ported.

# gaps-runs: 005173d3
"""
from _leaf_rig import main


def model(c):
    """DAT_0x881834's old word comes back in EAX; ECX (the new hook) is stored
    there and stays."""
    c.put(0x881834, c.v)
    c.store(0x881834, c.c)
    return c.v


if __name__ == "__main__":
    main(0x005173d3, 12, 0, model)