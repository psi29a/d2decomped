# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0044be80 in game.exe 1.14d.

# gaps-runs: FUN_0044be80
"""
from _leaf_rig import main


def model(c):
    """Store ECX at 0x7a0660."""
    c.store(0x7a0660, c.c)
    return c.a


if __name__ == "__main__":
    main(0x0044be80, 7, 0, model)
