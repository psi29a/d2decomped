# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00546f90 in game.exe 1.14d.

# gaps-runs: FUN_00546f90
"""
from _leaf_rig import main


def model(c):
    """Index dwords at linked base plus 72."""
    edges = (0x10000, 0x10001, 0x40000000, 0xffffffff)
    c.c = c.p
    c.d = edges[c.i] if c.i < len(edges) else c.i % 9
    c.put(c.p + 0x10f0, c.q)
    c.put((c.q + 72 + 4 * c.d) & 0xffffffff, c.v)
    return c.v


if __name__ == "__main__":
    main(0x00546f90, 11, 0, model)
