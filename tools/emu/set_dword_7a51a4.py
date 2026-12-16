# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00459140 in game.exe 1.14d.

# gaps-runs: FUN_00459140
"""
from _leaf_rig import main


def model(c):
    """Store 2 at 0x7a51a4."""
    c.store(0x7a51a4, 2)
    return c.a


if __name__ == "__main__":
    main(0x00459140, 11, 0, model)
