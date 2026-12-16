# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00472c50 in game.exe 1.14d.

# gaps-runs: FUN_00472c50
"""
from _leaf_rig import main


def model(c):
    """Initialize three globals and save ECX only if 0x7a8a08 is clear."""
    c.put(0x7a8a08, c.v)
    if c.v:
        return c.a
    c.store(0x7a8a08, 1)
    c.store(0x7a89e8, 1)
    c.store(0x7a896c, 0)
    c.store(0x712b4c, c.c)
    return 1


if __name__ == "__main__":
    main(0x00472c50, 41, 0, model)
