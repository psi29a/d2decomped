# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004bec30 in game.exe 1.14d.

# gaps-runs: FUN_004bec30
"""
from _leaf_rig import main


def model(c):
    """Load the dword at ECX+0x180738."""
    c.c = c.p
    c.put(c.p + 0x180738, c.v)
    return c.v


if __name__ == "__main__":
    main(0x004bec30, 7, 0, model)
