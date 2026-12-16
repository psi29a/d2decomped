# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004b9100 in game.exe 1.14d.

# gaps-runs: FUN_004b9100
"""
from _leaf_rig import main


def model(c):
    """Return the dword at 0x7c0e68."""
    c.put(0x7c0e68, c.v)
    return c.v


if __name__ == "__main__":
    main(0x004b9100, 6, 0, model)
