# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00449c10 in game.exe 1.14d.

# gaps-runs: FUN_00449c10
"""
from _leaf_rig import main


def model(c):
    """Return the dword at 0x7992e8."""
    c.put(0x7992e8, c.v)
    return c.v


if __name__ == "__main__":
    main(0x00449c10, 6, 0, model)
