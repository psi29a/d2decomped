# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004f51c0 in game.exe 1.14d.

# gaps-runs: FUN_004f51c0
"""
from _leaf_rig import main


def model(c):
    """Test signed global against four inclusive."""
    value = c.i if c.i < 6 else c.v
    c.put(0x7c8cb0, value)
    return int(4 <= value < 0x80000000)


if __name__ == "__main__":
    main(0x004f51c0, 13, 0, model)
