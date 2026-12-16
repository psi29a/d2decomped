# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00572520 in game.exe 1.14d.

# gaps-runs: FUN_00572520
"""
from _leaf_rig import P, Q, R, main


def model(c):
    """Follow two links from ECX+0 and copy two dwords to EDX."""
    c.c, c.d = P, P + 64
    c.put(P + 0, Q)
    c.put(Q, R)
    c.put(R, c.v)
    c.put(R + 4, c.w)
    c.store(c.d, c.v)
    c.store(c.d + 4, c.w)
    return c.w


if __name__ == "__main__":
    main(0x00572520, 15, 0, model)
