# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004577b0 in game.exe 1.14d.

# gaps-runs: FUN_004577b0
"""
from _leaf_rig import main


def model(c):
    """Return the dword at 0x7113e4, the AutoMap Party option value."""
    c.put(0x7113e4, c.v)
    return c.v


if __name__ == "__main__":
    main(0x004577b0, 6, 0, model)