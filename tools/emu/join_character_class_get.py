# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0047aa20 in game.exe 1.14d.

# gaps-runs: 0047aa20
"""
from _leaf_rig import main


def model(c):
    """Return the dword at 0x712f00, the join packet's character class source (net-join.md)."""
    c.put(0x712f00, c.v)
    return c.v


if __name__ == "__main__":
    main(0x0047aa20, 6, 0, model)