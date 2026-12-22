# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00449c00 in game.exe 1.14d.

# gaps-runs: 00449c00
"""
from _leaf_rig import main


def model(c):
    """Return the dword at 0x79929c, the mcp result word (mcp-connect-wait.md)."""
    c.put(0x79929c, c.v)
    return c.v


if __name__ == "__main__":
    main(0x00449c00, 6, 0, model)