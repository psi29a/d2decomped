# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00449bc0 in game.exe 1.14d.

# gaps-runs: FUN_00449bc0
"""
from _leaf_rig import main


def model(c):
    """Return the fixed buffer address 0x7992cc (mcp-connect.md: the game
    server's address as text)."""
    return 0x7992cc


if __name__ == "__main__":
    main(0x00449bc0, 6, 0, model)