# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004fb0c0 in game.exe 1.14d.

# gaps-runs: FUN_004fb0c0
"""
from _leaf_rig import main


def model(c):
    """Add ECX times 256 to 0x7d6468."""
    c.c = c.v
    return 0x7d6468 + 256 * c.c


if __name__ == "__main__":
    main(0x004fb0c0, 11, 0, model)
