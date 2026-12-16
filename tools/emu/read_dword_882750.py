# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00523aa0 in game.exe 1.14d.

# gaps-runs: FUN_00523aa0
"""
from _leaf_rig import main


def model(c):
    """Return the dword at 0x882750."""
    c.put(0x882750, c.v)
    return c.v


if __name__ == "__main__":
    main(0x00523aa0, 6, 0, model)
