# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0047a990 in game.exe 1.14d.

# gaps-runs: FUN_0047a990
"""
from _leaf_rig import main


def model(c):
    """Return the dword at 0x712efc."""
    c.put(0x712efc, c.v)
    return c.v


if __name__ == "__main__":
    main(0x0047a990, 6, 0, model)
