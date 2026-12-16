# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0044ce50 in game.exe 1.14d.

# gaps-runs: FUN_0044ce50
"""
from _leaf_rig import main


def model(c):
    """Return the dword at 0x7a04fc."""
    c.put(0x7a04fc, c.v)
    return c.v


if __name__ == "__main__":
    main(0x0044ce50, 6, 0, model)
