# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004576c0 in game.exe 1.14d.

# gaps-runs: FUN_004576c0
"""
from _leaf_rig import main


def model(c):
    """When both selectors equal one replace state with two for zero input or zero otherwise."""
    flag = (0, 1, 2, 0xffffffff)[c.i % 4]
    state = 1 if c.i % 3 else c.v
    value = 0 if c.i % 5 == 0 else c.w
    c.put(0x7a5150, flag)
    c.put(0x7a51a8, state)
    c.put(0x7a51ac, value)
    if flag == state == 1:
        state = 0 if value else 2
        c.store(0x7a51a8, state)
    return state


if __name__ == "__main__":
    main(0x004576c0, 40, 0, model)
