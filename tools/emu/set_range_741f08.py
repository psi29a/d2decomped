# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00600c00 in game.exe 1.14d.

# gaps-runs: FUN_00600c00
"""
from _leaf_rig import main


def model(c):
    """Store argument only in range one through five."""
    v = c.i if c.i < 8 else c.v
    c.args = (v,)
    if 1 <= v <= 5:
        c.store(0x741f08, v)
    return v


if __name__ == "__main__":
    main(0x00600c00, 23, 4, model)
