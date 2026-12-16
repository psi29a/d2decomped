# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004576c0 in game.exe 1.14d.

# gaps-runs: FUN_004576c0
"""
from _leaf_rig import main


def model(c):
    """When both selectors equal one replace state with two for zero input or zero otherwise."""
    flag = (0, 1, 2, 0xffffffff, 0x10001)[c.i % 5]
    state = (1, 0x10001, c.v, 0)[(c.i // 5) % 4]
    value = (0, 0x10000, c.w)[(c.i // 20) % 3]
    c.put(0x7a5150, flag)
    c.put(0x7a51a8, state)
    if flag == state == 1:
        c.put(0x7a51ac, value)
        state = 0 if value else 2
        c.store(0x7a51a8, state)
    return state


if __name__ == "__main__":
    main(0x004576c0, 40, 0, model)
