# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00489870 in game.exe 1.14d.

# gaps-runs: FUN_00489870
"""
from _leaf_rig import main


def model(c):
    """Return the dword at 0x7bcc48."""
    c.put(0x7bcc48, c.v)
    return c.v


if __name__ == "__main__":
    main(0x00489870, 6, 0, model)
