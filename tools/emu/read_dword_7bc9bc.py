# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00481820 in game.exe 1.14d.

# gaps-runs: FUN_00481820
"""
from _leaf_rig import main


def model(c):
    """Return the dword at 0x7bc9bc."""
    c.put(0x7bc9bc, c.v)
    return c.v


if __name__ == "__main__":
    main(0x00481820, 6, 0, model)
