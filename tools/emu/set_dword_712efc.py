# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0047a9a0 in game.exe 1.14d.

# gaps-runs: FUN_0047a9a0
"""
from _leaf_rig import main


def model(c):
    """Store ECX at 0x712efc."""
    c.store(0x712efc, c.c)
    return c.a


if __name__ == "__main__":
    main(0x0047a9a0, 7, 0, model)
