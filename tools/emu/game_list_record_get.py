# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00449d50 in game.exe 1.14d.

# gaps-runs: FUN_00449d50
"""
from _leaf_rig import main


def model(c):
    """Return the fixed game-list record address 0x799108 (mcp-connect.md:63)."""
    return 0x799108


if __name__ == "__main__":
    main(0x00449d50, 6, 0, model)