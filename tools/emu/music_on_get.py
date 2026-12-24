# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00514d80 in game.exe 1.14d.

# gaps-runs: FUN_00514d80
"""
from _leaf_rig import main


def model(c):
    """Return the dword at 0x8817c0, the Options Music on flag."""
    c.put(0x8817c0, c.v)
    return c.v


if __name__ == "__main__":
    main(0x00514d80, 6, 0, model)