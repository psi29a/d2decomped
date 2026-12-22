# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00449de0 in game.exe 1.14d.

# gaps-runs: FUN_00449de0
"""
from _leaf_rig import main


def model(c):
    """Give back the dword at 0x798f88, the game hash of the JOINGAME reply
    (mcp-connect.md)."""
    c.put(0x798f88, c.v)
    return c.v


if __name__ == "__main__":
    main(0x00449de0, 6, 0, model)