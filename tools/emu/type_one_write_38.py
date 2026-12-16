# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_005a0200 in game.exe 1.14d.

# gaps-runs: FUN_005a0200
"""
from _leaf_rig import P, Q, main


def model(c):
    """Type one with nonnull link at +20, write at link plus 38."""
    c.c = P if c.i % 5 else 0
    kind = 1 if c.i % 4 else 2
    link = Q if c.i % 3 else 0
    c.put(P, kind)
    c.put(P + 20, link)
    valid = c.c and kind == 1 and link
    if valid:
        c.store(Q + 38, c.d, 2)
    return c.a


if __name__ == "__main__":
    main(0x005a0200, 21, 0, model)
