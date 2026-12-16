# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004c1e30 in game.exe 1.14d.

# gaps-runs: FUN_004c1e30
"""
from _leaf_rig import main


def model(c):
    """Clear words at 0x7c78a8 and 0x7c78ac."""
    c.store(0x7c78a8, 0, 2)
    c.store(0x7c78ac, 0, 2)
    return 0


if __name__ == "__main__":
    main(0x004c1e30, 15, 0, model)
