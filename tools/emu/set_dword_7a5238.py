# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00460480 in game.exe 1.14d.

# gaps-runs: FUN_00460480
"""
from _leaf_rig import main


def model(c):
    """Store ECX at 0x7a5238."""
    c.store(0x7a5238, c.c)
    return c.a


if __name__ == "__main__":
    main(0x00460480, 7, 0, model)
