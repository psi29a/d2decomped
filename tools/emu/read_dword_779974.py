# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0042f6d0 in game.exe 1.14d.

# gaps-runs: FUN_0042f6d0
"""
from _leaf_rig import main


def model(c):
    """Return the dword at 0x779974."""
    c.put(0x779974, c.v)
    return c.v


if __name__ == "__main__":
    main(0x0042f6d0, 6, 0, model)
