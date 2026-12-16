# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004df870 in game.exe 1.14d.

# gaps-runs: FUN_004df870
"""
from _leaf_rig import main


def model(c):
    """Return the dword at 0x7c8c78."""
    c.put(0x7c8c78, c.v)
    return c.v


if __name__ == "__main__":
    main(0x004df870, 6, 0, model)
