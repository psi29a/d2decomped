# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0043c6a0 in game.exe 1.14d.

# gaps-runs: FUN_0043c6a0
"""
from _leaf_rig import main


def model(c):
    """Set bit 1 at 0x77ac34 only for nonzero ECX."""
    c.c = c.v
    if c.c:
        c.put(0x77ac34, c.w)
        c.store(0x77ac34, c.w | 2)
    return c.a


if __name__ == "__main__":
    main(0x0043c6a0, 12, 0, model)
