# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00454970 in game.exe 1.14d.

Nine bytes `a1 70 14 71 00 83 c0 cf c3` then `cc`: MOV EAX,[DAT_0x711470]
(the screen height, per cursor-units.md and automap.md), ADD EAX,-0x31, RET —
the height less 0x31, the y bound chat-commands.md:61 names for closing the
message box. Its one call site is d2d_click_skill_send at 0x46170b (XrefsTo
2026-12-22), which compares a value from FUN_00468740 against it before the
skill click proceeds.

# gaps-runs: 00454970
"""
from _leaf_rig import main


def model(c):
    """Answer DAT_0x711470 (the screen height H) minus 0x31."""
    c.put(0x711470, c.v)
    return (c.v - 0x31) & 0xFFFFFFFF


if __name__ == "__main__":
    main(0x00454970, 9, 0, model)