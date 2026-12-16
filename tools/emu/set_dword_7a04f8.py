# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0044dc90 in game.exe 1.14d.

# gaps-runs: FUN_0044dc90
"""
from _leaf_rig import main


def model(c):
    """Store ECX at 0x7a04f8."""
    c.store(0x7a04f8, c.c)
    return c.a


if __name__ == "__main__":
    main(0x0044dc90, 7, 0, model)
