# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00572520 in game.exe 1.14d.

# gaps-runs: FUN_00572520
"""
from _leaf_rig import main


def model(c):
    """Follow two links from ECX+0 and copy two dwords to EDX."""
    c.c = c.p
    c.d = (c.p + 64, c.r, c.r + 4)[c.i % 3]
    c.put(c.p + 0, c.q)
    c.put(c.q, c.r)
    c.put(c.r, c.v)
    c.put(c.r + 4, c.w)
    c.store(c.d, c.v)
    # The first store can overwrite the second source before it is read.
    second = c.v if c.d == c.r + 4 else c.w
    c.store(c.d + 4, second)
    return second


if __name__ == "__main__":
    main(0x00572520, 15, 0, model)
