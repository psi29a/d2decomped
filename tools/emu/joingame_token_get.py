# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00449be0 in game.exe 1.14d.

# gaps-runs: FUN_00449be0
"""
from _leaf_rig import main


def model(c):
    """Give back the dword at 0x798fb0, the token of the JOINGAME reply
    (mcp-connect.md)."""
    c.put(0x798fb0, c.v)
    return c.v


if __name__ == "__main__":
    main(0x00449be0, 6, 0, model)