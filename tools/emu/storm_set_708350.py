# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00415f90 in game.exe 1.14d.

Fifteen bytes `55 8b ec 8b 45 08 a3 50 83 70 00 5d c2 04 00` at 0x415f90
(Disasm 0x415f90..0x415fb0 on 2026-12-22): PUSH EBP / MOV EBP,ESP /
MOV EAX,[EBP+8] / MOV [0x708350],EAX / POP EBP / RET 4 — a stdcall setter that
stores its one stack word into DAT_00708350 and gives it back in EAX, then a cc
up to 0x415fa0 where the next function starts. The name follows the set_7c933c /
storm_set_77904c family: the slot's only
write (XrefsTo 0x708350, 2026-12-22) is this function and its only read the
request scheduler FUN_0041a450 (storm-file.md:253: "When 0x708350 is 0 or the
request's +0x30 is set, it becomes next"). The single call site is
d2d_storm_options_setup at 0x406896 with its own EDX pushed, and that caller's
caller zeroes EDX (XOR EDX,EDX at 0x405c5e in FUN_00405c30), so the boot path
stores zero; its siblings here set DAT_00779058 (FUN_00415f70) and friends.

# gaps-runs: 00415f90
"""
from _leaf_rig import main


def model(c):
    """The one stack word goes into DAT_0x708350 and comes back in EAX."""
    c.args = (c.v,)
    c.store(0x708350, c.v)
    return c.v


if __name__ == "__main__":
    main(0x00415f90, 15, 4, model)