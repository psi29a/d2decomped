# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00573910 in game.exe 1.14d.

# gaps-runs: FUN_00573910
"""
from _leaf_rig import main


def model(c):
    """Below nine signed use table else ten times index plus 260."""
    edges = (0x10000, 0x10009, 0x7fffffff, -0x80000000)
    c.c = edges[c.i] if c.i < len(edges) else c.i % 15 - 1
    if c.c < 9:
        c.put((0x6e15b4 + c.c * 4) & 0xffffffff, c.v)
        return c.v
    return c.c * 10 + 260


if __name__ == "__main__":
    main(0x00573910, 23, 0, model)
