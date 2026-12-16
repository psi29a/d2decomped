# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0044ce40 in game.exe 1.14d.

# gaps-runs: FUN_0044ce40
"""
from _leaf_rig import main


def model(c):
    """Store ECX at 0x7a04fc."""
    c.store(0x7a04fc, c.c)
    return c.a


if __name__ == "__main__":
    main(0x0044ce40, 7, 0, model)
