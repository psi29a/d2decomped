# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_005b0d60 in game.exe 1.14d.

# gaps-runs: FUN_005b0d60
"""
from _leaf_rig import main


def model(c):
    """Read the dword at ECX."""
    c.c = c.p
    c.put(c.p, c.v)
    return c.v


if __name__ == "__main__":
    main(0x005b0d60, 3, 0, model)
